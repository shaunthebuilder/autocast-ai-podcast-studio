from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.schemas.research import (
    QueryGroup,
    ResearchPlan,
    ResearchSubtopic,
    SourceDocument,
    SourceTargets,
)
from app.services.research.coherence import TopicCoherenceAnalyzer
from app.services.research.planner import ResearchPlanner
from app.services.research.retrieval import rank_youtube_candidates
from app.services.research.summarizer import ResearchSummarizer
from app.services.research.topic_analysis import build_topic_profile
from app.services.research.verifier import EvidenceVerifier


def test_brand_topics_get_non_generic_subtopics() -> None:
    planner = ResearchPlanner(
        text_provider=None,
        fixture_mode=False,
        enable_model_generation=False,
    )
    request_topic = "Why did Audi lose its sheen in the luxury car market?"

    plan, _ = planner.plan_with_diagnostic(
        SimpleNamespace(
            topic=request_topic,
            audience=None,
            angle=None,
            target_length_min=8,
            mode="quality",
        )
    )

    assert "Definitions and framing" not in {subtopic.name for subtopic in plan.subtopics}
    assert any(
        "brand" in subtopic.name.lower() or "market" in subtopic.name.lower()
        for subtopic in plan.subtopics
    )
    assert (
        "limits" in plan.critical_case.lower()
        or "strongest critical case" in plan.critical_case.lower()
    )
    assert plan.agreement_points
    assert plan.disagreement_points


def test_topic_coherence_rejects_off_topic_wikipedia_source(tmp_path: Path) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id="src_wiki_01",
            platform="wikipedia",
            title="Audi",
            summary=(
                "Audi is a German luxury automotive brand known for design, "
                "interiors, and engineering positioning."
            ),
            cleaned_text=(
                "Audi is a German luxury automotive brand known for design, "
                "interiors, engineering, and premium positioning."
            ),
            text_path=tmp_path / "audi.txt",
        ),
        _source(
            source_id="src_wiki_02",
            platform="wikipedia",
            title="Amadeus (film)",
            summary=(
                "The movie Amadeus is framed as a story that an old Antonio Salieri "
                "tells to a young priest."
            ),
            cleaned_text=(
                "The movie Amadeus is framed as a story that an old Antonio Salieri "
                "tells to a young priest."
            ),
            text_path=tmp_path / "amadeus.txt",
        ),
    ]

    accepted, report = analyzer.analyze(
        "Why did Audi lose its sheen in the luxury car market?",
        sources,
    )

    assert [source.source_id for source in accepted] == ["src_wiki_01"]
    rejected = {item.source_id: item for item in report.source_assessments}
    assert rejected["src_wiki_02"].accepted is False


def test_topic_coherence_allows_single_family_but_relevant_brand_corpus(tmp_path: Path) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id=f"src_web_{index:02d}",
            platform="web",
            title=f"Audi luxury market analysis {index}",
            summary=(
                "Audi reporting explains why the luxury market stopped rewarding the brand's "
                "older strengths, from design leadership to pricing power."
            ),
            cleaned_text=(
                "Audi reporting explains why the luxury market stopped rewarding the brand's "
                "older strengths, from design leadership to pricing power."
            ),
            text_path=tmp_path / f"audi_{index}.txt",
        )
        for index in range(8)
    ]

    accepted, report = analyzer.analyze(
        "Why did Audi lose its sheen in the luxury car market?",
        sources,
    )

    assert len(accepted) == 8
    assert report.topic_safety_coherent is True
    assert report.source_family_coherent is False
    assert report.insufficiency_reason is None


def test_rank_youtube_candidates_demotes_metadata_only_for_tricky_topics() -> None:
    profile = build_topic_profile("Is it fair that Iran got pulled into a war in 2026?")
    ranked = rank_youtube_candidates(
        [
            {
                "video_id": "meta_01",
                "title": "What happened in the Iran war explained",
                "description": "A broad metadata description without transcript support.",
                "chapters": [],
                "duration_seconds": 840,
                "transcript_quality": "metadata_only",
                "channel_id": "channel_1",
            },
            {
                "video_id": "tx_01",
                "title": "Iran conflict analysis and timeline",
                "description": "Explainer with transcripts.",
                "chapters": ["timeline"],
                "duration_seconds": 840,
                "transcript_quality": "manual_en",
                "channel_id": "channel_2",
            },
        ],
        freshness_sensitive=True,
        topic_profile=profile,
    )

    assert ranked[0]["video_id"] == "tx_01"


def test_summarizer_prefers_entity_aligned_mechanism_snippet(tmp_path: Path) -> None:
    summarizer = ResearchSummarizer()
    plan = _plan(
        "Why did Audi lose its sheen in the luxury car market?",
        "Why the market stopped rewarding the old strengths",
    )
    sources = [
        _source(
            source_id="src_yt_01",
            platform="youtube",
            title="Why Audi lost its premium edge",
            summary=(
                "Audi lost pricing power because rivals improved EV software, "
                "cabin design, and perceived value faster."
            ),
            cleaned_text=(
                "Audi lost pricing power because rivals improved EV software, "
                "cabin design, and perceived value faster."
            ),
            text_path=tmp_path / "yt1.txt",
            transcript_segments=[
                "Audi lost pricing power because rivals improved EV software, "
                "cabin design, and perceived value faster."
            ],
        ),
        _source(
            source_id="src_wiki_01",
            platform="wikipedia",
            title="Luxury car",
            summary="Luxury cars are a marketing category associated with comfort and status.",
            cleaned_text="Luxury cars are a marketing category associated with comfort and status.",
            text_path=tmp_path / "wiki1.txt",
        ),
    ]

    syntheses, _ = summarizer.build_subtopic_syntheses(plan, sources, topic=plan.topic_normalized)

    assert "Audi" in syntheses["Why the market stopped rewarding the old strengths"]
    assert "because" in syntheses["Why the market stopped rewarding the old strengths"].lower()


def test_verifier_rejects_weak_generic_claims(tmp_path: Path) -> None:
    verifier = EvidenceVerifier(
        text_provider=None,
        fixture_mode=False,
        enable_model_generation=False,
    )
    plan = _plan(
        "Why did Audi lose its sheen in the luxury car market?",
        "What the brand used to signal",
    )
    sources = [
        _source(
            source_id="src_yt_01",
            platform="youtube",
            title="Audi brand discussion",
            summary="People talk about how premium brands change over time.",
            cleaned_text="People talk about how premium brands change over time.",
            text_path=tmp_path / "yt1.txt",
            transcript_segments=["People talk about how premium brands change over time."],
        )
    ]
    accepted, report = TopicCoherenceAnalyzer().analyze(plan.topic_normalized, sources)

    verified, _, assessments = verifier.verify_with_diagnostic(
        plan.topic_normalized,
        plan,
        accepted,
        mode="quality",
        coherence_report=report,
    )

    assert assessments[0].accepted is False
    assert verified.claims[0].status in {"weak", "unsupported"}
    assert verified.insufficiency_reason is not None


def test_comparison_topics_get_comparison_profile_and_subtopics() -> None:
    profile = build_topic_profile(
        "Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?"
    )
    assert profile.topic_kind == "comparison"
    assert profile.primary_entities[:2] == ("Henry Cavill", "Chris Hemsworth")
    assert any(axis in profile.comparison_axis for axis in ("more famous", "bigger star"))

    planner = ResearchPlanner(
        text_provider=None,
        fixture_mode=False,
        enable_model_generation=False,
    )
    plan, _ = planner.plan_with_diagnostic(
        SimpleNamespace(
            topic="Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?",
            audience=None,
            angle=None,
            target_length_min=8,
            mode="quality",
        )
    )

    subtopic_names = {subtopic.name for subtopic in plan.subtopics}
    assert "Career breakout and franchise leverage" in subtopic_names
    assert "Commercial visibility and mainstream reach" in subtopic_names
    assert "What the brand used to signal" not in subtopic_names
    intents = {group.intent for group in plan.query_sets}
    assert {"supportive_case", "agreement_consensus", "disagreement_faultlines"} <= intents


def test_product_debate_topics_with_better_than_markers_classify_as_comparison() -> None:
    profile = build_topic_profile(
        "Is BMW's EV iX3 the most sophisticated BMW ever made and is it better than "
        "BMW petrol cars?"
    )

    assert profile.topic_kind == "comparison"
    assert profile.topic_domain == "automotive"
    assert profile.comparison_subtype == "comparison_product"
    assert profile.comparison_mode == "product_vs_class"
    assert profile.comparison_side_a == "BMW iX3"
    assert profile.comparison_side_b == "BMW petrol cars"
    assert profile.comparison_sides_confident is True


def test_comparison_coherence_accepts_valid_wikipedia_anchors(tmp_path: Path) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id="src_wiki_01",
            platform="wikipedia",
            title="Henry Cavill",
            summary=(
                "Henry Cavill is an English actor known for Superman, The Witcher, "
                "and broader franchise visibility."
            ),
            cleaned_text=(
                "Henry Cavill is an English actor known for Superman, The Witcher, "
                "franchise work, and broad popular recognition."
            ),
            text_path=tmp_path / "henry.txt",
        ),
        _source(
            source_id="src_wiki_02",
            platform="wikipedia",
            title="Chris Hemsworth",
            summary=(
                "Chris Hemsworth is an Australian actor known for Thor, Avengers, "
                "and wide mainstream film recognition."
            ),
            cleaned_text=(
                "Chris Hemsworth is an Australian actor known for Thor, Avengers, "
                "blockbuster franchises, and mainstream recognition."
            ),
            text_path=tmp_path / "chris.txt",
        ),
    ]

    accepted, report = analyzer.analyze(
        "Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?",
        sources,
    )

    assert {source.source_id for source in accepted} == {"src_wiki_01", "src_wiki_02"}
    assert report.entity_coverage["Henry Cavill"] >= 1
    assert report.entity_coverage["Chris Hemsworth"] >= 1


def test_comparison_coherence_rejects_gossip_weighted_video(tmp_path: Path) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id="src_wiki_01",
            platform="wikipedia",
            title="Henry Cavill",
            summary="Henry Cavill is an English actor with major franchise roles.",
            cleaned_text="Henry Cavill is an English actor with major franchise roles.",
            text_path=tmp_path / "henry.txt",
        ),
        _source(
            source_id="src_wiki_02",
            platform="wikipedia",
            title="Chris Hemsworth",
            summary="Chris Hemsworth is an Australian actor with blockbuster franchise roles.",
            cleaned_text="Chris Hemsworth is an Australian actor with blockbuster franchise roles.",
            text_path=tmp_path / "chris.txt",
        ),
        _source(
            source_id="src_yt_01",
            platform="youtube",
            title="Henry Cavill Is STILL Thirsted Over By Female Celebrities (AURA!)",
            summary="A thirst compilation about celebrity reactions to Henry Cavill.",
            cleaned_text="A thirst compilation about celebrity reactions to Henry Cavill.",
            text_path=tmp_path / "gossip.txt",
            transcript_segments=["A thirst compilation about celebrity reactions to Henry Cavill."],
        ),
    ]

    _, report = analyzer.analyze(
        "Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?",
        sources,
    )

    assessment = {item.source_id: item for item in report.source_assessments}
    assert assessment["src_yt_01"].accepted is False
    assert any(
        "gossip" in reason.lower() or "thirst" in reason.lower()
        for reason in assessment["src_yt_01"].reasons
    )


def test_comparison_coherence_allows_balanced_metadata_when_wikipedia_is_strong(
    tmp_path: Path,
) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id="src_wiki_01",
            platform="wikipedia",
            title="Henry Cavill",
            summary="Henry Cavill is an English actor known for Superman and The Witcher.",
            cleaned_text="Henry Cavill is an English actor known for Superman and The Witcher.",
            text_path=tmp_path / "henry.txt",
        ),
        _source(
            source_id="src_wiki_02",
            platform="wikipedia",
            title="Chris Hemsworth",
            summary="Chris Hemsworth is an Australian actor known for Thor and the Avengers.",
            cleaned_text="Chris Hemsworth is an Australian actor known for Thor and the Avengers.",
            text_path=tmp_path / "chris.txt",
        ),
        _source(
            source_id="src_yt_01",
            platform="youtube",
            title="Henry Cavill or Chris Hemsworth? Comparing Their Stats Side-by-Side!",
            summary="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            cleaned_text="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            text_path=tmp_path / "c1.txt",
        ),
        _source(
            source_id="src_yt_02",
            platform="youtube",
            title="The Rise of Chris Hemsworth & Henry Cavill | Top 10 Career Moments",
            summary="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            cleaned_text="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            text_path=tmp_path / "c2.txt",
        ),
        _source(
            source_id="src_yt_03",
            platform="youtube",
            title="Henry Cavill vs Chris Hemsworth Transformation 2018 | From 1 to 35 Year Old",
            summary="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            cleaned_text="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            text_path=tmp_path / "c3.txt",
        ),
        _source(
            source_id="src_yt_04",
            platform="youtube",
            title="Comparison: Chris Hemsworth vs Jason Momoa vs Henry Cavill",
            summary="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            cleaned_text="Direct comparison metadata for Henry Cavill and Chris Hemsworth.",
            text_path=tmp_path / "c4.txt",
        ),
    ]

    accepted, report = analyzer.analyze(
        "Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?",
        sources,
    )

    assert len(accepted) == 6


def test_product_vs_class_comparison_does_not_require_strict_balance_when_sides_are_valid(
    tmp_path: Path,
) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id="src_wiki_01",
            platform="wikipedia",
            title="BMW iX3",
            summary=(
                "BMW iX3 is BMW's electric SUV with a distinct EV platform and ownership tradeoffs."
            ),
            cleaned_text=(
                "BMW iX3 is BMW's electric SUV with a distinct EV platform and ownership tradeoffs."
            ),
            text_path=tmp_path / "ix3.txt",
        ),
        _source(
            source_id="src_web_01",
            platform="web",
            title="BMW iX3 vs BMW petrol cars review",
            summary=(
                "A direct comparison of BMW iX3 and BMW petrol cars on refinement, "
                "charging, and driving feel."
            ),
            cleaned_text=(
                "A direct comparison of BMW iX3 and BMW petrol cars on refinement, "
                "charging, and driving feel."
            ),
            text_path=tmp_path / "review1.txt",
        ),
        _source(
            source_id="src_web_02",
            platform="web",
            title="Why some drivers still prefer BMW petrol cars",
            summary=(
                "The comparison turns on sound, long-distance convenience, and emotional feedback."
            ),
            cleaned_text=(
                "The comparison turns on sound, long-distance convenience, and emotional feedback."
            ),
            text_path=tmp_path / "review2.txt",
        ),
    ]

    accepted, report = analyzer.analyze(
        "Is BMW's EV iX3 better than BMW petrol cars?",
        sources,
    )

    assert len(accepted) >= 2
    assert report.topic_kind == "comparison"
    assert report.comparison_mode == "product_vs_class"
    assert report.comparison_balance_applied is True
    assert report.comparison_balance_ok is True
    assert not any("much more strongly" in warning for warning in report.imbalance_warnings)


def test_product_vs_class_generic_bmw_context_fails_as_named_side_gap(tmp_path: Path) -> None:
    analyzer = TopicCoherenceAnalyzer()
    sources = [
        _source(
            source_id="src_web_01",
            platform="web",
            title="2026 BMW M4 CS review",
            summary="A review of the BMW M4 CS and how it drives.",
            cleaned_text="A review of the BMW M4 CS and how it drives.",
            text_path=tmp_path / "m4.txt",
        ),
        _source(
            source_id="src_web_02",
            platform="web",
            title="BMW India sales hit a new high",
            summary="BMW posted strong sales across several car lines.",
            cleaned_text="BMW posted strong sales across several car lines.",
            text_path=tmp_path / "sales.txt",
        ),
        _source(
            source_id="src_web_03",
            platform="web",
            title="Why the BMW X5 still feels like a proper BMW",
            summary="A general review of the BMW X5.",
            cleaned_text="A general review of the BMW X5.",
            text_path=tmp_path / "x5.txt",
        ),
    ]

    accepted, report = analyzer.analyze(
        "Is BMW's EV iX3 the latest electric car by BMW and is it better than BMW petrol cars?",
        sources,
    )

    assert accepted == []
    assert report.failure_category == "named_side_coverage_missing"
    assert report.named_side_source_count_a == 0
    assert report.insufficiency_reason is not None


def _plan(topic: str, subtopic_name: str) -> ResearchPlan:
    return ResearchPlan(
        topic_normalized=topic,
        subtopics=[
            ResearchSubtopic(
                name=subtopic_name,
                core_questions=["What changed?", "Why did buyers care?"],
                source_targets=SourceTargets(wikipedia_anchors=[topic], youtube_evidence_targets=3),
            )
        ],
        core_questions=["What changed?", "Why did buyers care?"],
        query_sets=[QueryGroup(intent="overview", queries=[topic])],
        freshness_policy="mixed",
        source_targets={"wikipedia_pages": 2, "youtube_videos": 10, "youtube_channels": 5},
        source_family_targets={"reference": 1, "video": 2},
        episode_arc=["Hook", "Mechanism", "Stakes"],
        topic_feasibility="medium",
        novelty_hook="The debate is about the mechanism, not the slogan.",
    )


def _source(
    *,
    source_id: str,
    platform: str,
    title: str,
    summary: str,
    cleaned_text: str,
    text_path: Path,
    transcript_segments: list[str] | None = None,
) -> SourceDocument:
    text_path.write_text(cleaned_text, encoding="utf-8")
    return SourceDocument(
        source_id=source_id,
        platform=platform,  # type: ignore[arg-type]
        url=f"https://example.com/{source_id}",
        title=title,
        source_kind="video" if platform == "youtube" else "article",
        content_hash=source_id,
        text_path=str(text_path),
        summary=summary,
        quality_score=0.8,
        cleaned_text=cleaned_text,
        transcript_quality="manual_en" if transcript_segments else "metadata_only",
        transcript_segments=transcript_segments or [],
    )
