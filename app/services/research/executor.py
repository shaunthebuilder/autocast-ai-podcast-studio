from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.hashing import stable_hash
from app.core.paths import JobPaths
from app.core.settings import Settings
from app.schemas.request import PodcastRequest
from app.schemas.research import ResearchPlan, SourceDocument
from app.services.artifacts.exporter import write_text
from app.services.research.dossier import build_source_clusters
from app.services.research.retrieval import (
    compute_freshness_score,
    dedupe_candidates,
    rank_youtube_candidates,
    score_social_candidate,
    score_web_candidate,
    social_candidate_is_topical,
    transcript_is_usable,
    web_candidate_is_topical,
    youtube_metadata_is_usable,
    youtube_metadata_text,
    youtube_quality_score,
    youtube_source_is_usable,
)
from app.services.research.summarizer import summarize_source
from app.services.research.topic_analysis import (
    build_topic_profile,
    comparison_entity_mentions,
    overlap_ratio,
)
from app.services.sources.social_search import BlueskyClient, MastodonClient, RedditClient
from app.services.sources.web_fetch import (
    MIN_EXTRACTED_WORDS,
    PlaywrightExtractor,
    TrafilaturaExtractor,
    WebArticleFetcher,
)
from app.services.sources.web_search import GdeltDocClient, SearxngSearchClient
from app.services.sources.wikipedia_action_client import WikipediaActionClient
from app.services.sources.wikipedia_parser import clean_html_to_text, normalize_text
from app.services.sources.wikipedia_rest_client import WikipediaRestClient
from app.services.sources.youtube_metadata import normalize_search_result
from app.services.sources.youtube_search import YouTubeSearchClient
from app.services.sources.youtube_transcripts import YouTubeTranscriptClient


class ResearchExecutor:
    def __init__(
        self,
        settings: Settings,
        wikipedia_action: WikipediaActionClient,
        wikipedia_rest: WikipediaRestClient,
        youtube_search: YouTubeSearchClient,
        transcript_client: YouTubeTranscriptClient,
        searxng_search: SearxngSearchClient,
        gdelt_search: GdeltDocClient,
        reddit_client: RedditClient,
        bluesky_client: BlueskyClient,
        mastodon_client: MastodonClient,
        web_fetcher: WebArticleFetcher,
        trafilatura_extractor: TrafilaturaExtractor,
        playwright_extractor: PlaywrightExtractor,
    ) -> None:
        self.settings = settings
        self.wikipedia_action = wikipedia_action
        self.wikipedia_rest = wikipedia_rest
        self.youtube_search = youtube_search
        self.transcript_client = transcript_client
        self.searxng_search = searxng_search
        self.gdelt_search = gdelt_search
        self.reddit_client = reddit_client
        self.bluesky_client = bluesky_client
        self.mastodon_client = mastodon_client
        self.web_fetcher = web_fetcher
        self.trafilatura_extractor = trafilatura_extractor
        self.playwright_extractor = playwright_extractor
        self.last_fetch_log: list[dict[str, Any]] = []
        self.last_source_clusters: list[dict[str, Any]] = []
        self.last_run_metrics: dict[str, int | float] = {}

    def execute(
        self,
        request: PodcastRequest,
        plan: ResearchPlan,
        paths: JobPaths,
    ) -> list[SourceDocument]:
        topic_profile = build_topic_profile(
            request.topic,
            audience=request.audience,
            angle=request.angle,
        )
        sources: list[SourceDocument] = []
        sources_dir = paths.research_dir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        self.last_fetch_log = []
        self.last_run_metrics = {
            "web_fetch_count": 0,
            "web_fallback_count": 0,
            "youtube_transcript_attempt_count": 0,
            "youtube_metadata_only_count": 0,
            "early_stop_due_to_named_side_gap": 0,
        }

        sources.extend(self._collect_wikipedia_sources(request, plan, sources_dir, topic_profile))
        sources.extend(self._collect_youtube_sources(request, plan, sources_dir, topic_profile))

        max_query_loops = max(
            self.settings.research_max_loops,
            min(3, max(len(group.queries) for group in plan.query_sets) if plan.query_sets else 0),
        )
        for loop_index in range(max_query_loops):
            sources.extend(
                self._collect_web_and_social_sources(
                    request,
                    plan,
                    sources_dir,
                    topic_profile,
                    existing_sources=sources,
                    loop_index=loop_index,
                )
            )
            sources = self._dedupe_documents(sources)
            if loop_index == 0 and self._should_abort_expansion(sources, topic_profile):
                self.last_run_metrics["early_stop_due_to_named_side_gap"] = 1
                break
            if self._meets_raw_targets(sources, plan):
                break

        self.last_source_clusters = build_source_clusters(sources)
        return sources

    def _collect_wikipedia_sources(
        self,
        request: PodcastRequest,
        plan: ResearchPlan,
        sources_dir: Path,
        topic_profile,
    ) -> list[SourceDocument]:
        seen_titles: set[str] = set()
        documents: list[SourceDocument] = []
        search_terms: list[str] = []
        for subtopic in plan.subtopics[:4]:
            search_terms.extend(subtopic.source_targets.wikipedia_anchors)
        if not search_terms and plan.primary_subject:
            search_terms.append(plan.primary_subject)
        if not search_terms:
            search_terms.extend(subtopic.name for subtopic in plan.subtopics[:3])
        search_terms = list(dict.fromkeys(term.strip() for term in search_terms if term.strip()))
        for search_term in search_terms:
            candidate_titles: list[str] = []
            candidate_titles.extend(
                result["title"] for result in self.wikipedia_action.search(search_term, limit=3)
            )
            candidate_titles.extend(
                result["title"]
                for result in self.wikipedia_rest.search_pages(
                    search_term,
                    limit=2,
                    topic_hint=request.topic,
                )
            )
            for title in candidate_titles:
                if title in seen_titles:
                    continue
                document = self._build_wikipedia_document(
                    title,
                    search_term,
                    request.topic,
                    sources_dir,
                    topic_profile,
                    len(documents),
                )
                if document is None:
                    continue
                documents.append(document)
                seen_titles.add(document.title)
                if len(documents) >= plan.source_targets.get("wikipedia_pages", 2):
                    return documents
        return documents

    def _collect_youtube_sources(
        self,
        request: PodcastRequest,
        plan: ResearchPlan,
        sources_dir: Path,
        topic_profile,
    ) -> list[SourceDocument]:
        raw_candidates: dict[str, dict[str, Any]] = {}
        search_seed = plan.primary_subject or next(
            (query for group in plan.query_sets for query in group.queries if query.strip()),
            plan.topic_normalized,
        )
        search_terms = [search_seed] + [
            query
            for group in plan.query_sets
            for query in group.queries[:1]
            if "social" not in group.intent
        ]
        if topic_profile.topic_kind == "comparison" and len(topic_profile.topic_entities) >= 2:
            left, right = topic_profile.topic_entities[:2]
            search_terms.extend([f"{left} vs {right}", f"{left} {right} comparison"])
        freshness_sensitive = plan.freshness_policy == "freshness-sensitive"
        search_term_limit = 4 if not self.settings.research_youtube_transcripts_enabled else 8
        for search_term in search_terms[:search_term_limit]:
            for result in self.youtube_search.search(search_term, topic_hint=request.topic):
                normalized = normalize_search_result(result)
                if not normalized.get("video_id"):
                    continue
                normalized["discovery_query"] = search_term
                raw_candidates[str(normalized["video_id"])] = normalized

        ranked = rank_youtube_candidates(
            list(raw_candidates.values()),
            freshness_sensitive=freshness_sensitive,
            topic_profile=topic_profile,
        )
        candidate_fetch_limit = min(
            len(ranked),
            8 if not self.settings.research_youtube_transcripts_enabled else 18,
        )
        annotated_candidates: list[dict[str, Any]] = []
        for candidate in ranked[:candidate_fetch_limit]:
            transcript = None
            if self.settings.research_youtube_transcripts_enabled:
                self.last_run_metrics["youtube_transcript_attempt_count"] = (
                    int(self.last_run_metrics["youtube_transcript_attempt_count"]) + 1
                )
                transcript = self.transcript_client.fetch_transcript(
                    str(candidate["video_id"]),
                    topic_hint=request.topic,
                )
            if transcript is None:
                candidate["transcript_quality"] = (
                    "metadata_only" if youtube_metadata_is_usable(candidate) else "missing"
                )
                candidate["transcript_segments"] = []
                if candidate["transcript_quality"] == "metadata_only":
                    self.last_run_metrics["youtube_metadata_only_count"] = (
                        int(self.last_run_metrics["youtube_metadata_only_count"]) + 1
                    )
            else:
                candidate["transcript_quality"] = transcript["quality"]
                candidate["transcript_segments"] = [
                    segment["text"] for segment in transcript["segments"]
                ]
            candidate["published_at"] = _parse_upload_date(candidate.get("upload_date"))
            candidate["freshness_score"] = compute_freshness_score(candidate.get("published_at"))
            annotated_candidates.append(candidate)

        ranked_with_transcripts = rank_youtube_candidates(
            annotated_candidates,
            freshness_sensitive=freshness_sensitive,
            topic_profile=topic_profile,
        )
        documents: list[SourceDocument] = []
        for candidate in ranked_with_transcripts:
            if not youtube_source_is_usable(candidate):
                continue
            cleaned_text = normalize_text(
                " ".join(candidate["transcript_segments"])
                if transcript_is_usable(candidate)
                else youtube_metadata_text(candidate)
            )
            file_path = sources_dir / f"yt_{candidate['video_id']}.txt"
            write_text(file_path, cleaned_text)
            content_type = _infer_content_type(
                candidate["title"],
                cleaned_text,
                source_family="video",
            )
            speaker_name = str(candidate.get("channel_name") or "") or None
            document = SourceDocument(
                source_id=f"src_yt_{len(documents) + 1:02d}",
                platform="youtube",
                url=str(candidate["url"]),
                canonical_url=str(candidate["url"]),
                title=str(candidate["title"]),
                source_kind="video",
                content_hash=stable_hash(cleaned_text),
                text_path=str(file_path),
                summary="",
                quality_score=youtube_quality_score(candidate),
                cleaned_text=cleaned_text,
                source_family="video",
                reliability_tier="B" if transcript_is_usable(candidate) else "C",
                discovery_query=str(candidate.get("discovery_query") or ""),
                discovery_channel="youtube_search",
                extraction_method=(
                    "youtube_transcript" if transcript_is_usable(candidate) else "youtube_metadata"
                ),
                freshness_score=float(candidate.get("freshness_score") or 0.0),
                stance=_infer_stance(candidate["title"], cleaned_text),
                content_type=content_type,  # type: ignore[arg-type]
                video_id=str(candidate["video_id"]),
                channel_name=str(candidate.get("channel_name") or ""),
                channel_id=str(candidate.get("channel_id") or ""),
                upload_date=str(candidate.get("upload_date") or ""),
                duration_seconds=int(candidate.get("duration_seconds") or 0),
                transcript_quality=str(candidate.get("transcript_quality") or ""),
                transcript_segments=list(candidate.get("transcript_segments") or []),
                chapter_titles=list(candidate.get("chapters") or []),
                published_at=candidate.get("published_at"),
                domain="youtube.com",
                speaker_name=speaker_name,
                opinion_holder=speaker_name,
                attribution_text=_attribution_text(speaker_name or "the speaker", content_type),
            )
            document.summary = summarize_source(document)
            documents.append(document)
            self.last_fetch_log.append(
                {
                    "query": candidate.get("discovery_query"),
                    "channel": "youtube",
                    "url": candidate.get("url"),
                    "status": "accepted",
                    "source_id": document.source_id,
                }
            )
            if len(documents) >= plan.source_targets.get("youtube_videos", 8):
                break
        return documents

    def _collect_web_and_social_sources(
        self,
        request: PodcastRequest,
        plan: ResearchPlan,
        sources_dir: Path,
        topic_profile,
        existing_sources: list[SourceDocument],
        *,
        loop_index: int,
    ) -> list[SourceDocument]:
        freshness_sensitive = plan.freshness_policy == "freshness-sensitive"
        web_candidates: list[dict[str, Any]] = []
        social_candidates: list[dict[str, Any]] = []
        allow_social = self._named_entity_coverage_ready(existing_sources, topic_profile)
        for group in plan.query_sets:
            if loop_index >= len(group.queries):
                continue
            query = group.queries[loop_index]
            if any(family in {"news", "analysis", "official"} for family in group.source_families):
                web_candidates.extend(self.searxng_search.search(query, topic_hint=request.topic))
                web_candidates.extend(self.gdelt_search.search(query, topic_hint=request.topic))
            if "social" in group.source_families and allow_social:
                social_candidates.extend(self.reddit_client.search(query, topic_hint=request.topic))
                social_candidates.extend(
                    self.bluesky_client.search(query, topic_hint=request.topic)
                )
                social_candidates.extend(
                    self.mastodon_client.search(query, topic_hint=request.topic)
                )

        for candidate in web_candidates:
            candidate["ranking_score"] = score_web_candidate(
                candidate,
                freshness_sensitive=freshness_sensitive,
                topic_profile=topic_profile,
            )
        for candidate in social_candidates:
            candidate["ranking_score"] = score_social_candidate(
                candidate, topic_profile=topic_profile
            )

        documents: list[SourceDocument] = []
        filtered_web_candidates = dedupe_candidates(web_candidates)
        filtered_social_candidates = dedupe_candidates(social_candidates)
        if not self.settings.enable_fixture_mode:
            filtered_web_candidates = [
                item
                for item in filtered_web_candidates
                if web_candidate_is_topical(item, topic_profile=topic_profile)
            ]
            filtered_social_candidates = [
                item
                for item in filtered_social_candidates
                if social_candidate_is_topical(item, topic_profile=topic_profile)
            ]
        ranked_web = sorted(
            filtered_web_candidates,
            key=lambda item: item.get("ranking_score", 0),
            reverse=True,
        )
        ranked_social = sorted(
            filtered_social_candidates,
            key=lambda item: item.get("ranking_score", 0),
            reverse=True,
        )

        web_limit = max(
            self.settings.research_web_max_results_per_query * 2,
            max(6, plan.source_targets.get("raw_candidates", 24) // 2),
        )
        for candidate in ranked_web[:web_limit]:
            document = self._materialize_web_source(candidate, request.topic, sources_dir)
            if document is not None:
                documents.append(document)
        social_limit = max(
            self.settings.research_social_max_results_per_query,
            max(4, plan.source_targets.get("viewpoint_cards", 6)),
        )
        for candidate in ranked_social[:social_limit]:
            document = self._materialize_social_source(candidate, sources_dir)
            if document is not None:
                documents.append(document)
        return documents

    def _materialize_web_source(
        self,
        candidate: dict[str, Any],
        topic_hint: str,
        sources_dir: Path,
    ) -> SourceDocument | None:
        url = str(candidate.get("url") or "")
        if not url:
            return None
        extracted_text = str(candidate.get("cleaned_text") or "")
        title = str(candidate.get("title") or url)
        author = candidate.get("author")
        published_at = candidate.get("published_at")
        canonical_url = str(candidate.get("canonical_url") or url)
        extraction_method = str(candidate.get("extraction_method") or "")
        try:
            if not extracted_text:
                self.last_run_metrics["web_fetch_count"] = (
                    int(self.last_run_metrics["web_fetch_count"]) + 1
                )
                fetched = self.web_fetcher.fetch(url)
                canonical_url = fetched["final_url"]
                extracted = self.trafilatura_extractor.extract(
                    fetched["html"], fetched["final_url"]
                )
                if extracted is None:
                    rendered = self.playwright_extractor.extract(fetched["final_url"])
                    if rendered is not None:
                        extracted = self.trafilatura_extractor.extract(
                            rendered["html"], fetched["final_url"]
                        )
                        extraction_method = "playwright+trafilatura" if extracted else "playwright"
                else:
                    extraction_method = "trafilatura"
                if extracted is None:
                    return self._materialize_web_metadata_fallback(
                        candidate,
                        sources_dir,
                        url=url,
                        canonical_url=canonical_url,
                        title=title,
                        author=author,
                        published_at=published_at,
                        fallback_reason="rejected_extraction",
                    )
                extracted_text = normalize_text(str(extracted.get("text") or ""))
                title = str(extracted.get("title") or title)
                canonical_url = str(extracted.get("canonical_url") or canonical_url)
                author = extracted.get("author") or author
                published_at = _parse_datetime(str(extracted.get("date") or "")) or published_at
        except Exception as exc:  # noqa: BLE001
            return self._materialize_web_metadata_fallback(
                candidate,
                sources_dir,
                url=url,
                canonical_url=canonical_url,
                title=title,
                author=author,
                published_at=published_at,
                fallback_reason="error",
                error=str(exc),
            )
        if len(extracted_text.split()) < MIN_EXTRACTED_WORDS:
            return self._materialize_web_metadata_fallback(
                candidate,
                sources_dir,
                url=url,
                canonical_url=canonical_url,
                title=title,
                author=author,
                published_at=published_at,
                fallback_reason="rejected_short",
            )
        source_id = f"src_web_{stable_hash(canonical_url)[:10]}"
        file_path = sources_dir / f"web_{stable_hash(canonical_url)[:12]}.txt"
        write_text(file_path, extracted_text)
        reliability_tier = str(candidate.get("reliability_tier") or _tier_for_url(canonical_url))
        source_family = (
            "official" if reliability_tier == "A" else str(candidate.get("source_family") or "news")
        )
        content_type = _infer_content_type(title, extracted_text, source_family=source_family)
        document = SourceDocument(
            source_id=source_id,
            platform="official" if source_family == "official" else "web",
            url=url,
            canonical_url=canonical_url,
            title=title,
            source_kind="article",
            content_hash=stable_hash(extracted_text),
            text_path=str(file_path),
            summary="",
            quality_score=min(0.98, max(0.35, float(candidate.get("ranking_score") or 0.0) / 40.0)),
            cleaned_text=extracted_text,
            source_family=source_family,  # type: ignore[arg-type]
            reliability_tier=reliability_tier,  # type: ignore[arg-type]
            domain=urlparse(canonical_url).netloc.lower().removeprefix("www."),
            author=str(author or "") or None,
            published_at=published_at,
            last_updated_at=published_at,
            discovery_query=str(candidate.get("discovery_query") or ""),
            discovery_channel=str(candidate.get("discovery_channel") or "web"),
            extraction_method=extraction_method or "trafilatura",
            freshness_score=compute_freshness_score(
                published_at, recent_window_days=self.settings.research_recent_window_days
            ),
            stance=_infer_stance(title, extracted_text),
            is_primary=source_family == "official",
            content_type=content_type,  # type: ignore[arg-type]
            speaker_name=str(author or "") or None,
            opinion_holder=str(author or "") or None,
            attribution_text=_attribution_text(str(author or title), content_type),
        )
        document.summary = summarize_source(document)
        self.last_fetch_log.append(
            {
                "query": candidate.get("discovery_query"),
                "channel": candidate.get("discovery_channel"),
                "url": url,
                "status": "accepted",
                "source_id": source_id,
                "extraction_method": document.extraction_method,
            }
        )
        return document

    def _materialize_web_metadata_fallback(
        self,
        candidate: dict[str, Any],
        sources_dir: Path,
        *,
        url: str,
        canonical_url: str,
        title: str,
        author: Any,
        published_at: Any,
        fallback_reason: str,
        error: str | None = None,
    ) -> SourceDocument | None:
        snippet = normalize_text(str(candidate.get("snippet") or ""))
        fallback_text = normalize_text(" ".join(part for part in [title, snippet] if part))
        if len(fallback_text.split()) < max(12, MIN_EXTRACTED_WORDS // 2):
            self.last_fetch_log.append(
                {
                    "query": candidate.get("discovery_query"),
                    "channel": candidate.get("discovery_channel"),
                    "url": url,
                    "status": fallback_reason,
                    "error": error,
                }
            )
            return None
        self.last_run_metrics["web_fallback_count"] = (
            int(self.last_run_metrics["web_fallback_count"]) + 1
        )
        source_id = f"src_web_{stable_hash(canonical_url)[:10]}"
        file_path = sources_dir / f"web_{stable_hash(canonical_url)[:12]}.txt"
        write_text(file_path, fallback_text)
        reliability_tier = str(candidate.get("reliability_tier") or _tier_for_url(canonical_url))
        source_family = (
            "official" if reliability_tier == "A" else str(candidate.get("source_family") or "news")
        )
        content_type = _infer_content_type(title, fallback_text, source_family=source_family)
        fallback_content_type = (
            "reported_opinion" if content_type in {"analysis", "opinion"} else content_type
        )
        document = SourceDocument(
            source_id=source_id,
            platform="official" if source_family == "official" else "web",
            url=url,
            canonical_url=canonical_url,
            title=title,
            source_kind="article",
            content_hash=stable_hash(fallback_text),
            text_path=str(file_path),
            summary=snippet[:220] or title,
            quality_score=min(0.72, max(0.32, float(candidate.get("ranking_score") or 0.0) / 55.0)),
            cleaned_text=fallback_text,
            source_family=source_family,  # type: ignore[arg-type]
            reliability_tier=reliability_tier,  # type: ignore[arg-type]
            domain=urlparse(canonical_url).netloc.lower().removeprefix("www."),
            author=str(author or candidate.get("author") or "") or None,
            published_at=published_at,
            last_updated_at=published_at,
            discovery_query=str(candidate.get("discovery_query") or ""),
            discovery_channel=str(candidate.get("discovery_channel") or "web"),
            extraction_method="search_snippet",
            freshness_score=compute_freshness_score(
                published_at, recent_window_days=self.settings.research_recent_window_days
            ),
            stance=_infer_stance(title, fallback_text),
            is_primary=source_family == "official",
            content_type=fallback_content_type,  # type: ignore[arg-type]
            speaker_name=str(author or candidate.get("author") or "") or None,
            opinion_holder=str(author or candidate.get("author") or "") or None,
            attribution_text=_attribution_text(str(author or title), fallback_content_type),
        )
        self.last_fetch_log.append(
            {
                "query": candidate.get("discovery_query"),
                "channel": candidate.get("discovery_channel"),
                "url": url,
                "status": "accepted_metadata_fallback",
                "source_id": source_id,
                "fallback_from": fallback_reason,
                "error": error,
            }
        )
        return document

    def _materialize_social_source(
        self,
        candidate: dict[str, Any],
        sources_dir: Path,
    ) -> SourceDocument | None:
        text = normalize_text(
            _strip_html(str(candidate.get("text") or candidate.get("title") or ""))
        )
        if len(text.split()) < 12:
            return None
        url = str(candidate.get("url") or "")
        if not url:
            return None
        canonical_url = url
        source_id = f"src_social_{stable_hash(canonical_url)[:10]}"
        file_path = sources_dir / f"social_{stable_hash(canonical_url)[:12]}.txt"
        write_text(file_path, text)
        platform = str(candidate.get("platform") or "reddit")
        author = str(candidate.get("author") or "") or None
        document = SourceDocument(
            source_id=source_id,
            platform=platform,  # type: ignore[arg-type]
            url=url,
            canonical_url=canonical_url,
            title=str(candidate.get("title") or text[:120]),
            source_kind="post",
            content_hash=stable_hash(text),
            text_path=str(file_path),
            summary=text[:220],
            quality_score=min(0.55, max(0.16, float(candidate.get("ranking_score") or 0.0) / 30.0)),
            cleaned_text=text,
            source_family="social",
            reliability_tier="D",
            domain=str(candidate.get("domain") or platform),
            author=author,
            published_at=candidate.get("published_at"),
            last_updated_at=candidate.get("published_at"),
            discovery_query=str(candidate.get("discovery_query") or ""),
            discovery_channel=str(candidate.get("discovery_channel") or platform),
            extraction_method="social_api",
            freshness_score=compute_freshness_score(
                candidate.get("published_at"),
                recent_window_days=self.settings.research_recent_window_days,
            ),
            stance=_infer_stance(str(candidate.get("title") or ""), text),
            content_type="opinion",
            is_social=True,
            corroboration_count=1,
            social_metrics=dict(candidate.get("social_metrics") or {}),
            speaker_name=author,
            opinion_holder=author,
            attribution_text=_attribution_text(author or platform, "opinion"),
        )
        self.last_fetch_log.append(
            {
                "query": candidate.get("discovery_query"),
                "channel": candidate.get("discovery_channel"),
                "url": url,
                "status": "accepted",
                "source_id": source_id,
            }
        )
        return document

    def _meets_raw_targets(self, sources: list[SourceDocument], plan: ResearchPlan) -> bool:
        recent = sum(1 for source in sources if source.freshness_score >= 0.7)
        tier_ab_non_social = sum(
            1
            for source in sources
            if not source.is_social and source.reliability_tier in {"A", "B"}
        )
        viewpoint_ready = sum(
            1
            for source in sources
            if source.content_type in {"analysis", "opinion", "reported_opinion", "mixed"}
            or source.stance != "neutral"
            or source.is_social
        )
        freshness_sensitive = plan.freshness_policy == "freshness-sensitive"
        return (
            len(sources) >= max(8, self.settings.research_target_accepted_sources - 6)
            and (not freshness_sensitive or recent >= 2)
            and tier_ab_non_social >= min(2, self.settings.research_target_tier_ab_sources)
            and viewpoint_ready >= 2
        )

    @staticmethod
    def _should_abort_expansion(sources: list[SourceDocument], topic_profile) -> bool:  # noqa: ANN001
        if (
            topic_profile.topic_kind != "comparison"
            or topic_profile.comparison_mode != "product_vs_class"
        ):
            return False
        if not topic_profile.comparison_side_a or not topic_profile.comparison_side_b:
            return False
        accepted = [source for source in sources if not source.is_social]
        if len(accepted) < 4:
            return False
        side_a_count = 0
        generic_context = 0
        for source in accepted:
            matched = comparison_entity_mentions(
                f"{source.title} {source.summary} {source.cleaned_text[:400]}",
                (topic_profile.comparison_side_a, topic_profile.comparison_side_b),
            )
            if topic_profile.comparison_side_a in matched:
                side_a_count += 1
            if not matched:
                generic_context += 1
        return side_a_count == 0 and generic_context >= max(3, len(accepted) // 2)

    @staticmethod
    def _dedupe_documents(sources: list[SourceDocument]) -> list[SourceDocument]:
        by_key: dict[str, SourceDocument] = {}
        for source in sources:
            key = source.canonical_url or source.url or source.source_id
            existing = by_key.get(key)
            if existing is None or source.quality_score > existing.quality_score:
                by_key[key] = source
        return sorted(by_key.values(), key=lambda item: item.quality_score, reverse=True)

    @staticmethod
    def _wikipedia_page_matches_topic(
        *,
        title: str,
        lead: str,
        topic_profile,
        title_terms: set[str],
        page_terms: set[str],
    ) -> bool:  # noqa: ANN001
        if topic_profile.topic_kind == "comparison" and topic_profile.topic_entities:
            for entity in topic_profile.topic_entities:
                matched = comparison_entity_mentions(
                    f"{title} {lead}",
                    (entity,),
                )
                if matched:
                    return True
        if (
            title_terms
            and overlap_ratio(title_terms, page_terms) == 0
            and topic_profile.tricky_topic
        ):
            return False
        return True

    def _build_wikipedia_document(
        self,
        title: str,
        discovery_query: str,
        topic_hint: str,
        sources_dir: Path,
        topic_profile,
        existing_count: int,
    ) -> SourceDocument | None:  # noqa: ANN001
        page = self.wikipedia_rest.get_page(title, topic_hint=topic_hint)
        resolved_title = str(page.get("title") or title)
        revision = self.wikipedia_action.get_revision(resolved_title, topic_hint=topic_hint)
        sections = self.wikipedia_rest.get_sections(resolved_title, topic_hint=topic_hint)
        lead = page.get("lead") or page.get("description") or ""
        cleaned_sections = [clean_html_to_text(section) for section in sections.values()]
        cleaned_text = normalize_text(" ".join([lead, *cleaned_sections]))
        title_terms = set(topic_profile.core_terms)
        page_terms = {
            token
            for token in normalize_text(f"{resolved_title} {lead}".lower()).split()
            if len(token) >= 4
        }
        if not self._wikipedia_page_matches_topic(
            title=resolved_title,
            lead=lead,
            topic_profile=topic_profile,
            title_terms=title_terms,
            page_terms=page_terms,
        ):
            return None
        file_path = sources_dir / f"wiki_{stable_hash(resolved_title)[:12]}.txt"
        write_text(file_path, cleaned_text)
        published_at = _parse_datetime(page.get("last_updated_at") or revision.get("timestamp"))
        document = SourceDocument(
            source_id=f"src_wiki_{existing_count + 1:02d}",
            platform="wikipedia",
            url=page.get("url", ""),
            canonical_url=page.get("url", ""),
            title=resolved_title,
            source_kind="article",
            content_hash=stable_hash(cleaned_text),
            text_path=str(file_path),
            summary="",
            quality_score=0.88,
            cleaned_text=cleaned_text,
            source_family="reference",
            reliability_tier="A",
            domain="wikipedia.org",
            discovery_query=discovery_query,
            discovery_channel="wikipedia",
            extraction_method="wikipedia_api",
            freshness_score=compute_freshness_score(
                published_at, recent_window_days=self.settings.research_recent_window_days
            ),
            page_title=resolved_title,
            page_id=str(revision.get("pageid") or page.get("page_id") or ""),
            revision_id=str(revision.get("revid") or page.get("revision_id") or ""),
            section_titles=list(sections.keys()),
            last_updated_at=published_at,
            published_at=published_at,
            is_primary=True,
        )
        document.summary = summarize_source(document)
        self.last_fetch_log.append(
            {
                "query": discovery_query,
                "channel": "wikipedia",
                "url": document.url,
                "status": "accepted",
                "source_id": document.source_id,
            }
        )
        return document

    @staticmethod
    def _named_entity_coverage_ready(
        sources: list[SourceDocument],
        topic_profile,
    ) -> bool:  # noqa: ANN001
        entities = tuple(topic_profile.topic_entities or topic_profile.primary_entities)
        if not entities:
            return True
        matches = 0
        for source in sources:
            if source.is_social:
                continue
            matched = comparison_entity_mentions(
                f"{source.title} {source.summary} {source.cleaned_text[:400]}",
                entities,
            )
            if matched:
                matches += 1
        return matches >= 2


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _parse_upload_date(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if len(raw) == 10 and raw[4] == "-":
        return _parse_datetime(raw + "T00:00:00+00:00")
    if len(raw) == 8 and raw.isdigit():
        return _parse_datetime(f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}T00:00:00+00:00")
    return _parse_datetime(raw)


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text)


def _infer_stance(title: str, text: str) -> str:
    lowered = f"{title} {text}".lower()
    if any(
        marker in lowered
        for marker in ("critic", "skeptic", "risk", "backlash", "hype", "fall short")
    ):
        return "critical"
    if any(
        marker in lowered for marker in ("official", "announced", "launch", "positive", "benefit")
    ):
        return "supportive"
    return "neutral"


def _tier_for_url(url: str) -> str:
    domain = urlparse(url).netloc.lower().removeprefix("www.")
    if (
        domain.endswith(".gov")
        or domain.endswith(".mil")
        or domain.endswith(".edu")
        or any(
            marker in domain
            for marker in (
                "openai.com",
                "whitehouse.gov",
                "europa.eu",
                "un.org",
                "worldbank.org",
                "unctad.org",
                "imo.org",
                "oecd.org",
                "imf.org",
            )
        )
    ):
        return "A"
    if any(
        marker in domain
        for marker in (
            "reuters.com",
            "apnews.com",
            "bbc.com",
            "nytimes.com",
            "ft.com",
            "bloomberg.com",
            "theguardian.com",
            "npr.org",
            "msn.com",
            "theverge.com",
            "arstechnica.com",
            "wired.com",
            "venturebeat.com",
            "techcrunch.com",
            "semafor.com",
            "axios.com",
            "economictimes.indiatimes.com",
            "thehindubusinessline.com",
            "financialexpress.com",
            "moneycontrol.com",
            "businesstoday.in",
            "deccanherald.com",
            "gulfnews.com",
            "ciol.com",
            "yahoo.com",
        )
    ):
        return "B"
    return "C"


def _infer_content_type(title: str, text: str, *, source_family: str) -> str:
    lowered = f"{title} {text[:400]}".lower()
    if source_family == "official":
        return "fact"
    if any(marker in lowered for marker in ("opinion", "op-ed", "column", "editorial")):
        return "opinion"
    if any(
        marker in lowered
        for marker in ("argues", "argued", "believes", "warns", "critics say", "supporters say")
    ):
        return "reported_opinion"
    if source_family in {"analysis", "video"} and any(
        marker in lowered for marker in ("analysis", "deep dive", "explained", "why", "how")
    ):
        return "mixed"
    if source_family == "reference":
        return "fact"
    return "analysis"


def _attribution_text(holder: str, content_type: str) -> str | None:
    normalized = holder.strip()
    if not normalized:
        return None
    if content_type in {"opinion", "reported_opinion", "mixed"}:
        return f"In {normalized}'s view"
    return None
