from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime

from app.schemas.research import (
    AgreementPoint,
    ContradictionNote,
    DebateAngle,
    EvidenceClaim,
    FactClaimCard,
    KeyActor,
    KeyNumber,
    OpenQuestion,
    ResearchAcceptanceThresholds,
    ResearchCoverageReport,
    ResearchDossier,
    SourceDocument,
    TimelineEvent,
    ViewpointCard,
)
from app.schemas.research_quality import ResearchCoherenceReport
from app.services.research.acceptance import build_coverage_report

_NUMBER_RE = re.compile(r"\b\d[\d,]*(?:\.\d+)?(?:%| million| billion| trillion|x)?\b", re.I)
_ACTOR_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b")


def build_research_dossier(
    topic: str,
    *,
    claims: list[EvidenceClaim],
    sources: list[SourceDocument],
    recent_window_days: int,
    thresholds: ResearchAcceptanceThresholds,
    coherence_report: ResearchCoherenceReport | None = None,
    accepted_claim_count: int = 0,
) -> ResearchDossier:
    fact_claim_cards = build_claim_cards(claims, sources)
    viewpoint_cards = build_viewpoint_cards(claims, sources)
    agreement_points = build_agreement_points(topic, fact_claim_cards, viewpoint_cards)
    contradictions = build_contradictions(
        topic,
        claims,
        sources,
        target=thresholds.contradiction_target,
    )
    coverage_report = build_coverage_report(
        sources,
        fact_claim_cards,
        contradictions,
        viewpoint_cards=viewpoint_cards,
        agreement_point_count=len(agreement_points),
        recent_window_days=recent_window_days,
        thresholds=thresholds,
        coherence_report=coherence_report,
        accepted_claim_count=accepted_claim_count,
    )
    return ResearchDossier(
        topic_brief=build_topic_brief(topic, claims, coverage_report),
        timeline_events=build_timeline_events(sources),
        key_actors=build_key_actors(sources),
        key_numbers=build_key_numbers(sources),
        agreement_points=agreement_points,
        debate_angles=build_debate_angles(fact_claim_cards, viewpoint_cards, contradictions),
        contradictions=contradictions,
        open_questions=build_open_questions(fact_claim_cards, viewpoint_cards, coverage_report),
        fact_claim_cards=fact_claim_cards,
        viewpoint_cards=viewpoint_cards,
        claim_cards=fact_claim_cards,
        coverage_report=coverage_report,
    )


def build_claim_cards(
    claims: list[EvidenceClaim], sources: list[SourceDocument]
) -> list[FactClaimCard]:
    source_lookup = {source.source_id: source for source in sources}
    cards: list[FactClaimCard] = []
    for claim in claims:
        supporting_sources = [
            source_lookup[source_id]
            for source_id in claim.supporting_source_ids
            if source_id in source_lookup
        ]
        non_social_count = sum(1 for source in supporting_sources if not source.is_social)
        recent_support_count = sum(
            1 for source in supporting_sources if source.freshness_score >= 0.7
        )
        tiers = sorted({source.reliability_tier for source in supporting_sources})
        social_only = bool(supporting_sources) and all(
            source.is_social for source in supporting_sources
        )
        if claim.status == "supported" and non_social_count >= 2:
            support_level = "strong"
        elif claim.status != "unsupported" and non_social_count >= 1:
            support_level = "moderate"
        else:
            support_level = "weak"
        cards.append(
            FactClaimCard(
                claim_id=claim.claim_id,
                claim_text=claim.claim_text,
                subtopic=claim.subtopic,
                support_level=support_level,
                supporting_source_ids=claim.supporting_source_ids,
                reliability_tiers=tiers,
                recent_support_count=recent_support_count,
                non_social_support_count=non_social_count,
                social_only=social_only,
                tension=claim.contradictions[0] if claim.contradictions else None,
                safe_to_narrate_as_fact=(not social_only and claim.status == "supported"),
            )
        )
    return cards


def build_viewpoint_cards(
    claims: list[EvidenceClaim],
    sources: list[SourceDocument],
) -> list[ViewpointCard]:
    claim_lookup = {claim.claim_id: claim for claim in claims}
    cards: list[ViewpointCard] = []
    seen: set[tuple[str, str]] = set()
    for source in sources:
        if source.content_type not in {"analysis", "opinion", "reported_opinion", "mixed"}:
            continue
        snippets = _viewpoint_snippets(source)
        if not snippets:
            continue
        supporting_fact_claim_ids = [
            claim_id
            for claim_id, claim in claim_lookup.items()
            if source.source_id in claim.supporting_source_ids
        ]
        signal_strength = (
            "strong"
            if source.reliability_tier in {"A", "B"} and not source.is_social
            else "moderate"
            if source.quality_score >= 0.45
            else "weak"
        )
        for snippet in snippets[:2]:
            key = (source.source_id, snippet.lower())
            if key in seen:
                continue
            seen.add(key)
            cards.append(
                ViewpointCard(
                    viewpoint_id=f"view_{len(cards) + 1:02d}",
                    viewpoint_text=snippet,
                    subtopic=_best_matching_subtopic(snippet, claims),
                    signal_strength=signal_strength,  # type: ignore[arg-type]
                    source_ids=[source.source_id],
                    source_family=source.source_family,
                    source_platforms=[source.platform],
                    speaker_name=source.opinion_holder or source.speaker_name or source.author,
                    attribution_text=(source.attribution_text or _default_attribution_text(source)),
                    stance=source.stance,
                    opinion_confidence=_viewpoint_confidence(source, snippet),
                    supporting_fact_claim_ids=supporting_fact_claim_ids[:3],
                    rebuttal_fact_claim_ids=[],
                    is_social=source.is_social,
                )
            )
    return cards[:12]


def build_agreement_points(
    topic: str,
    fact_claim_cards: list[FactClaimCard],
    viewpoint_cards: list[ViewpointCard],
) -> list[AgreementPoint]:
    points: list[AgreementPoint] = []
    strong_facts = [
        card for card in fact_claim_cards if card.support_level in {"strong", "moderate"}
    ]
    for card in strong_facts[:2]:
        points.append(
            AgreementPoint(
                statement=(
                    f"Serious sources broadly agree that {card.claim_text.rstrip('.').lower()}."
                ),
                source_ids=card.supporting_source_ids[:3],
            )
        )
    if not points:
        for card in viewpoint_cards:
            if card.stance == "neutral" or card.supporting_fact_claim_ids:
                points.append(
                    AgreementPoint(
                        statement=(
                            "Across the debate, there is still overlap around "
                            f"{card.subtopic.lower()}."
                        ),
                        source_ids=card.source_ids[:3],
                    )
                )
                break
    if not points:
        points.append(
            AgreementPoint(
                statement=(
                    f"The baseline chronology and stakes around {topic} are still clearer than "
                    "the disputed interpretations."
                ),
                source_ids=[],
            )
        )
    return points[:3]


def build_topic_brief(
    topic: str,
    claims: list[EvidenceClaim],
    coverage_report,
) -> str:
    supported = [claim.claim_text for claim in claims if claim.status == "supported"][:4]
    weak = [claim.subtopic for claim in claims if claim.status == "weak"][:2]
    sentences = [f"The research dossier for {topic} is built for debate, not just grounding."]
    if supported:
        sentences.append("High-confidence angles: " + "; ".join(supported) + ".")
    if weak:
        sentences.append("Areas still contested or thin: " + ", ".join(weak) + ".")
    sentences.append(
        f"Coverage spans {coverage_report.accepted_source_count} accepted sources across "
        f"{len(coverage_report.source_family_counts)} source families and "
        f"{coverage_report.domain_diversity} domains."
    )
    if coverage_report.proceed_with_warnings and coverage_report.advisory_summary:
        sentences.append(coverage_report.advisory_summary)
    if coverage_report.viewpoint_coverage.card_count:
        sentences.append(
            f"The dossier also preserves {coverage_report.viewpoint_coverage.card_count} "
            "clearly attributed viewpoints for the hosts to debate."
        )
    return " ".join(sentences)


def build_timeline_events(sources: list[SourceDocument]) -> list[TimelineEvent]:
    items: list[tuple[datetime, SourceDocument]] = []
    for source in sources:
        when = source.published_at or source.last_updated_at
        if when is None:
            continue
        items.append((when, source))
    items.sort(key=lambda item: item[0], reverse=True)
    events: list[TimelineEvent] = []
    for when, source in items[:6]:
        events.append(
            TimelineEvent(
                label=source.title,
                event_date=when.date().isoformat(),
                significance=source.summary[:160] or source.source_kind,
                source_ids=[source.source_id],
            )
        )
    return events


def build_key_actors(sources: list[SourceDocument]) -> list[KeyActor]:
    actor_sources: dict[str, list[str]] = defaultdict(list)
    actor_roles: dict[str, str] = {}
    for source in sources:
        seeds = [source.author or "", source.channel_name or "", source.page_title or ""]
        text = " ".join([source.title, source.summary[:220], *seeds])
        for match in _ACTOR_RE.findall(text):
            if len(match.split()) == 1 and match.lower() in {"The", "This", "That"}:
                continue
            actor_sources[match].append(source.source_id)
            if source.is_primary:
                actor_roles.setdefault(match, "official or primary actor")
            elif source.is_social:
                actor_roles.setdefault(match, "social narrator or witness")
            else:
                actor_roles.setdefault(match, "reported actor or commentator")
    actors = sorted(actor_sources.items(), key=lambda item: len(item[1]), reverse=True)
    return [
        KeyActor(name=name, role=actor_roles.get(name, "relevant actor"), source_ids=ids[:4])
        for name, ids in actors[:6]
    ]


def build_key_numbers(sources: list[SourceDocument]) -> list[KeyNumber]:
    numbers: list[KeyNumber] = []
    seen: set[str] = set()
    for source in sources:
        text = f"{source.title}. {source.summary}. {source.cleaned_text[:400]}"
        for match in _NUMBER_RE.findall(text):
            if match in seen:
                continue
            seen.add(match)
            numbers.append(
                KeyNumber(
                    label=f"Notable figure from {source.title[:40]}",
                    value=match,
                    context=source.summary[:160] or source.title,
                    source_ids=[source.source_id],
                )
            )
            if len(numbers) >= 6:
                return numbers
    return numbers


def build_debate_angles(
    fact_claim_cards: list[FactClaimCard],
    viewpoint_cards: list[ViewpointCard],
    contradictions: list[ContradictionNote],
) -> list[DebateAngle]:
    supported = [card for card in fact_claim_cards if card.support_level != "weak"]
    viewpoints_by_subtopic: dict[str, list[ViewpointCard]] = defaultdict(list)
    for card in viewpoint_cards:
        viewpoints_by_subtopic[card.subtopic].append(card)
    angles: list[DebateAngle] = []
    for index, card in enumerate(supported[:4], start=1):
        counter_refs = [
            item.claim_id for item in fact_claim_cards if item.subtopic != card.subtopic
        ][:2]
        supporting_viewpoints = [
            item.viewpoint_id for item in viewpoints_by_subtopic.get(card.subtopic, [])
        ][:2]
        counter_viewpoints = [
            item.viewpoint_id
            for item in viewpoint_cards
            if item.subtopic != card.subtopic and item.stance != "neutral"
        ][:2]
        angles.append(
            DebateAngle(
                angle=f"Angle {index}: {card.claim_text}",
                supporting_claim_ids=[card.claim_id],
                counter_claim_ids=counter_refs,
                supporting_viewpoint_ids=supporting_viewpoints,
                counter_viewpoint_ids=counter_viewpoints,
                tension=card.tension
                or (
                    contradictions[index - 1].statement
                    if len(contradictions) >= index
                    else "The evidence points in more than one direction."
                ),
            )
        )
    return angles


def build_contradictions(
    topic: str,
    claims: list[EvidenceClaim],
    sources: list[SourceDocument],
    *,
    target: int,
) -> list[ContradictionNote]:
    contradictions: list[ContradictionNote] = []
    opposing = [
        source for source in sources if source.stance in {"critical", "skeptical", "opposed"}
    ]
    favorable = [
        source for source in sources if source.stance in {"supportive", "positive", "official"}
    ]
    if opposing and favorable:
        contradictions.append(
            ContradictionNote(
                statement=f"Coverage of {topic} splits between optimistic and skeptical readings.",
                source_ids=[favorable[0].source_id, opposing[0].source_id],
                resolution=(
                    "Use this split as a live tension rather than forcing a single neat verdict."
                ),
            )
        )
    weak_claims = [claim for claim in claims if claim.status == "weak"]
    for claim in weak_claims[: max(0, target - len(contradictions))]:
        contradictions.append(
            ContradictionNote(
                statement=f"{claim.subtopic} remains contested: {claim.claim_text}",
                source_ids=claim.supporting_source_ids[:3],
                resolution=(
                    "Surface the uncertainty explicitly in the episode instead of flattening it."
                ),
            )
        )
    while len(contradictions) < target and claims:
        claim = claims[len(contradictions) % len(claims)]
        contradictions.append(
            ContradictionNote(
                statement=f"A core tension in {topic} is whether {claim.claim_text.lower()}",
                source_ids=claim.supporting_source_ids[:2],
                resolution=(
                    "Pair the strongest mechanism claim with the strongest downside or rebuttal."
                ),
            )
        )
    return contradictions[:target]


def build_open_questions(
    fact_claim_cards: list[FactClaimCard],
    viewpoint_cards: list[ViewpointCard],
    coverage_report: ResearchCoverageReport,
) -> list[OpenQuestion]:
    questions = [
        OpenQuestion(
            question=f"What evidence would make {card.subtopic.lower()} decisively stronger?",
            source_ids=card.supporting_source_ids[:2],
        )
        for card in fact_claim_cards
        if card.support_level == "weak"
    ]
    if coverage_report.viewpoint_coverage.card_count == 0:
        questions.append(
            OpenQuestion(
                question=(
                    "Which named experts, operators, or critics have the sharpest "
                    "interpretation of the topic?"
                )
            )
        )
    elif not viewpoint_cards:
        questions.append(
            OpenQuestion(question="Which viewpoints are missing from the current debate framing?")
        )
    if coverage_report.recent_source_count == 0:
        questions.append(
            OpenQuestion(question="What changed most recently, and who reported it first?")
        )
    return questions[:6]


def build_evidence_graph(
    claims: list[EvidenceClaim], sources: list[SourceDocument]
) -> dict[str, object]:
    viewpoint_cards = build_viewpoint_cards(claims, sources)
    return {
        "nodes": [
            *[
                {
                    "id": source.source_id,
                    "type": "source",
                    "label": source.title,
                    "family": source.source_family,
                }
                for source in sources
            ],
            *[
                {
                    "id": claim.claim_id,
                    "type": "claim",
                    "label": claim.claim_text,
                    "status": claim.status,
                }
                for claim in claims
            ],
            *[
                {
                    "id": card.viewpoint_id,
                    "type": "viewpoint",
                    "label": card.viewpoint_text,
                    "speaker_name": card.speaker_name,
                }
                for card in viewpoint_cards
            ],
        ],
        "edges": [
            {"source": source_id, "target": claim.claim_id, "type": "supports"}
            for claim in claims
            for source_id in claim.supporting_source_ids
        ]
        + [
            {"source": source_id, "target": card.viewpoint_id, "type": "expresses"}
            for card in viewpoint_cards
            for source_id in card.source_ids
        ],
    }


def build_source_clusters(sources: list[SourceDocument]) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str], list[SourceDocument]] = defaultdict(list)
    for source in sources:
        grouped[(source.source_family, source.reliability_tier)].append(source)
    clusters: list[dict[str, object]] = []
    for (family, tier), items in sorted(grouped.items()):
        clusters.append(
            {
                "source_family": family,
                "reliability_tier": tier,
                "count": len(items),
                "domains": sorted({item.domain for item in items if item.domain}),
                "sources": [item.source_id for item in items],
            }
        )
    return clusters


def _viewpoint_snippets(source: SourceDocument) -> list[str]:
    snippets: list[str] = []
    if source.summary:
        snippets.append(source.summary.strip().rstrip(".") + ".")
    if source.cleaned_text:
        for chunk in re.split(r"(?<=[.!?])\s+", source.cleaned_text[:700]):
            text = " ".join(chunk.split()).strip()
            if len(text.split()) < 8:
                continue
            lowered = text.lower()
            if source.content_type in {"opinion", "reported_opinion"} or any(
                marker in lowered
                for marker in (
                    "argues",
                    "argued",
                    "believes",
                    "warns",
                    "critic",
                    "skeptic",
                    "supporters say",
                    "critics say",
                    "in view of",
                )
            ):
                snippets.append(text.rstrip(".") + ".")
    deduped: list[str] = []
    seen: set[str] = set()
    for snippet in snippets:
        normalized = snippet.lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(snippet)
    return deduped[:3]


def _best_matching_subtopic(snippet: str, claims: list[EvidenceClaim]) -> str:
    lowered = snippet.lower()
    for claim in claims:
        if claim.subtopic.lower() in lowered:
            return claim.subtopic
    return claims[0].subtopic if claims else "Topic debate"


def _default_attribution_text(source: SourceDocument) -> str:
    holder = source.opinion_holder or source.speaker_name or source.author or source.title
    return f"In {holder}'s view"


def _viewpoint_confidence(source: SourceDocument, snippet: str) -> float:
    confidence = 0.45
    if source.content_type in {"opinion", "reported_opinion"}:
        confidence += 0.2
    if source.reliability_tier in {"A", "B"}:
        confidence += 0.1
    if source.stance != "neutral":
        confidence += 0.05
    if len(snippet.split()) >= 14:
        confidence += 0.05
    return round(min(confidence, 0.95), 2)
