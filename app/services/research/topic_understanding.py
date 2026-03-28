from __future__ import annotations

import re
from collections import Counter

from app.core.settings import Settings
from app.schemas.request import PodcastRequest
from app.schemas.research import TopicEnrichmentSource, TopicUnderstandingBrief
from app.services.research.topic_analysis import build_topic_profile
from app.services.sources.web_search import GdeltDocClient, SearxngSearchClient
from app.services.sources.wikipedia_action_client import WikipediaActionClient
from app.services.sources.youtube_search import YouTubeSearchClient

_DOMAIN_MARKERS: dict[str, tuple[str, ...]] = {
    "automotive": ("bmw", "audi", "mercedes", "tesla", "ix3", "ev", "petrol", "ice", "car"),
    "technology": ("gpt", "openai", "model", "software", "ai", "release", "launch"),
    "industry": ("shipping", "container", "logistics", "trade", "port", "supply chain"),
    "geopolitics": ("ceasefire", "war", "military", "diplomacy", "government", "conflict"),
    "policy": ("policy", "law", "regulation", "tariff", "court"),
    "science": ("science", "chemistry", "physics", "fertilizer", "nitrogen"),
    "business": ("market", "sales", "pricing", "company", "consumer", "brand"),
    "entertainment": ("actor", "movie", "film", "celebrity", "box office", "franchise"),
    "history": ("history", "historical", "century", "era"),
}

_LATEST_MARKERS = ("latest", "recent", "breaking", "announced", "release", "released", "launch")
_COMPARISON_MARKERS = (" vs ", " versus ", " better than ", " worse than ", " or ")


class TopicUnderstandingService:
    def __init__(
        self,
        settings: Settings,
        web_search: SearxngSearchClient,
        news_search: GdeltDocClient,
        wikipedia_search: WikipediaActionClient,
        youtube_search: YouTubeSearchClient,
    ) -> None:
        self.settings = settings
        self.web_search = web_search
        self.news_search = news_search
        self.wikipedia_search = wikipedia_search
        self.youtube_search = youtube_search

    def understand(self, request: PodcastRequest) -> TopicUnderstandingBrief:
        profile = build_topic_profile(
            request.topic,
            audience=request.audience,
            angle=request.angle,
        )
        primary_subject = profile.comparison_side_a or self._primary_subject(profile, request.topic)
        comparison_target = profile.comparison_side_b or self._candidate_class_side(
            request.topic,
            profile.topic_domain,
        )
        debate_shape = self._debate_shape(profile, primary_subject, comparison_target)
        query_bundle = self._query_bundle(
            request,
            profile,
            primary_subject=primary_subject,
            comparison_target=comparison_target,
        )
        enrichment_sources = self._collect_sources(request, query_bundle, profile)
        combined_text = " ".join(
            [
                request.topic,
                request.audience or "",
                request.angle or "",
                *[source.title for source in enrichment_sources],
                *[source.snippet for source in enrichment_sources],
            ]
        )
        normalized_entities = self._normalized_entities(profile, enrichment_sources)
        candidate_domain = self._candidate_domain(profile.topic_domain, combined_text)
        candidate_topic_kind = self._candidate_topic_kind(profile, enrichment_sources)
        likely_freshness = self._likely_freshness(
            request.topic,
            enrichment_sources,
            candidate_domain,
        )
        comparison_mode = profile.comparison_mode
        candidate_side_a = primary_subject or self._candidate_side_from_entities(
            normalized_entities
        )
        candidate_side_b = comparison_target or self._candidate_class_side(
            request.topic,
            candidate_domain,
        )
        debate_goal = profile.debate_goal
        judgment_standard = self._judgment_standard(profile.comparison_mode, request.angle)
        confidence = self._confidence(
            profile,
            enrichment_sources,
            normalized_entities,
            candidate_domain,
        )
        warnings = self._warnings(
            profile,
            enrichment_sources,
            confidence,
            candidate_side_a,
            candidate_side_b,
        )
        agreement_hypotheses, disagreement_hypotheses = self._debate_hypotheses(
            request,
            profile.comparison_mode,
            candidate_domain,
            candidate_side_a,
            candidate_side_b,
        )
        return TopicUnderstandingBrief(
            raw_topic=request.topic,
            normalized_topic=profile.normalized_topic,
            primary_subject=primary_subject,
            comparison_target=comparison_target,
            debate_shape=debate_shape,
            extracted_keywords=list(profile.core_terms[:8]),
            normalized_entities=normalized_entities,
            candidate_domain=candidate_domain,  # type: ignore[arg-type]
            candidate_topic_kind=candidate_topic_kind,
            likely_freshness=likely_freshness,  # type: ignore[arg-type]
            likely_comparison_mode=comparison_mode,
            candidate_side_a=candidate_side_a,
            candidate_side_b=candidate_side_b,
            debate_goal=debate_goal,
            judgment_standard=judgment_standard,
            supportive_hypothesis=self._supportive_hypothesis(
                request,
                candidate_domain,
                candidate_side_a,
            ),
            critical_hypothesis=self._critical_hypothesis(
                request,
                candidate_domain,
                candidate_side_b,
            ),
            agreement_hypotheses=agreement_hypotheses,
            disagreement_hypotheses=disagreement_hypotheses,
            intent_signals=list(dict.fromkeys(profile.intent_signals)),
            confidence=confidence,
            warnings=warnings,
            query_bundle=query_bundle,
            enrichment_sources=enrichment_sources,
        )

    def _query_bundle(
        self,
        request: PodcastRequest,
        profile,
        *,
        primary_subject: str | None,
        comparison_target: str | None,
    ) -> list[str]:  # noqa: ANN001
        del request
        query_seed = primary_subject or self._keyword_query(profile)
        queries: list[str] = []
        if primary_subject:
            queries.extend(
                [
                    f"{primary_subject} review",
                    f"{primary_subject} specs",
                ]
            )
        else:
            queries.extend([query_seed, f"{query_seed} overview"])
        if comparison_target and primary_subject:
            queries.append(f"{primary_subject} vs {comparison_target}")
            queries.append(f"{primary_subject} driving feel")
        elif primary_subject:
            queries.append(f"{primary_subject} overview")
        if any(marker in profile.raw_topic.lower() for marker in _LATEST_MARKERS):
            queries.append(f"{query_seed} latest news")
        return list(dict.fromkeys(query.strip() for query in queries if query.strip()))[:5]

    def _collect_sources(
        self,
        request: PodcastRequest,
        query_bundle: list[str],
        profile,  # noqa: ANN001
    ) -> list[TopicEnrichmentSource]:
        sources: list[TopicEnrichmentSource] = []
        for query in query_bundle[:3]:
            results = self.web_search.search(query, topic_hint=request.topic, max_results=3)
            for item in results[:2]:
                sources.append(
                    TopicEnrichmentSource(
                        query=query,
                        channel="web_search",
                        title=str(item.get("title") or query),
                        url=str(item.get("url") or "") or None,
                        snippet=str(item.get("snippet") or ""),
                    )
                )
            if any(marker in query.lower() for marker in _LATEST_MARKERS):
                news_results = self.news_search.search(
                    query,
                    topic_hint=request.topic,
                    max_results=2,
                )
                for item in news_results[:2]:
                    sources.append(
                        TopicEnrichmentSource(
                            query=query,
                            channel="news_search",
                            title=str(item.get("title") or query),
                            url=str(item.get("url") or "") or None,
                            snippet=str(item.get("snippet") or ""),
                        )
                    )
        wiki_query = (
            profile.comparison_side_a
            or self._primary_subject(profile, request.topic)
            or self._keyword_query(profile)
        )
        try:
            wiki_results = self.wikipedia_search.search(wiki_query, limit=2)
        except Exception:  # noqa: BLE001
            wiki_results = []
        for item in wiki_results[:2]:
            title = str(item.get("title") or wiki_query)
            pageid = item.get("pageid")
            url = f"https://en.wikipedia.org/?curid={pageid}" if pageid else None
            sources.append(
                TopicEnrichmentSource(
                    query=wiki_query,
                    channel="wikipedia",
                    title=title,
                    url=url,
                    snippet=_strip_html(str(item.get("snippet") or "")),
                )
            )
        youtube_query = (
            profile.comparison_side_a
            or self._primary_subject(profile, request.topic)
            or self._keyword_query(profile)
        )
        try:
            videos = self.youtube_search.search(
                youtube_query,
                topic_hint=request.topic,
                max_results=2,
            )
        except Exception:  # noqa: BLE001
            videos = []
        for item in videos[:2]:
            video_id = str(item.get("id") or item.get("video_id") or "")
            url = f"https://www.youtube.com/watch?v={video_id}" if video_id else None
            sources.append(
                TopicEnrichmentSource(
                    query=youtube_query,
                    channel="youtube",
                    title=str(item.get("title") or youtube_query),
                    url=url,
                    snippet=str(item.get("description") or item.get("summary") or ""),
                )
            )
        deduped: list[TopicEnrichmentSource] = []
        seen: set[tuple[str, str, str]] = set()
        for source in sources:
            key = (source.channel, source.title.strip().lower(), (source.url or "").strip().lower())
            if key in seen:
                continue
            seen.add(key)
            deduped.append(source)
        return deduped[:12]

    def _candidate_domain(self, baseline_domain: str, combined_text: str) -> str:
        lowered = combined_text.lower()
        scores = Counter({baseline_domain: 2})
        for domain, markers in _DOMAIN_MARKERS.items():
            scores[domain] += sum(1 for marker in markers if marker in lowered)
        return scores.most_common(1)[0][0]

    @staticmethod
    def _candidate_topic_kind(profile, enrichment_sources: list[TopicEnrichmentSource]) -> str:  # noqa: ANN001
        if profile.topic_kind == "comparison":
            return "comparison"
        if any(marker in profile.raw_topic.lower() for marker in _LATEST_MARKERS):
            if any(source.channel == "news_search" for source in enrichment_sources):
                return "current_event"
        return profile.topic_kind

    def _likely_freshness(
        self,
        topic: str,
        enrichment_sources: list[TopicEnrichmentSource],
        candidate_domain: str,
    ) -> str:
        lowered = topic.lower()
        recent_hits = 0
        for source in enrichment_sources:
            text = f"{source.title} {source.snippet}".lower()
            if any(marker in text for marker in _LATEST_MARKERS):
                recent_hits += 1
        if candidate_domain == "automotive" and any(
            marker in lowered for marker in _LATEST_MARKERS
        ):
            return "mixed"
        if recent_hits >= 2 or re.search(r"\b20\d{2}\b", lowered):
            return "freshness-sensitive"
        if any(marker in lowered for marker in ("history", "modern", "current")):
            return "mixed"
        if any(source.channel == "news_search" for source in enrichment_sources):
            return "mixed"
        return "stable"

    @staticmethod
    def _normalized_entities(profile, enrichment_sources: list[TopicEnrichmentSource]) -> list[str]:  # noqa: ANN001
        entities = list(profile.topic_entities)
        for source in enrichment_sources:
            title = source.title
            if "bmw" in title.lower() and "ix3" in title.lower() and "BMW iX3" not in entities:
                entities.append("BMW iX3")
            for match in re.findall(
                r"\b(?:[A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2})\b",
                title,
            ):
                normalized = " ".join(match.split())
                if normalized.lower() in {"what", "why", "how", "latest news"}:
                    continue
                if normalized not in entities:
                    entities.append(normalized)
        return entities[:8]

    @staticmethod
    def _primary_subject(profile, topic: str) -> str | None:  # noqa: ANN001
        if profile.comparison_side_a:
            return profile.comparison_side_a
        lowered = topic.lower()
        if "bmw" in lowered and "ix3" in lowered:
            return "BMW iX3"
        if profile.topic_entities:
            return profile.topic_entities[0]
        if profile.primary_entities:
            return profile.primary_entities[0]
        return None

    @staticmethod
    def _keyword_query(profile) -> str:  # noqa: ANN001
        if profile.core_terms:
            return " ".join(profile.core_terms[:5])
        tokens = re.findall(r"[a-z0-9]+", profile.normalized_topic.lower())
        return " ".join(tokens[:5]) if tokens else profile.normalized_topic

    @staticmethod
    def _debate_shape(
        profile,  # noqa: ANN001
        primary_subject: str | None,
        comparison_target: str | None,
    ) -> str:
        if profile.topic_domain == "automotive" and primary_subject and comparison_target:
            return "product review with comparative tradeoffs"
        if profile.comparison_mode == "product_vs_class":
            return "product-vs-class tradeoff"
        if profile.topic_kind == "comparison":
            return "strict side-by-side comparison"
        if profile.topic_kind == "brand":
            return "brand thesis"
        if profile.topic_kind == "current_event":
            return "current-event explainer"
        return "debate explainer"

    @staticmethod
    def _candidate_side_from_entities(entities: list[str]) -> str | None:
        for entity in entities:
            lowered = entity.lower()
            if "bmw" in lowered and "ix3" in lowered:
                return "BMW iX3"
        return entities[0] if entities else None

    @staticmethod
    def _candidate_class_side(topic: str, candidate_domain: str) -> str | None:
        lowered = topic.lower()
        if candidate_domain == "automotive":
            if "petrol" in lowered:
                return "BMW petrol cars" if "bmw" in lowered else "petrol cars"
            if "ice" in lowered:
                return "BMW ICE cars" if "bmw" in lowered else "ICE cars"
            if "diesel" in lowered:
                return "BMW diesel cars" if "bmw" in lowered else "diesel cars"
        return None

    @staticmethod
    def _judgment_standard(comparison_mode: str | None, angle: str | None) -> str:
        if angle and angle.strip():
            return angle.strip()
        if comparison_mode == "product_vs_class":
            return (
                "Which option is more sophisticated, more brand-authentic, and the better "
                "ownership proposition."
            )
        return "Which interpretation best fits the topic and the strongest available material."

    @staticmethod
    def _supportive_hypothesis(
        request: PodcastRequest,
        candidate_domain: str,
        candidate_side_a: str | None,
    ) -> str:
        if candidate_domain == "automotive" and candidate_side_a:
            return (
                f"The strongest affirmative case is that {candidate_side_a} "
                "represents real progress."
            )
        return (
            f"The strongest affirmative reading is that {request.topic} "
            "matters more than it first appears."
        )

    @staticmethod
    def _critical_hypothesis(
        request: PodcastRequest,
        candidate_domain: str,
        candidate_side_b: str | None,
    ) -> str:
        if candidate_domain == "automotive" and candidate_side_b:
            return f"The strongest challenge is that {candidate_side_b} still win on key tradeoffs."
        return (
            f"The strongest challenge is that {request.topic} is overstated or framed too narrowly."
        )

    @staticmethod
    def _debate_hypotheses(
        request: PodcastRequest,
        comparison_mode: str | None,
        candidate_domain: str,
        candidate_side_a: str | None,
        candidate_side_b: str | None,
    ) -> tuple[list[str], list[str]]:
        if comparison_mode == "product_vs_class":
            agreement = [
                (
                    "There is a real baseline tradeoff between engineering progress "
                    "and ownership habits."
                ),
                "Both sides need a fair factual baseline before value judgments start.",
            ]
            disagreement = [
                (
                    f"Whether {candidate_side_a or 'the named product'} improves the category "
                    f"enough to outweigh what {candidate_side_b or 'the legacy class'} "
                    "still does better."
                ),
                (
                    "Whether sophistication should mean software and packaging "
                    "or emotional driving feel."
                ),
            ]
            return agreement, disagreement
        if candidate_domain == "geopolitics":
            return (
                ["There is a baseline timeline and stake structure serious sources largely share."],
                ["The main disagreement is about responsibility, leverage, and likely outcomes."],
            )
        return (
            ["Serious sources usually share at least one factual baseline worth anchoring early."],
            ["The interesting disagreement is about significance, tradeoffs, or interpretation."],
        )

    @staticmethod
    def _confidence(
        profile,  # noqa: ANN001
        enrichment_sources: list[TopicEnrichmentSource],
        normalized_entities: list[str],
        candidate_domain: str,
    ) -> float:
        score = 0.25
        if enrichment_sources:
            score += min(len(enrichment_sources) * 0.04, 0.28)
        if normalized_entities:
            score += min(len(normalized_entities) * 0.03, 0.15)
        if candidate_domain == profile.topic_domain:
            score += 0.18
        if profile.comparison_mode and profile.comparison_sides_confident:
            score += 0.14
        return round(min(score, 0.98), 2)

    @staticmethod
    def _warnings(
        profile,  # noqa: ANN001
        enrichment_sources: list[TopicEnrichmentSource],
        confidence: float,
        candidate_side_a: str | None,
        candidate_side_b: str | None,
    ) -> list[str]:
        warnings = list(profile.classification_warnings)
        if not enrichment_sources:
            warnings.append("step_zero_search_thin")
        if confidence < 0.45:
            warnings.append("understanding_low_confidence")
        if profile.comparison_mode and not candidate_side_a:
            warnings.append("understanding_missing_side_a")
        if profile.comparison_mode == "product_vs_class" and not candidate_side_b:
            warnings.append("understanding_missing_side_b")
        return list(dict.fromkeys(warnings))


def _strip_html(text: str) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", text)
    return " ".join(cleaned.split())
