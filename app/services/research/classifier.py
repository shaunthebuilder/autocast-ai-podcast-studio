from __future__ import annotations

import re
from datetime import UTC, datetime

from app.schemas.request import PodcastRequest
from app.schemas.research import IntentFrame, TopicClassification, TopicUnderstandingBrief
from app.services.research.topic_analysis import build_topic_profile

_FRESHNESS_MARKERS = {
    "today",
    "latest",
    "recent",
    "breaking",
    "launch",
    "launched",
    "release",
    "released",
    "announced",
    "news",
    "update",
    "updated",
    "war",
    "conflict",
    "election",
    "ceasefire",
    "tariffs",
}


class TopicClassifier:
    def classify(
        self,
        request: PodcastRequest,
        understanding: TopicUnderstandingBrief | None = None,
    ) -> TopicClassification:
        profile = build_topic_profile(
            request.topic,
            audience=request.audience,
            angle=request.angle,
        )
        freshness = self._resolve_freshness_policy(request.topic, understanding)
        topic_kind = (
            understanding.candidate_topic_kind
            if understanding is not None and understanding.confidence >= 0.45
            else profile.topic_kind
        )
        topic_domain = (
            understanding.candidate_domain
            if understanding is not None and understanding.confidence >= 0.4
            else profile.topic_domain
        )
        comparison_mode = (
            understanding.likely_comparison_mode
            if understanding is not None and understanding.likely_comparison_mode
            else profile.comparison_mode
        )
        comparison_subtype = profile.comparison_subtype
        if comparison_subtype is None and topic_kind == "comparison":
            if topic_domain == "automotive":
                comparison_subtype = "comparison_product"
            elif topic_domain == "entertainment":
                comparison_subtype = "comparison_entertainment"
            elif topic_domain == "geopolitics":
                comparison_subtype = "comparison_current_event"
            else:
                comparison_subtype = "comparison_generic"
        comparison_side_a = (
            understanding.primary_subject
            if understanding is not None and understanding.primary_subject
            else understanding.candidate_side_a
            if understanding is not None and understanding.candidate_side_a
            else profile.comparison_side_a
        )
        comparison_side_b = (
            understanding.comparison_target
            if understanding is not None and understanding.comparison_target
            else understanding.candidate_side_b
            if understanding is not None and understanding.candidate_side_b
            else profile.comparison_side_b
        )
        understanding_sources = (
            understanding.enrichment_sources if understanding is not None else []
        )
        understanding_confidence = understanding.confidence if understanding is not None else 0.0
        intent_signals = list(profile.intent_signals)
        if understanding is not None:
            intent_signals.extend(understanding.intent_signals)
        topic_entities = list(profile.topic_entities)
        if understanding is not None and understanding.normalized_entities:
            topic_entities = list(
                dict.fromkeys([*understanding.normalized_entities, *topic_entities])
            )
        classification_warnings = list(profile.classification_warnings)
        if understanding is not None:
            classification_warnings.extend(understanding.warnings)
        classification_warnings = list(dict.fromkeys(classification_warnings))
        judgment_standard = (
            understanding.judgment_standard
            if understanding is not None and understanding.judgment_standard
            else (request.angle or "").strip()
        )
        return TopicClassification(
            raw_topic=request.topic,
            normalized_topic=profile.normalized_topic,
            topic_kind=topic_kind,  # type: ignore[arg-type]
            comparison_subtype=comparison_subtype,
            comparison_mode=comparison_mode,
            comparison_side_a=comparison_side_a,
            comparison_side_b=comparison_side_b,
            comparison_sides_confident=(
                bool(comparison_side_a and comparison_side_b) or profile.comparison_sides_confident
            ),
            debate_goal=(
                understanding.debate_goal
                if understanding is not None and understanding.debate_goal
                else profile.debate_goal
            ),
            judgment_standard=judgment_standard,
            intent_signals=list(dict.fromkeys(intent_signals)),
            topic_entities=topic_entities,
            classification_warnings=classification_warnings,
            understanding_confidence=understanding_confidence,
            understanding_sources=understanding_sources,
            intent_frame=self._intent_frame(
                profile,
                request,
                comparison_mode=comparison_mode,
                comparison_side_a=comparison_side_a,
                comparison_side_b=comparison_side_b,
                judgment_standard=judgment_standard,
                primary_subject=(
                    understanding.primary_subject if understanding is not None else None
                ),
                comparison_target=(
                    understanding.comparison_target if understanding is not None else None
                ),
            ),
            topic_domain=topic_domain,  # type: ignore[arg-type]
            freshness_policy_hint=freshness,  # type: ignore[arg-type]
            opposition_frame=profile.opposition_frame,
            research_posture=profile.research_posture,
            reasoning_notes=self._reasoning_notes(
                profile,
                freshness,
                request,
                understanding=understanding,
                topic_kind=topic_kind,
                topic_domain=topic_domain,
                comparison_mode=comparison_mode,
            ),
        )

    @staticmethod
    def _guess_freshness_policy(topic: str) -> str:
        lowered = topic.lower()
        automotive_topic = any(
            marker in lowered
            for marker in (
                "bmw",
                "audi",
                "mercedes",
                "tesla",
                "car",
                "cars",
                "ev",
                "petrol",
            )
        )
        if automotive_topic and not re.search(r"\b20\d{2}\b", lowered):
            if any(marker in lowered for marker in ("today", "breaking", "just announced")):
                return "freshness-sensitive"
            if any(
                marker in lowered for marker in ("latest", "new", "best yet", "most sophisticated")
            ):
                return "mixed"
        if any(marker in lowered for marker in _FRESHNESS_MARKERS):
            return "freshness-sensitive"
        years = {int(match) for match in re.findall(r"\b(20\d{2})\b", lowered)}
        current_year = datetime.now(UTC).year
        if years and max(years) >= current_year - 1:
            return "freshness-sensitive"
        if years or any(marker in lowered for marker in ("history", "modern", "current")):
            return "mixed"
        return "stable"

    @staticmethod
    def _resolve_freshness_policy(
        topic: str,
        understanding: TopicUnderstandingBrief | None,
    ) -> str:
        if understanding is not None and understanding.confidence >= 0.35:
            return understanding.likely_freshness
        return TopicClassifier._guess_freshness_policy(topic)

    @staticmethod
    def _reasoning_notes(
        profile,
        freshness: str,
        request: PodcastRequest,
        *,
        understanding: TopicUnderstandingBrief | None = None,
        topic_kind: str | None = None,
        topic_domain: str | None = None,
        comparison_mode: str | None = None,
    ) -> list[str]:  # noqa: ANN001
        notes = [
            f"Topic kind: {topic_kind or profile.topic_kind}.",
            f"Domain: {topic_domain or profile.topic_domain}.",
            f"Debate shape: {profile.opposition_frame}.",
            profile.research_posture,
        ]
        if understanding is not None:
            notes.append(
                f"Topic understanding confidence: {understanding.confidence:.2f} "
                f"from {len(understanding.enrichment_sources)} enrichment sources."
            )
        if profile.debate_goal:
            notes.append(f"Debate goal: {profile.debate_goal}")
        if request.angle:
            notes.append(f"User angle: {request.angle.strip()}")
        if request.audience:
            notes.append(f"Audience: {request.audience.strip()}")
        if profile.classification_warnings:
            notes.append(
                "Classification warnings: " + ", ".join(profile.classification_warnings) + "."
            )
        if freshness == "freshness-sensitive":
            notes.append(
                "Bias toward recent reporting, official timelines, and unresolved updates."
            )
        effective_kind = topic_kind or profile.topic_kind
        effective_mode = comparison_mode or profile.comparison_mode
        if effective_kind == "comparison":
            if effective_mode == "product_vs_class":
                notes.append(
                    "This is a product-vs-class tradeoff debate; do not demand "
                    "symmetric source counts."
                )
            else:
                notes.append(
                    "Build balanced evidence for both named sides before judging the winner."
                )
        elif profile.topic_kind in {"canonical", "generic"}:
            notes.append(
                "Avoid fake balance; use the opposing side to surface limits, costs, and tradeoffs."
            )
        return notes

    @staticmethod
    def _intent_frame(
        profile,
        request: PodcastRequest,
        *,
        comparison_mode: str | None = None,
        comparison_side_a: str | None = None,
        comparison_side_b: str | None = None,
        judgment_standard: str = "",
        primary_subject: str | None = None,
        comparison_target: str | None = None,
    ) -> IntentFrame:  # noqa: ANN001
        audience = (request.audience or "").strip()
        angle = (request.angle or "").strip()
        effective_mode = comparison_mode or profile.comparison_mode
        effective_side_a = comparison_side_a or profile.comparison_side_a
        effective_side_b = comparison_side_b or profile.comparison_side_b
        if effective_mode == "product_vs_class":
            resolved_standard = (
                judgment_standard
                or angle
                or (
                    "Which option is more sophisticated, more brand-authentic, "
                    "and the better ownership proposition."
                )
            )
            desired_disagreement = (
                "Whether the named product represents genuine progress "
                "or gives up too much of the legacy class experience."
            )
            debate_mode = "tradeoff"
        elif profile.topic_kind == "comparison":
            resolved_standard = (
                judgment_standard
                or angle
                or ("Which side has the stronger evidence under a fair shared standard.")
            )
            desired_disagreement = (
                "Where the comparison is fair, and where the framing itself breaks down."
            )
            debate_mode = "strict_comparison"
        else:
            resolved_standard = (
                judgment_standard
                or angle
                or ("Which claims are strongest, and which tradeoffs matter most.")
            )
            desired_disagreement = "Which interpretation best fits the evidence."
            debate_mode = "debate"
        if audience:
            desired_disagreement = f"{desired_disagreement} Audience context: {audience}."
        return IntentFrame(
            primary_subject=primary_subject or effective_side_a,
            comparison_target=comparison_target or effective_side_b,
            topic_entities=list(
                dict.fromkeys(
                    [
                        *(profile.topic_entities or []),
                        *([effective_side_a] if effective_side_a else []),
                        *([effective_side_b] if effective_side_b else []),
                    ]
                )
            ),
            comparison_mode=effective_mode,
            comparison_side_a=effective_side_a,
            comparison_side_b=effective_side_b,
            judgment_standard=resolved_standard,
            desired_disagreement=desired_disagreement,
            debate_mode=debate_mode,
        )
