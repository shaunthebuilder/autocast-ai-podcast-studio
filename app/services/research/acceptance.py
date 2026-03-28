from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.settings import Settings
from app.schemas.research import (
    CURRENT_RESEARCH_CONTRACT_VERSION,
    ContradictionNote,
    FactClaimCard,
    ResearchAcceptanceThresholds,
    ResearchCoverageReport,
    ResearchPlan,
    ResearchTrackCoverageSummary,
    SourceDocument,
    ViewpointCard,
)
from app.schemas.research_quality import ResearchCoherenceReport


def resolve_acceptance_thresholds(
    settings: Settings,
    *,
    plan: ResearchPlan,
    coherence_report: ResearchCoherenceReport | None = None,
) -> ResearchAcceptanceThresholds:
    profile = _acceptance_profile(plan, coherence_report)
    if profile == "comparison":
        return ResearchAcceptanceThresholds(
            profile=profile,
            accepted_source_target=6,
            source_family_target=2,
            domain_target=1,
            recent_target=0,
            tier_ab_target=2,
            claim_target=max(5, settings.research_target_claim_cards - 4),
            accepted_claim_target=3,
            contradiction_target=1,
            primary_source_target=0,
            viewpoint_source_target=2,
            viewpoint_card_target=2,
            recent_non_social_target=0,
            supportive_view_target=1,
            critical_view_target=1,
            agreement_point_target=1,
            disagreement_point_target=1,
        )
    if profile == "freshness_sensitive":
        return ResearchAcceptanceThresholds(
            profile=profile,
            accepted_source_target=10,
            source_family_target=max(4, settings.research_target_source_families),
            domain_target=max(4, settings.research_target_domains - 2),
            recent_target=2,
            tier_ab_target=3,
            claim_target=max(8, settings.research_target_claim_cards - 2),
            accepted_claim_target=4,
            contradiction_target=max(2, settings.research_target_contradictions),
            primary_source_target=1,
            viewpoint_source_target=2,
            viewpoint_card_target=4,
            recent_non_social_target=1,
            supportive_view_target=1,
            critical_view_target=1,
            agreement_point_target=1,
            disagreement_point_target=1,
        )
    return ResearchAcceptanceThresholds(
        profile=profile,
        accepted_source_target=8,
        source_family_target=max(4, settings.research_target_source_families),
        domain_target=max(4, settings.research_target_domains - 2),
        recent_target=0,
        tier_ab_target=2,
        claim_target=max(8, settings.research_target_claim_cards - 2),
        accepted_claim_target=4,
        contradiction_target=max(2, settings.research_target_contradictions),
        primary_source_target=0,
        viewpoint_source_target=2,
        viewpoint_card_target=3,
        recent_non_social_target=0,
        supportive_view_target=1,
        critical_view_target=1,
        agreement_point_target=1,
        disagreement_point_target=1,
    )


def summarize_source_coverage(
    sources: list[SourceDocument],
    *,
    recent_window_days: int,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    recent_cutoff = now - timedelta(days=recent_window_days)
    source_family_counts = Counter(source.source_family for source in sources)
    reliability_tier_counts = Counter(source.reliability_tier for source in sources)
    domains = {source.domain for source in sources if source.domain}
    recent_count = 0
    for source in sources:
        published = source.published_at or source.last_updated_at
        if source.freshness_score >= 0.7 or (published and published >= recent_cutoff):
            recent_count += 1
    return {
        "accepted_source_count": len(sources),
        "source_family_counts": dict(source_family_counts),
        "reliability_tier_counts": dict(reliability_tier_counts),
        "domain_diversity": len(domains),
        "recent_source_count": recent_count,
        "primary_source_count": sum(1 for source in sources if source.is_primary),
        "social_source_count": sum(1 for source in sources if source.is_social),
        "non_social_tier_ab_count": sum(
            1
            for source in sources
            if not source.is_social and source.reliability_tier in {"A", "B"}
        ),
    }


def identify_source_shortfalls(
    summary: dict[str, Any],
    thresholds: ResearchAcceptanceThresholds,
    *,
    coherence_report: ResearchCoherenceReport | None = None,
) -> list[str]:
    shortfalls: list[str] = []
    if int(summary["accepted_source_count"]) < thresholds.accepted_source_target:
        shortfalls.append("accepted_sources")
    if len(dict(summary["source_family_counts"])) < thresholds.source_family_target:
        shortfalls.append("source_families")
    if int(summary["domain_diversity"]) < thresholds.domain_target:
        shortfalls.append("domains")
    if int(summary["non_social_tier_ab_count"]) < thresholds.tier_ab_target:
        shortfalls.append("tier_ab_non_social")
    if thresholds.recent_target and int(summary["recent_source_count"]) < thresholds.recent_target:
        shortfalls.append("recent_sources")
    if (
        thresholds.primary_source_target
        and int(summary["primary_source_count"]) < thresholds.primary_source_target
    ):
        shortfalls.append("primary_sources")
    if coherence_report is not None:
        if coherence_report.failure_category == "classification_frame_invalid":
            shortfalls.append("classification_frame_invalid")
        if (
            coherence_report.topic_kind == "comparison"
            and coherence_report.comparison_balance_applied
            and not coherence_report.comparison_balance_ok
        ):
            shortfalls.append("comparison_balance")
        if coherence_report.failure_category == "named_side_coverage_missing":
            shortfalls.append("named_side_coverage_missing")
        elif (
            coherence_report.topic_kind != "comparison"
            and not coherence_report.topic_safety_coherent
        ):
            shortfalls.append("off_topic_corpus")
    return shortfalls


def evaluate_coverage_contract(
    *,
    sources: list[SourceDocument],
    summary: dict[str, Any],
    thresholds: ResearchAcceptanceThresholds,
    fact_claim_cards: list[FactClaimCard],
    contradictions: list[ContradictionNote],
    viewpoint_cards: list[ViewpointCard],
    agreement_point_count: int,
    coherence_report: ResearchCoherenceReport | None = None,
) -> tuple[list[str], list[str], dict[str, int | bool]]:
    blocking: list[str] = []
    advisory: list[str] = []
    accepted_claim_count = int(summary.get("accepted_claim_count", 0))
    social_only_supported = any(
        card.social_only and card.support_level in {"strong", "moderate"}
        for card in fact_claim_cards
    )
    recent_non_social_source_count = sum(
        1
        for source in sources
        if not source.is_social
        and source.source_family in {"news", "official", "reference"}
        and source.freshness_score >= 0.7
    )
    supportive_view_count = sum(1 for card in viewpoint_cards if _is_supportive_view(card))
    critical_view_count = sum(1 for card in viewpoint_cards if _is_critical_view(card))
    disagreement_point_count = len(contradictions)

    if int(summary["accepted_source_count"]) < thresholds.accepted_source_target:
        blocking.append("accepted_sources")
    if int(summary["non_social_tier_ab_count"]) < thresholds.tier_ab_target:
        blocking.append("tier_ab_non_social")
    if thresholds.recent_target and int(summary["recent_source_count"]) < thresholds.recent_target:
        blocking.append("recent_sources")
    if accepted_claim_count < thresholds.accepted_claim_target:
        blocking.append("accepted_claims")
    if social_only_supported:
        blocking.append("social_only_supported_claims")
    if (
        thresholds.recent_non_social_target
        and recent_non_social_source_count < thresholds.recent_non_social_target
    ):
        blocking.append("recent_non_social_sources")
    if coherence_report is not None:
        if coherence_report.failure_category == "classification_frame_invalid":
            blocking.append("classification_frame_invalid")
        if (
            coherence_report.topic_kind == "comparison"
            and coherence_report.comparison_balance_applied
            and not coherence_report.comparison_balance_ok
        ):
            blocking.append("comparison_balance")
        if coherence_report.failure_category == "named_side_coverage_missing":
            blocking.append("named_side_coverage_missing")
        elif (
            coherence_report.topic_kind != "comparison"
            and not coherence_report.topic_safety_coherent
        ):
            blocking.append("off_topic_corpus")
    if thresholds.profile != "comparison" and critical_view_count < thresholds.critical_view_target:
        advisory.append("critical_viewpoints")
    if agreement_point_count < thresholds.agreement_point_target:
        advisory.append("agreement_points")
    if disagreement_point_count < thresholds.disagreement_point_target:
        advisory.append("disagreement_points")

    if len(dict(summary["source_family_counts"])) < thresholds.source_family_target:
        advisory.append("source_families")
    if int(summary["domain_diversity"]) < thresholds.domain_target:
        advisory.append("domains")
    if (
        thresholds.primary_source_target
        and int(summary["primary_source_count"]) < thresholds.primary_source_target
    ):
        advisory.append("primary_sources")
    if int(summary["claim_card_count"]) < thresholds.claim_target:
        advisory.append("claim_cards")
    if int(summary["contradiction_count"]) < thresholds.contradiction_target:
        advisory.append("contradictions")
    if supportive_view_count < thresholds.supportive_view_target:
        advisory.append("supportive_viewpoints")
    return (
        list(dict.fromkeys(blocking)),
        list(dict.fromkeys(advisory)),
        {
            "supportive_view_count": supportive_view_count,
            "critical_view_count": critical_view_count,
            "agreement_point_count": agreement_point_count,
            "disagreement_point_count": disagreement_point_count,
            "recent_non_social_source_count": recent_non_social_source_count,
            "debate_balance_passed": not any(
                code
                in {
                    "critical_viewpoints",
                    "agreement_points",
                    "disagreement_points",
                    "comparison_balance",
                }
                for code in blocking + advisory
            ),
        },
    )


def describe_shortfalls(
    shortfalls: list[str],
    summary: dict[str, Any],
    thresholds: ResearchAcceptanceThresholds,
    *,
    coherence_report: ResearchCoherenceReport | None = None,
) -> list[str]:
    messages: list[str] = []
    for code in shortfalls:
        if code == "accepted_sources":
            messages.append(
                "Accepted source coverage is below target "
                f"({summary['accepted_source_count']}/{thresholds.accepted_source_target})."
            )
        elif code == "source_families":
            messages.append(
                "Source-family diversity is below target "
                f"({len(dict(summary['source_family_counts']))}/{thresholds.source_family_target})."
            )
        elif code == "domains":
            messages.append(
                "Independent domain diversity is below target "
                f"({summary['domain_diversity']}/{thresholds.domain_target})."
            )
        elif code == "tier_ab_non_social":
            messages.append(
                "High-reliability non-social coverage is below target "
                f"({summary['non_social_tier_ab_count']}/{thresholds.tier_ab_target})."
            )
        elif code == "recent_sources":
            messages.append(
                "Recent-source coverage is below target "
                f"({summary['recent_source_count']}/{thresholds.recent_target})."
            )
        elif code == "primary_sources":
            messages.append(
                "Primary-source coverage is below target "
                f"({summary['primary_source_count']}/{thresholds.primary_source_target})."
            )
        elif code == "claim_cards":
            messages.append(
                "Claim-card coverage is below target "
                f"({summary['claim_card_count']}/{thresholds.claim_target})."
            )
        elif code == "accepted_claims":
            messages.append(
                "Accepted evidence-grade claims are below target "
                f"({summary['accepted_claim_count']}/{thresholds.accepted_claim_target})."
            )
        elif code == "contradictions":
            messages.append(
                "Contradiction and tension coverage is below target "
                f"({summary['contradiction_count']}/{thresholds.contradiction_target})."
            )
        elif code == "social_only_supported_claims":
            messages.append("Social-only evidence cannot satisfy supported factual claims.")
        elif code == "recent_non_social_sources":
            messages.append(
                "Fresh reporting is still too thin: recent non-social reporting or official "
                "coverage "
                "did not meet the blocking floor."
            )
        elif code == "named_side_coverage_missing":
            messages.append(
                "The named sides of the topic never received enough direct accepted evidence."
            )
        elif code == "classification_frame_invalid":
            messages.append(
                "The topic framing was parsed incorrectly before retrieval, "
                "so the plan could not be trusted."
            )
        elif code == "critical_viewpoints":
            messages.append(
                "Counter-position material is thin, so the outline will need to compose "
                "challenge from tradeoffs and unresolved disagreements."
            )
        elif code == "supportive_viewpoints":
            messages.append("Supportive or case-for material is below the ideal richness target.")
        elif code == "agreement_points":
            messages.append(
                "Agreement or consensus material is thin, so the outline will rely more on "
                "safe baseline facts."
            )
        elif code == "disagreement_points":
            messages.append(
                "Explicit disagreement material is thin, so the outline will compose tension "
                "from contradictions and tradeoffs."
            )
        elif code == "comparison_balance":
            detail = (
                coherence_report.imbalance_warnings[0]
                if coherence_report is not None and coherence_report.imbalance_warnings
                else "Comparison coverage is unbalanced across the named entities."
            )
            messages.append(detail)
        elif code == "off_topic_corpus":
            detail = (
                coherence_report.insufficiency_reason
                if coherence_report is not None and coherence_report.insufficiency_reason
                else "The accepted source set stayed too generic or off-topic to narrate safely."
            )
            messages.append(detail)
    return messages


def describe_viewpoint_shortfalls(
    shortfalls: list[str],
    summary: ResearchTrackCoverageSummary,
    thresholds: ResearchAcceptanceThresholds,
) -> list[str]:
    messages: list[str] = []
    for code in shortfalls:
        if code == "viewpoint_sources":
            messages.append(
                "Relevant viewpoint-source coverage is below target "
                f"({summary.source_count}/{thresholds.viewpoint_source_target})."
            )
        elif code == "viewpoint_cards":
            messages.append(
                "Attributed viewpoint coverage is below target "
                f"({summary.card_count}/{thresholds.viewpoint_card_target})."
            )
        elif code == "viewpoint_attribution":
            messages.append("Opinion material is missing explicit speaker attribution.")
    return messages


def build_coverage_report(
    sources: list[SourceDocument],
    fact_claim_cards: list[FactClaimCard],
    contradictions: list[ContradictionNote],
    *,
    viewpoint_cards: list[ViewpointCard] | None = None,
    agreement_point_count: int = 0,
    recent_window_days: int,
    thresholds: ResearchAcceptanceThresholds,
    coherence_report: ResearchCoherenceReport | None = None,
    accepted_claim_count: int = 0,
    source_retrieval_elapsed_seconds: float | None = None,
    coverage_evaluation_elapsed_seconds: float | None = None,
    web_fetch_count: int = 0,
    web_fallback_count: int = 0,
    youtube_transcript_attempt_count: int = 0,
    youtube_metadata_only_count: int = 0,
) -> ResearchCoverageReport:
    viewpoint_cards = viewpoint_cards or []
    fact_sources = _fact_sources(sources)
    viewpoint_sources = _viewpoint_sources(sources)
    summary = summarize_source_coverage(sources, recent_window_days=recent_window_days)
    fact_summary = summarize_source_coverage(
        fact_sources,
        recent_window_days=recent_window_days,
    )
    claim_card_count = len(fact_claim_cards)
    contradiction_count = len(contradictions)
    supported_claim_count = sum(1 for card in fact_claim_cards if card.support_level != "weak")
    del accepted_claim_count
    accepted_claim_count_effective = sum(
        1
        for card in fact_claim_cards
        if card.support_level in {"strong", "moderate"} and not card.social_only
    )
    social_only_claim_count = sum(1 for card in fact_claim_cards if card.social_only)
    social_corroborated_claim_count = sum(
        1 for card in fact_claim_cards if card.supporting_source_ids and not card.social_only
    )
    summary.update(
        {
            "claim_card_count": claim_card_count,
            "contradiction_count": contradiction_count,
            "supported_claim_count": supported_claim_count,
            "accepted_claim_count": accepted_claim_count_effective,
            "social_only_claim_count": social_only_claim_count,
            "social_corroborated_claim_count": social_corroborated_claim_count,
        }
    )
    fact_summary.update(
        {
            "claim_card_count": claim_card_count,
            "contradiction_count": contradiction_count,
            "supported_claim_count": supported_claim_count,
            "accepted_claim_count": accepted_claim_count_effective,
            "social_only_claim_count": social_only_claim_count,
            "social_corroborated_claim_count": social_corroborated_claim_count,
        }
    )
    blocking_shortfalls, advisory_shortfalls, contract_metrics = evaluate_coverage_contract(
        sources=fact_sources,
        summary=fact_summary,
        thresholds=thresholds,
        fact_claim_cards=fact_claim_cards,
        contradictions=contradictions,
        viewpoint_cards=viewpoint_cards,
        agreement_point_count=agreement_point_count,
        coherence_report=coherence_report,
    )
    shortfalls = blocking_shortfalls + advisory_shortfalls
    fact_coverage = _build_fact_coverage_summary(
        summary=fact_summary,
        claim_card_count=claim_card_count,
        contradiction_count=contradiction_count,
        accepted_claim_count=accepted_claim_count_effective,
        thresholds=thresholds,
        shortfalls=blocking_shortfalls,
    )
    viewpoint_coverage = _build_viewpoint_coverage_summary(
        sources=viewpoint_sources,
        viewpoint_cards=viewpoint_cards,
        thresholds=thresholds,
        recent_window_days=recent_window_days,
    )
    blocking_messages = describe_shortfalls(
        blocking_shortfalls,
        fact_summary,
        thresholds,
        coherence_report=coherence_report,
    )
    advisory_messages = describe_shortfalls(
        advisory_shortfalls,
        fact_summary,
        thresholds,
        coherence_report=coherence_report,
    )
    failure_category = _resolve_failure_category(
        blocking_shortfalls,
        coherence_report=coherence_report,
    )
    insufficiency_reason = None
    if blocking_messages:
        insufficiency_reason = _build_insufficiency_reason(
            failure_category,
            blocking_messages,
        )
    advisory_summary = None
    if advisory_messages:
        advisory_summary = (
            "Proceeding with warnings: "
            + " ".join(advisory_messages)
            + " The outline will compose tension from the strongest available tradeoffs, "
            "counterviews, and unresolved disagreements."
        )
    return ResearchCoverageReport(
        contract_version=CURRENT_RESEARCH_CONTRACT_VERSION,
        accepted_source_count=int(summary["accepted_source_count"]),
        source_family_counts=dict(summary["source_family_counts"]),
        reliability_tier_counts=dict(summary["reliability_tier_counts"]),
        domain_diversity=int(summary["domain_diversity"]),
        recent_source_count=int(summary["recent_source_count"]),
        primary_source_count=int(summary["primary_source_count"]),
        social_source_count=int(summary["social_source_count"]),
        non_social_tier_ab_count=int(summary["non_social_tier_ab_count"]),
        named_subject_source_count=(
            coherence_report.named_subject_source_count if coherence_report is not None else 0
        ),
        comparison_target_source_count=(
            coherence_report.comparison_target_source_count if coherence_report is not None else 0
        ),
        named_side_source_count_a=(
            coherence_report.named_side_source_count_a if coherence_report is not None else 0
        ),
        named_side_source_count_b=(
            coherence_report.named_side_source_count_b if coherence_report is not None else 0
        ),
        generic_context_source_count=(
            coherence_report.generic_context_source_count if coherence_report is not None else 0
        ),
        background_exception_source_count=(
            coherence_report.background_exception_source_count
            if coherence_report is not None
            else 0
        ),
        contradiction_count=contradiction_count,
        claim_card_count=claim_card_count,
        supported_claim_count=supported_claim_count,
        accepted_claim_count=accepted_claim_count_effective,
        social_only_claim_count=social_only_claim_count,
        social_corroborated_claim_count=social_corroborated_claim_count,
        thresholds=thresholds,
        fact_coverage=fact_coverage,
        viewpoint_coverage=viewpoint_coverage,
        shortfalls=shortfalls,
        viewpoint_shortfalls=viewpoint_coverage.shortfalls,
        blocking_shortfalls=blocking_shortfalls,
        advisory_shortfalls=advisory_shortfalls,
        coverage_passed=not blocking_shortfalls,
        proceed_with_warnings=bool(advisory_shortfalls) and not blocking_shortfalls,
        advisory_summary=advisory_summary,
        debate_balance_passed=bool(contract_metrics["debate_balance_passed"]),
        supportive_view_count=int(contract_metrics["supportive_view_count"]),
        critical_view_count=int(contract_metrics["critical_view_count"]),
        agreement_point_count=int(contract_metrics["agreement_point_count"]),
        disagreement_point_count=int(contract_metrics["disagreement_point_count"]),
        source_retrieval_elapsed_seconds=source_retrieval_elapsed_seconds,
        coverage_evaluation_elapsed_seconds=coverage_evaluation_elapsed_seconds,
        web_fetch_count=web_fetch_count,
        web_fallback_count=web_fallback_count,
        youtube_transcript_attempt_count=youtube_transcript_attempt_count,
        youtube_metadata_only_count=youtube_metadata_only_count,
        failure_category=failure_category,
        insufficiency_reason=insufficiency_reason,
    )


def _build_fact_coverage_summary(
    *,
    summary: dict[str, Any],
    claim_card_count: int,
    contradiction_count: int,
    accepted_claim_count: int,
    thresholds: ResearchAcceptanceThresholds,
    shortfalls: list[str],
) -> ResearchTrackCoverageSummary:
    return ResearchTrackCoverageSummary(
        label="facts",
        source_count=int(summary["accepted_source_count"]),
        source_family_count=len(dict(summary["source_family_counts"])),
        domain_diversity=int(summary["domain_diversity"]),
        recent_source_count=int(summary["recent_source_count"]),
        tier_ab_non_social_count=int(summary["non_social_tier_ab_count"]),
        primary_source_count=int(summary["primary_source_count"]),
        card_count=claim_card_count,
        attributed_count=0,
        shortfalls=list(shortfalls),
        coverage_passed=not shortfalls,
    )


def _build_viewpoint_coverage_summary(
    *,
    sources: list[SourceDocument],
    viewpoint_cards: list[ViewpointCard],
    thresholds: ResearchAcceptanceThresholds,
    recent_window_days: int,
) -> ResearchTrackCoverageSummary:
    summary = summarize_source_coverage(sources, recent_window_days=recent_window_days)
    attributed_count = sum(1 for card in viewpoint_cards if card.attribution_text.strip())
    shortfalls: list[str] = []
    if len(sources) < thresholds.viewpoint_source_target:
        shortfalls.append("viewpoint_sources")
    if len(viewpoint_cards) < thresholds.viewpoint_card_target:
        shortfalls.append("viewpoint_cards")
    if viewpoint_cards and attributed_count < len(viewpoint_cards):
        shortfalls.append("viewpoint_attribution")
    return ResearchTrackCoverageSummary(
        label="viewpoints",
        source_count=len(sources),
        source_family_count=len(dict(summary["source_family_counts"])),
        domain_diversity=int(summary["domain_diversity"]),
        recent_source_count=int(summary["recent_source_count"]),
        tier_ab_non_social_count=int(summary["non_social_tier_ab_count"]),
        primary_source_count=int(summary["primary_source_count"]),
        card_count=len(viewpoint_cards),
        attributed_count=attributed_count,
        shortfalls=shortfalls,
        coverage_passed=not shortfalls,
    )


def _fact_sources(sources: list[SourceDocument]) -> list[SourceDocument]:
    return list(sources)


def _viewpoint_sources(sources: list[SourceDocument]) -> list[SourceDocument]:
    return [
        source
        for source in sources
        if source.content_type in {"analysis", "opinion", "reported_opinion", "mixed"}
        or source.is_social
        or source.stance != "neutral"
    ]


def _is_supportive_view(card: ViewpointCard) -> bool:
    return card.stance in {"supportive", "positive", "official", "favorable"}


def _is_critical_view(card: ViewpointCard) -> bool:
    return card.stance in {"critical", "skeptical", "opposed", "negative"}


def _acceptance_profile(
    plan: ResearchPlan,
    coherence_report: ResearchCoherenceReport | None = None,
) -> str:
    topic_kind = coherence_report.topic_kind if coherence_report is not None else None
    if topic_kind == "comparison":
        return "comparison"
    if plan.freshness_policy == "freshness-sensitive" or topic_kind == "current_event":
        return "freshness_sensitive"
    return "generic"


def _resolve_failure_category(
    blocking_shortfalls: list[str],
    *,
    coherence_report: ResearchCoherenceReport | None,
) -> str | None:
    if coherence_report is not None and coherence_report.failure_category:
        return coherence_report.failure_category
    if "classification_frame_invalid" in blocking_shortfalls:
        return "classification_frame_invalid"
    if "named_side_coverage_missing" in blocking_shortfalls:
        return "named_side_coverage_missing"
    if "off_topic_corpus" in blocking_shortfalls:
        return "off_topic_corpus"
    if blocking_shortfalls:
        return "unsafe_factual_basis_missing"
    return None


def _build_insufficiency_reason(
    failure_category: str | None,
    messages: list[str],
) -> str:
    detail = " ".join(messages)
    if failure_category == "classification_frame_invalid":
        return "The topic framing was misread before retrieval: " + detail
    if failure_category == "named_side_coverage_missing":
        return "The named topic sides did not receive enough direct evidence: " + detail
    if failure_category == "off_topic_corpus":
        return "The accepted corpus stayed too off-topic to use safely: " + detail
    return "Research material is not yet safe enough to narrate as fact: " + detail
