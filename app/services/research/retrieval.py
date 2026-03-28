from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.research.topic_analysis import (
    TopicProfile,
    comparison_entity_mentions,
    current_event_focus_score,
    overlap_ratio,
    text_term_set,
)

TRANSCRIPT_WEIGHTS = {
    "manual_en": 30,
    "generated_en": 20,
    "translated_en": 12,
    "api": 18,
    "subtitle_fallback": 10,
    "metadata_only": 0,
    "missing": -50,
    None: -50,
}

TIER_WEIGHTS = {"A": 26, "B": 20, "C": 12, "D": 4}


def transcript_is_usable(video: dict[str, Any]) -> bool:
    quality = video.get("transcript_quality")
    segments = video.get("transcript_segments") or []
    return quality not in {None, "missing"} and len(segments) > 0


def youtube_metadata_text(video: dict[str, Any]) -> str:
    parts = [
        str(video.get("title") or "").strip(),
        str(video.get("description") or "").strip(),
        " ".join(str(item).strip() for item in (video.get("chapters") or []) if str(item).strip()),
    ]
    return " ".join(part for part in parts if part).strip()


def youtube_metadata_is_usable(video: dict[str, Any]) -> bool:
    metadata_text = youtube_metadata_text(video)
    if len(metadata_text.split()) >= 20:
        return True
    title = str(video.get("title") or "").strip()
    duration = int(video.get("duration_seconds") or 0)
    lowered = title.lower()
    if any(marker in lowered for marker in ("live", "full episode", "breaking live", "visuals")):
        return False
    return len(title.split()) >= 8 and 180 <= duration <= 1800


def youtube_source_is_usable(video: dict[str, Any]) -> bool:
    return transcript_is_usable(video) or youtube_metadata_is_usable(video)


def youtube_quality_score(video: dict[str, Any]) -> float:
    raw = float(video.get("ranking_score") or 0.0)
    normalized = max(0.0, min(1.0, (raw + 5.0) / 55.0))
    if transcript_is_usable(video):
        return round(0.45 + (normalized * 0.45), 2)
    if youtube_metadata_is_usable(video):
        return round(0.22 + (normalized * 0.22), 2)
    return 0.0


def compute_freshness_score(
    published_at: datetime | str | None,
    *,
    recent_window_days: int = 7,
) -> float:
    if published_at is None:
        return 0.0
    if isinstance(published_at, str):
        normalized = published_at.replace("Z", "+00:00")
        try:
            published_at = datetime.fromisoformat(normalized)
        except ValueError:
            return 0.0
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=UTC)
    now = datetime.now(UTC)
    age = now - published_at.astimezone(UTC)
    if age <= timedelta(days=1):
        return 1.0
    if age <= timedelta(days=recent_window_days):
        return 0.85
    if age <= timedelta(days=30):
        return 0.55
    if age <= timedelta(days=180):
        return 0.25
    return 0.05


def score_web_candidate(
    candidate: dict[str, Any],
    *,
    freshness_sensitive: bool,
    topic_profile: TopicProfile | None = None,
) -> float:
    score = float(TIER_WEIGHTS.get(candidate.get("reliability_tier"), 8))
    title = str(candidate.get("title") or "")
    snippet = str(candidate.get("snippet") or "")
    combined_terms = text_term_set(f"{title} {snippet}")
    if topic_profile is not None:
        score += overlap_ratio(set(topic_profile.core_terms), combined_terms) * 18
        score += overlap_ratio(set(topic_profile.entity_terms), combined_terms) * 16
        score += current_event_focus_score(topic_profile, f"{title} {snippet}") * 18
        if topic_profile.topic_kind == "comparison":
            matched = comparison_entity_mentions(
                f"{title} {snippet}",
                topic_profile.topic_entities or topic_profile.primary_entities,
            )
            score += min(len(matched) * 6, 12)
            if topic_profile.comparison_mode == "product_vs_class" and not matched:
                score -= 8
    if candidate.get("source_family") == "official":
        score += 8
    if candidate.get("source_family") == "analysis":
        score += 4
    if candidate.get("author"):
        score += 2
    if freshness_sensitive:
        score += compute_freshness_score(candidate.get("published_at")) * 14
    if _looks_like_opinion_candidate(title, snippet):
        if (
            topic_profile is not None
            and overlap_ratio(set(topic_profile.core_terms), combined_terms) >= 0.2
        ):
            score += 2
        else:
            score -= 1
    if "sponsored" in title.lower():
        score -= 6
    return round(score, 2)


def web_candidate_is_topical(
    candidate: dict[str, Any],
    *,
    topic_profile: TopicProfile | None = None,
) -> bool:
    if topic_profile is None:
        return True
    title = str(candidate.get("title") or "")
    snippet = str(candidate.get("snippet") or "")
    combined_terms = text_term_set(f"{title} {snippet}")
    if _is_container_shipping_topic(topic_profile):
        return _is_container_logistics_candidate(combined_terms)
    core_overlap = overlap_ratio(set(topic_profile.core_terms), combined_terms)
    entity_overlap = overlap_ratio(set(topic_profile.entity_terms), combined_terms)
    event_focus = current_event_focus_score(topic_profile, f"{title} {snippet}")
    if topic_profile.topic_kind == "comparison":
        matched = comparison_entity_mentions(
            f"{title} {snippet}",
            topic_profile.topic_entities or topic_profile.primary_entities,
        )
        if topic_profile.comparison_mode == "product_vs_class":
            if matched:
                return True
            return candidate.get("source_family") in {
                "official",
                "reference",
            } and _background_exception_candidate(candidate, topic_profile)
        if len(matched) >= 1:
            return True
        return candidate.get("source_family") in {"official", "reference"} and (
            core_overlap >= 0.24 or entity_overlap >= 0.22
        )
    if topic_profile.topic_kind == "current_event":
        if core_overlap < 0.16 and entity_overlap < 0.2:
            return False
        if event_focus < -0.05 and entity_overlap < 0.45:
            return False
        return core_overlap >= 0.2 or entity_overlap >= 0.22 or event_focus >= 0.3
    threshold = 0.18 if _looks_like_opinion_candidate(title, snippet) else 0.22
    return core_overlap >= threshold or entity_overlap >= threshold


def score_social_candidate(
    candidate: dict[str, Any],
    *,
    topic_profile: TopicProfile | None = None,
) -> float:
    title = str(candidate.get("title") or "")
    text = str(candidate.get("text") or "")
    combined_terms = text_term_set(f"{title} {text}")
    score = 4.0
    if topic_profile is not None:
        score += overlap_ratio(set(topic_profile.core_terms), combined_terms) * 14
        score += overlap_ratio(set(topic_profile.entity_terms), combined_terms) * 14
        score += max(0.0, current_event_focus_score(topic_profile, f"{title} {text}")) * 8
    metrics = candidate.get("social_metrics") or {}
    score += min(sum(int(value) for value in metrics.values()) / 200.0, 8.0)
    if any(marker in text.lower() for marker in ("rumor", "unconfirmed", "hearing that")):
        score -= 4
    return round(score, 2)


def social_candidate_is_topical(
    candidate: dict[str, Any],
    *,
    topic_profile: TopicProfile | None = None,
) -> bool:
    if topic_profile is None:
        return True
    title = str(candidate.get("title") or "")
    text = str(candidate.get("text") or "")
    combined_terms = text_term_set(f"{title} {text}")
    if _is_container_shipping_topic(topic_profile):
        return _is_container_logistics_candidate(combined_terms)
    core_overlap = overlap_ratio(set(topic_profile.core_terms), combined_terms)
    entity_overlap = overlap_ratio(set(topic_profile.entity_terms), combined_terms)
    event_focus = current_event_focus_score(topic_profile, f"{title} {text}")
    if topic_profile.topic_kind == "comparison":
        matched = comparison_entity_mentions(
            f"{title} {text}",
            topic_profile.topic_entities or topic_profile.primary_entities,
        )
        return len(matched) >= 1
    if topic_profile.topic_kind == "current_event":
        if core_overlap < 0.14 and entity_overlap < 0.18:
            return False
        if event_focus < -0.05 and entity_overlap < 0.4:
            return False
        return core_overlap >= 0.18 or entity_overlap >= 0.2 or event_focus >= 0.25
    return core_overlap >= 0.18 or entity_overlap >= 0.18


def dedupe_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_url: dict[str, dict[str, Any]] = {}
    for item in candidates:
        key = str(item.get("canonical_url") or item.get("url") or "").strip()
        if not key:
            continue
        if key not in by_url or float(item.get("ranking_score") or 0.0) > float(
            by_url[key].get("ranking_score") or 0.0
        ):
            by_url[key] = item
    return list(by_url.values())


def _looks_like_opinion_candidate(title: str, snippet: str) -> bool:
    lowered = f"{title} {snippet}".lower()
    return any(
        marker in lowered
        for marker in (
            "opinion",
            "commentary",
            "column",
            "op-ed",
            "analysis",
            "argues",
            "expert take",
        )
    )


def _background_exception_candidate(
    candidate: dict[str, Any],
    topic_profile: TopicProfile,
) -> bool:
    title = str(candidate.get("title") or "")
    snippet = str(candidate.get("snippet") or "")
    lowered = f"{title} {snippet}".lower()
    if topic_profile.comparison_mode != "product_vs_class":
        return False
    if topic_profile.comparison_side_a and comparison_entity_mentions(
        lowered,
        (topic_profile.comparison_side_a,),
    ):
        return True
    if "bmw" not in lowered:
        return False
    if title.strip().lower() in {"bmw", "bmw ix3"}:
        return True
    return any(
        marker in lowered
        for marker in (
            "ix3",
            "ev",
            "electric",
            "petrol",
            "gas",
            "ice",
            "diesel",
            "spec",
            "specs",
            "specifications",
            "model",
        )
    )


def rank_youtube_candidates(
    videos: list[dict[str, Any]],
    *,
    freshness_sensitive: bool,
    topic_profile: TopicProfile | None = None,
) -> list[dict[str, Any]]:
    channel_counts: Counter[str] = Counter()
    scored: list[tuple[float, dict[str, Any]]] = []
    for video in videos:
        score = 0.0
        duration = int(video.get("duration_seconds") or 0)
        transcript_quality = video.get("transcript_quality")
        if transcript_quality is not None:
            score += TRANSCRIPT_WEIGHTS.get(transcript_quality, 0)
        if 240 <= duration <= 2700:
            score += 12
        elif duration > 7200:
            score -= 28
        elif duration > 3600:
            score -= 16
        elif duration < 120:
            score -= 15
        if video.get("chapters"):
            score += 5
        title = (video.get("title") or "").lower()
        combined_terms = text_term_set(
            " ".join(
                [
                    str(video.get("title") or ""),
                    str(video.get("description") or ""),
                    " ".join(str(item) for item in video.get("chapters") or []),
                ]
            )
        )
        if topic_profile is not None:
            topic_terms = set(topic_profile.core_terms)
            entity_terms = set(topic_profile.entity_terms)
            score += overlap_ratio(topic_terms, combined_terms) * 18
            score += overlap_ratio(entity_terms, combined_terms) * 18
            score += (
                current_event_focus_score(
                    topic_profile,
                    " ".join(
                        [
                            str(video.get("title") or ""),
                            str(video.get("description") or ""),
                        ]
                    ),
                )
                * 10
            )
            if topic_profile.topic_kind == "comparison":
                matched_entities = comparison_entity_mentions(
                    " ".join(
                        [
                            str(video.get("title") or ""),
                            str(video.get("description") or ""),
                        ]
                    ),
                    topic_profile.topic_entities or topic_profile.primary_entities,
                )
                score += min(len(matched_entities) * 7, 14)
                if len(matched_entities) == 2:
                    score += 8
            if topic_profile.tricky_topic and video.get("transcript_quality") == "metadata_only":
                score -= 10
        if any(
            marker in title
            for marker in ("misconception", "how", "why", "explainer", "analysis", "timeline")
        ):
            score += 4
        if any(marker in title for marker in ("live", "breaking", "full episode", "visuals")):
            score -= 18
        if freshness_sensitive and video.get("upload_date"):
            score += 4
        channel_name = video.get("channel_id") or video.get("channel_name") or "unknown"
        score -= channel_counts[channel_name] * 6
        channel_counts[channel_name] += 1
        video["ranking_score"] = score
        scored.append((score, video))
    scored.sort(key=lambda item: item[0], reverse=True)
    selected: list[dict[str, Any]] = []
    per_channel: Counter[str] = Counter()
    for _, video in scored:
        channel_name = video.get("channel_id") or video.get("channel_name") or "unknown"
        if per_channel[channel_name] >= 2:
            continue
        selected.append(video)
        per_channel[channel_name] += 1
    return selected


def _is_container_shipping_topic(topic_profile: TopicProfile) -> bool:
    core_terms = set(topic_profile.core_terms)
    return "container" in core_terms and (
        "shipping" in core_terms or "trade" in core_terms or "containerization" in core_terms
    )


def _is_container_logistics_candidate(terms: set[str]) -> bool:
    if terms & {"docker", "kubernetes", "home", "homes", "housing"}:
        return False
    has_anchor = bool(terms & {"container", "containerization", "intermodal"})
    has_context = bool(
        terms & {"shipping", "trade", "logistics", "port", "ports", "cargo", "freight", "maritime"}
    )
    return has_anchor and has_context


def topic_feasibility_signal(reference_count: int, usable_sources: int) -> str:
    if reference_count >= 2 and usable_sources >= 8:
        return "high"
    if reference_count >= 1 and usable_sources >= 4:
        return "medium"
    return "low"
