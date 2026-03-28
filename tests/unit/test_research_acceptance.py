from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.core.settings import Settings
from app.schemas.research import (
    ClaimCard,
    ContradictionNote,
    QueryGroup,
    ResearchAcceptanceThresholds,
    ResearchPlan,
    ResearchSubtopic,
    SourceDocument,
    SourceTargets,
    ViewpointCard,
)
from app.schemas.research_quality import ResearchCoherenceReport
from app.services.research.acceptance import build_coverage_report, resolve_acceptance_thresholds


def test_generic_topic_thresholds_use_generic_profile() -> None:
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan("How container shipping changed global trade", freshness_policy="mixed"),
    )

    assert thresholds.profile == "generic"
    assert thresholds.accepted_source_target == 8
    assert thresholds.recent_target == 0
    assert thresholds.accepted_claim_target >= 4


def test_freshness_sensitive_thresholds_require_recent_and_primary_sources() -> None:
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan("OpenAI GPT-5.4 release in March 2026", freshness_policy="freshness-sensitive"),
    )

    assert thresholds.profile == "freshness_sensitive"
    assert thresholds.recent_target == 2
    assert thresholds.primary_source_target == 1
    assert thresholds.recent_non_social_target == 1


def test_comparison_thresholds_use_lower_balanced_profile() -> None:
    coherence = ResearchCoherenceReport(
        topic="Who is more famous, Henry Cavill or Chris Hemsworth?",
        normalized_topic="who is more famous henry cavill or chris hemsworth",
        topic_kind="comparison",
    )
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan(
            "Who is more famous, Henry Cavill or Chris Hemsworth?",
            freshness_policy="mixed",
        ),
        coherence_report=coherence,
    )

    assert thresholds.profile == "comparison"
    assert thresholds.accepted_source_target == 6
    assert thresholds.source_family_target == 2
    assert thresholds.contradiction_target == 1
    assert thresholds.critical_view_target == 1


def test_social_heavy_coverage_fails_canonical_contract(tmp_path: Path) -> None:
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan("OpenAI GPT-5.4 release in March 2026", freshness_policy="freshness-sensitive"),
    )
    sources = [
        _source(
            tmp_path,
            source_id=f"src_social_{index}",
            platform="reddit",
            source_family="social",
            reliability_tier="D",
            domain=f"reddit{index}.com",
            freshness_score=0.95,
        )
        for index in range(4)
    ]
    claim_cards = [
        ClaimCard(
            claim_id="claim_01",
            claim_text="Social chatter says the release already happened.",
            subtopic="Release status",
            support_level="moderate",
            supporting_source_ids=[source.source_id for source in sources],
            reliability_tiers=["D"],
            recent_support_count=4,
            non_social_support_count=0,
            social_only=True,
        )
    ]
    report = build_coverage_report(
        sources,
        claim_cards,
        [
            ContradictionNote(
                statement="People disagree on the timing.",
                source_ids=["src_social_0"],
            )
        ],
        agreement_point_count=1,
        recent_window_days=7,
        thresholds=thresholds,
        accepted_claim_count=1,
    )

    assert report.coverage_passed is False
    assert "tier_ab_non_social" in report.blocking_shortfalls
    assert "social_only_supported_claims" in report.blocking_shortfalls
    assert report.insufficiency_reason is not None


def test_named_side_gap_uses_truthful_failure_category(tmp_path: Path) -> None:
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan("Is BMW iX3 better than BMW petrol cars?", freshness_policy="mixed"),
        coherence_report=ResearchCoherenceReport(
            topic="Is BMW iX3 better than BMW petrol cars?",
            normalized_topic="is bmw ix3 better than bmw petrol cars",
            topic_kind="comparison",
            comparison_mode="product_vs_class",
            comparison_side_a="BMW iX3",
            comparison_side_b="BMW petrol cars",
            comparison_sides_confident=True,
            comparison_balance_applied=True,
            comparison_balance_ok=False,
            failure_category="named_side_coverage_missing",
            named_side_source_count_a=0,
            named_side_source_count_b=3,
            generic_context_source_count=4,
        ),
    )
    sources = [
        _source(
            tmp_path,
            source_id="src_01",
            platform="web",
            source_family="news",
            reliability_tier="B",
            domain="example.com",
            freshness_score=0.4,
        )
    ]
    report = build_coverage_report(
        sources,
        [
            ClaimCard(
                claim_id="claim_01",
                claim_text="BMW generally makes premium cars.",
                subtopic="Context",
                support_level="weak",
                supporting_source_ids=["src_01"],
                reliability_tiers=["B"],
                recent_support_count=0,
                non_social_support_count=1,
                social_only=False,
                safe_to_narrate_as_fact=False,
            )
        ],
        [],
        agreement_point_count=0,
        recent_window_days=7,
        thresholds=thresholds,
        coherence_report=ResearchCoherenceReport(
            topic="Is BMW iX3 better than BMW petrol cars?",
            normalized_topic="is bmw ix3 better than bmw petrol cars",
            topic_kind="comparison",
            comparison_mode="product_vs_class",
            comparison_side_a="BMW iX3",
            comparison_side_b="BMW petrol cars",
            comparison_sides_confident=True,
            comparison_balance_applied=True,
            comparison_balance_ok=False,
            failure_category="named_side_coverage_missing",
            named_side_source_count_a=0,
            named_side_source_count_b=3,
            generic_context_source_count=4,
        ),
    )

    assert report.failure_category == "named_side_coverage_missing"
    assert report.accepted_claim_count == 0
    assert "named sides" in (report.insufficiency_reason or "").lower()


def test_viewpoint_shortfalls_and_diversity_misses_do_not_block_safe_fact_pass(
    tmp_path: Path,
) -> None:
    thresholds = ResearchAcceptanceThresholds(
        profile="generic",
        accepted_source_target=2,
        source_family_target=3,
        domain_target=3,
        recent_target=0,
        tier_ab_target=1,
        claim_target=1,
        accepted_claim_target=1,
        contradiction_target=1,
        primary_source_target=0,
        viewpoint_source_target=3,
        viewpoint_card_target=3,
        critical_view_target=1,
        agreement_point_target=1,
        disagreement_point_target=1,
    )
    sources = [
        _source(
            tmp_path,
            source_id="src_01",
            platform="wikipedia",
            source_family="reference",
            reliability_tier="A",
            domain="wikipedia.org",
            freshness_score=0.1,
        ),
        _source(
            tmp_path,
            source_id="src_02",
            platform="web",
            source_family="analysis",
            reliability_tier="B",
            domain="example.com",
            freshness_score=0.2,
        ),
    ]
    report = build_coverage_report(
        sources,
        [
            ClaimCard(
                claim_id="claim_01",
                claim_text="The box changed coordination costs.",
                subtopic="Mechanism",
                support_level="strong",
                supporting_source_ids=["src_01", "src_02"],
                reliability_tiers=["A", "B"],
                recent_support_count=0,
                non_social_support_count=2,
                social_only=False,
            )
        ],
        [
            ContradictionNote(
                statement="Some accounts emphasize logistics more than trade.",
                source_ids=["src_01", "src_02"],
            )
        ],
        viewpoint_cards=[
            ViewpointCard(
                viewpoint_id="view_01",
                viewpoint_text=(
                    "A shipping critic argues that the same system created hidden bottlenecks."
                ),
                subtopic="Mechanism",
                signal_strength="moderate",
                source_ids=["src_02"],
                source_family="analysis",
                source_platforms=["web"],
                speaker_name="Shipping critic",
                attribution_text="A shipping critic argues",
                stance="critical",
                opinion_confidence=0.72,
            )
        ],
        agreement_point_count=1,
        recent_window_days=7,
        thresholds=thresholds,
        accepted_claim_count=1,
    )

    assert report.coverage_passed is True
    assert report.proceed_with_warnings is True
    assert report.viewpoint_coverage.coverage_passed is False
    assert "source_families" in report.advisory_shortfalls
    assert "domains" in report.advisory_shortfalls
    assert "viewpoint_cards" in report.viewpoint_shortfalls


def test_missing_counter_position_and_fault_lines_are_advisory_only(
    tmp_path: Path,
) -> None:
    thresholds = ResearchAcceptanceThresholds(
        profile="generic",
        accepted_source_target=2,
        source_family_target=2,
        domain_target=2,
        recent_target=0,
        tier_ab_target=1,
        claim_target=1,
        accepted_claim_target=1,
        contradiction_target=1,
        primary_source_target=0,
        viewpoint_source_target=1,
        viewpoint_card_target=1,
        critical_view_target=1,
        agreement_point_target=1,
        disagreement_point_target=1,
    )
    sources = [
        _source(
            tmp_path,
            source_id="src_01",
            platform="wikipedia",
            source_family="reference",
            reliability_tier="A",
            domain="wikipedia.org",
            freshness_score=0.1,
        ),
        _source(
            tmp_path,
            source_id="src_02",
            platform="web",
            source_family="analysis",
            reliability_tier="B",
            domain="example.com",
            freshness_score=0.2,
        ),
    ]
    report = build_coverage_report(
        sources,
        [
            ClaimCard(
                claim_id="claim_01",
                claim_text="The box changed coordination costs.",
                subtopic="Mechanism",
                support_level="strong",
                supporting_source_ids=["src_01", "src_02"],
                reliability_tiers=["A", "B"],
                recent_support_count=0,
                non_social_support_count=2,
                social_only=False,
            )
        ],
        [],
        viewpoint_cards=[],
        agreement_point_count=0,
        recent_window_days=7,
        thresholds=thresholds,
        accepted_claim_count=1,
    )

    assert report.coverage_passed is True
    assert report.proceed_with_warnings is True
    assert "critical_viewpoints" in report.advisory_shortfalls
    assert "agreement_points" in report.advisory_shortfalls
    assert "disagreement_points" in report.advisory_shortfalls
    assert report.insufficiency_reason is None


def test_narrow_but_relevant_single_family_corpus_only_warns(tmp_path: Path) -> None:
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan(
            "Is BMW's EV iX3 better than BMW petrol cars?",
            freshness_policy="freshness-sensitive",
        ),
    )
    sources = [
        _source(
            tmp_path,
            source_id=f"src_{index:02d}",
            platform="web",
            source_family="news",
            reliability_tier="B",
            domain=f"bmw-news-{index}.example.com",
            freshness_score=0.85,
        )
        for index in range(10)
    ]
    report = build_coverage_report(
        sources,
        [
            ClaimCard(
                claim_id=f"claim_{index:02d}",
                claim_text=f"The BMW iX3 evidence point {index} is supported by reporting.",
                subtopic="BMW iX3",
                support_level="strong",
                supporting_source_ids=[source.source_id for source in sources[:3]],
                reliability_tiers=["B"],
                recent_support_count=3,
                non_social_support_count=3,
                social_only=False,
            )
            for index in range(1, 5)
        ],
        [
            ContradictionNote(
                statement=(
                    "Reviewers disagree about whether the iX3 is more BMW-like than petrol models."
                ),
                source_ids=[source.source_id for source in sources[:2]],
            )
        ],
        viewpoint_cards=[
            ViewpointCard(
                viewpoint_id="view_01",
                viewpoint_text="One reviewer argues the iX3 feels more sophisticated in daily use.",
                subtopic="BMW iX3",
                signal_strength="moderate",
                source_ids=[sources[0].source_id],
                source_family="news",
                source_platforms=["web"],
                speaker_name="Auto reviewer",
                attribution_text="One reviewer argues",
                stance="supportive",
                opinion_confidence=0.8,
            ),
            ViewpointCard(
                viewpoint_id="view_02",
                viewpoint_text=(
                    "Another reviewer says petrol BMWs still deliver the purer BMW experience."
                ),
                subtopic="BMW iX3",
                signal_strength="moderate",
                source_ids=[sources[1].source_id],
                source_family="news",
                source_platforms=["web"],
                speaker_name="BMW enthusiast",
                attribution_text="Another reviewer says",
                stance="critical",
                opinion_confidence=0.78,
            ),
        ],
        agreement_point_count=1,
        recent_window_days=7,
        thresholds=thresholds,
        coherence_report=ResearchCoherenceReport(
            topic="Is BMW's EV iX3 better than BMW petrol cars?",
            normalized_topic="is bmw's ev ix3 better than bmw petrol cars",
            topic_kind="brand",
            topic_safety_coherent=True,
            source_family_coherent=False,
        ),
        accepted_claim_count=4,
    )

    assert report.coverage_passed is True
    assert report.proceed_with_warnings is True
    assert "source_families" in report.advisory_shortfalls
    assert "off_topic_corpus" not in report.blocking_shortfalls
    assert report.insufficiency_reason is None


def test_off_topic_corpus_blocks_even_when_counts_exist(tmp_path: Path) -> None:
    thresholds = resolve_acceptance_thresholds(
        Settings(),
        plan=_plan(
            "Why did Audi lose its sheen in the luxury car market?",
            freshness_policy="mixed",
        ),
    )
    sources = [
        _source(
            tmp_path,
            source_id=f"src_{index:02d}",
            platform="web",
            source_family="news",
            reliability_tier="B",
            domain=f"mixed-{index}.example.com",
            freshness_score=0.3,
        )
        for index in range(8)
    ]
    report = build_coverage_report(
        sources,
        [
            ClaimCard(
                claim_id=f"claim_{index:02d}",
                claim_text=f"Audi brand claim {index}",
                subtopic="Audi",
                support_level="strong",
                supporting_source_ids=[source.source_id for source in sources[:2]],
                reliability_tiers=["B"],
                recent_support_count=0,
                non_social_support_count=2,
                social_only=False,
            )
            for index in range(1, 5)
        ],
        [],
        viewpoint_cards=[],
        agreement_point_count=1,
        recent_window_days=7,
        thresholds=thresholds,
        coherence_report=ResearchCoherenceReport(
            topic="Why did Audi lose its sheen in the luxury car market?",
            normalized_topic="why did audi lose its sheen in the luxury car market",
            topic_kind="brand",
            topic_safety_coherent=False,
            source_family_coherent=False,
            insufficiency_reason=(
                "The accepted sources stayed too generic, too scattered, or too off-topic "
                "to narrate safely."
            ),
        ),
        accepted_claim_count=4,
    )

    assert report.coverage_passed is False
    assert "off_topic_corpus" in report.blocking_shortfalls
    assert report.insufficiency_reason is not None


def _plan(topic: str, *, freshness_policy: str) -> ResearchPlan:
    return ResearchPlan(
        topic_normalized=topic,
        subtopics=[
            ResearchSubtopic(
                name="Core question",
                core_questions=["What happened?"],
                source_targets=SourceTargets(wikipedia_anchors=[topic], youtube_evidence_targets=3),
            )
        ],
        core_questions=["What happened?"],
        query_sets=[
            QueryGroup(
                intent="background",
                queries=[topic],
                source_families=["reference"],
            )
        ],
        freshness_policy=freshness_policy,  # type: ignore[arg-type]
        source_targets={"accepted_sources": 14, "tier_ab_sources": 4, "recent_sources": 4},
        source_family_targets={"reference": 1},
        episode_arc=["Hook", "Mechanism", "Stakes"],
        topic_feasibility="medium",
        novelty_hook="The mechanism is where the tension lives.",
        supportive_case="Build the strongest case in favor.",
        critical_case="Build the strongest case against.",
        agreement_points=["What serious sources agree on."],
        disagreement_points=["Where the live fault lines are."],
    )


def _source(
    tmp_path: Path,
    *,
    source_id: str,
    platform: str,
    source_family: str,
    reliability_tier: str,
    domain: str,
    freshness_score: float,
) -> SourceDocument:
    text_path = tmp_path / f"{source_id}.txt"
    text_path.write_text("Evidence text for the research source.", encoding="utf-8")
    return SourceDocument(
        source_id=source_id,
        platform=platform,  # type: ignore[arg-type]
        url=f"https://{domain}/{source_id}",
        canonical_url=f"https://{domain}/{source_id}",
        title=source_id,
        source_kind="article",
        content_hash=source_id,
        text_path=str(text_path),
        summary="Evidence summary.",
        quality_score=0.8,
        cleaned_text="Evidence text for the research source.",
        source_family=source_family,  # type: ignore[arg-type]
        reliability_tier=reliability_tier,  # type: ignore[arg-type]
        domain=domain,
        freshness_score=freshness_score,
        published_at=datetime.now(UTC),
    )
