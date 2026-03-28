from __future__ import annotations

from datetime import UTC, datetime

from app.schemas.request import PodcastRequest
from app.schemas.research import (
    ResearchPlan,
    ResearchSubtopic,
    SourceDocument,
    SourceTargets,
    TopicClassification,
)
from app.services.orchestrator.evaluator import OrchestratorEvaluator
from app.services.research.classifier import TopicClassifier
from app.services.research.planner import ResearchPlanner
from app.services.research.retrieval import (
    rank_youtube_candidates,
    score_web_candidate,
    topic_feasibility_signal,
    transcript_is_usable,
    web_candidate_is_topical,
    youtube_metadata_is_usable,
    youtube_quality_score,
    youtube_source_is_usable,
)
from app.services.research.summarizer import ResearchSummarizer
from app.services.research.topic_analysis import build_topic_profile
from app.services.research.topic_understanding import TopicUnderstandingService
from app.services.research.verifier import EvidenceVerifier


def _podcast_request(**overrides: object) -> PodcastRequest:
    payload: dict[str, object] = {
        "job_id": "job-default",
        "topic": "Is Pluto a planet or not?",
        "target_length_min": 8,
        "host_a_persona_id": "fixture_host_a",
        "host_b_persona_id": "fixture_host_b",
        "mode": "quality",
    }
    payload.update(overrides)
    return PodcastRequest(**payload)


def test_youtube_ranking_prefers_transcript_backed_content(fixture_topics):
    videos = fixture_topics["container_shipping"]["youtube_videos"]
    ranked = rank_youtube_candidates(videos, freshness_sensitive=False)
    assert ranked[0]["transcript_quality"] in {"manual_en", "generated_en"}
    assert transcript_is_usable(ranked[0]) is True
    assert youtube_quality_score(ranked[0]) > 0.4


def test_metadata_backed_youtube_sources_are_usable():
    video = {
        "title": "Breaking down the crisis",
        "description": (
            "An on-the-ground explainer covering the timeline, key actors, regional spillover, "
            "and why the latest escalation matters for oil markets and diplomacy."
        ),
        "chapters": ["Timeline", "Military response", "Regional impact"],
        "transcript_quality": "metadata_only",
        "transcript_segments": [],
        "ranking_score": 12.0,
    }

    assert transcript_is_usable(video) is False
    assert youtube_metadata_is_usable(video) is True
    assert youtube_source_is_usable(video) is True
    assert youtube_quality_score(video) >= 0.24


def test_topic_feasibility_signal():
    assert topic_feasibility_signal(2, 8) == "high"
    assert topic_feasibility_signal(1, 4) == "medium"
    assert topic_feasibility_signal(0, 1) == "low"


def test_planner_marks_insufficient_fixture_topic_low():
    planner = ResearchPlanner(text_provider=None, fixture_mode=True)
    request = _podcast_request(
        job_id="job123",
        topic="The secret history of warehouse label color codes in one small industrial district",
    )
    plan = planner.plan(request)
    assert plan.topic_feasibility == "low"


def test_planner_targets_more_youtube_sources_for_live_topics():
    planner = ResearchPlanner(text_provider=None, fixture_mode=False)
    request = _podcast_request(
        job_id="job124",
        topic="Is Pluto a planet or not?",
    )

    plan = planner.plan(request)

    assert plan.source_targets["youtube_videos"] >= 6
    assert plan.source_targets["accepted_sources"] >= 14
    assert "social" in plan.source_family_targets
    assert plan.supportive_case
    assert plan.critical_case
    assert plan.agreement_points
    assert plan.disagreement_points
    assert all(subtopic.source_targets.youtube_evidence_targets >= 2 for subtopic in plan.subtopics)


def test_planner_marks_recent_release_topic_freshness_sensitive():
    planner = ResearchPlanner(text_provider=None, fixture_mode=False)
    request = _podcast_request(
        job_id="job125",
        topic="OpenAI GPT-5.4 release in March 2026",
    )

    plan = planner.plan(request)

    assert plan.freshness_policy == "freshness-sensitive"
    intents = {group.intent for group in plan.query_sets}
    assert {
        "background",
        "primary_official",
        "breaking_latest",
        "reputable_news",
        "expert_analysis",
        "supportive_case",
        "agreement_consensus",
        "disagreement_faultlines",
        "counter_position",
        "social_corroboration",
    } <= intents
    assert any(
        any(marker in query.lower() for marker in ("latest", "breaking", "update"))
        for group in plan.query_sets
        for query in group.queries
    )
    assert plan.topic_domain == "technology"
    assert "release facts" in plan.research_posture.lower()


def test_topic_classifier_uses_request_angle_and_audience_for_product_debate() -> None:
    classifier = TopicClassifier()
    request = _podcast_request(
        job_id="job-bmw-1",
        topic=(
            "Is BMW's EV iX3 the most sophisticated BMW car ever made? "
            "Is it better than BMW petrol cars?"
        ),
        audience="BMW Car Fans and EV enthusiasts",
        angle="EV vs ICE and what counts as a pure BMW driving experience",
    )

    classification = classifier.classify(request)

    assert classification.topic_kind == "comparison"
    assert classification.topic_domain == "automotive"
    assert classification.comparison_subtype == "comparison_product"
    assert classification.comparison_mode == "product_vs_class"
    assert classification.comparison_side_a == "BMW iX3"
    assert classification.comparison_side_b == "BMW petrol cars"
    assert classification.comparison_sides_confident is True
    assert classification.normalized_topic == (
        "is bmw's ev ix3 the most sophisticated bmw car ever made? "
        "is it better than bmw petrol cars"
    )
    assert classification.classification_warnings == []
    assert classification.intent_frame.comparison_side_a == "BMW iX3"
    assert classification.intent_frame.comparison_side_b == "BMW petrol cars"
    assert classification.intent_frame.debate_mode == "tradeoff"
    assert "brand_identity_tradeoff" in classification.intent_signals
    assert "ev_vs_ice" in classification.intent_signals
    assert (
        "driving purity" in classification.debate_goal.lower()
        or "bmw-like" in classification.debate_goal.lower()
    )


def test_topic_understanding_enriches_automotive_product_debate(test_settings) -> None:
    class _WebSearchStub:
        def search(self, query: str, **_: object) -> list[dict[str, object]]:
            return [
                {
                    "title": "BMW iX3 review: how BMW's EV compares with petrol SUVs",
                    "url": "https://example.com/bmw-ix3-review",
                    "snippet": (
                        "BMW iX3 versus BMW petrol SUVs on software, dynamics, and ownership."
                    ),
                }
            ]

    class _NewsSearchStub:
        def search(self, query: str, **_: object) -> list[dict[str, object]]:
            return [
                {
                    "title": "Latest BMW iX3 update and positioning inside BMW's EV push",
                    "url": "https://example.com/bmw-ix3-news",
                    "snippet": "Coverage of where the iX3 sits against legacy petrol BMWs.",
                }
            ]

    class _WikipediaStub:
        def search(self, topic: str, limit: int = 2) -> list[dict[str, object]]:
            del limit
            return [{"title": topic.replace("BMW's EV ", "BMW "), "pageid": 123, "snippet": ""}]

    class _YouTubeStub:
        def search(self, query: str, **_: object) -> list[dict[str, object]]:
            return [
                {
                    "id": "abc123",
                    "title": f"{query} driving impressions",
                    "description": (
                        "BMW iX3 versus petrol BMW driving feel and ownership tradeoffs."
                    ),
                }
            ]

    service = TopicUnderstandingService(
        test_settings,
        _WebSearchStub(),
        _NewsSearchStub(),
        _WikipediaStub(),
        _YouTubeStub(),
    )
    request = _podcast_request(
        job_id="job-bmw-understanding",
        topic=(
            "Is BMW's EV iX3 the most sophisticated BMW car ever made? "
            "Is it better than BMW petrol cars?"
        ),
        audience="BMW Car Fans and EV enthusiasts",
        angle="EV vs ICE and what counts as a pure BMW driving experience",
    )

    understanding = service.understand(request)

    assert understanding.candidate_domain == "automotive"
    assert understanding.primary_subject == "BMW iX3"
    assert understanding.comparison_target == "BMW petrol cars"
    assert understanding.debate_shape == "product review with comparative tradeoffs"
    assert understanding.likely_comparison_mode == "product_vs_class"
    assert understanding.candidate_side_a == "BMW iX3"
    assert understanding.candidate_side_b == "BMW petrol cars"
    assert understanding.confidence > 0.3
    assert understanding.enrichment_sources
    assert all(source.non_evidentiary is True for source in understanding.enrichment_sources)
    assert request.topic not in understanding.query_bundle
    assert "BMW iX3 review" in understanding.query_bundle
    assert "BMW iX3 specs" in understanding.query_bundle
    assert "BMW iX3 vs BMW petrol cars" in understanding.query_bundle


def test_topic_classifier_does_not_force_automotive_latest_prompt_into_fresh_breaking_mode() -> (
    None
):
    classifier = TopicClassifier()
    request = _podcast_request(
        job_id="job-bmw-freshness",
        topic=(
            "Is BMW's EV iX3 the latest electric car by BMW and is it better than BMW petrol cars?"
        ),
        audience="car enthusiasts",
        angle="what counts as a pure BMW driving experience",
    )

    classification = classifier.classify(request)

    assert classification.topic_domain == "automotive"
    assert classification.freshness_policy_hint == "mixed"


def test_plan_review_fails_when_classification_frame_is_invalid() -> None:
    evaluator = OrchestratorEvaluator()
    plan = ResearchPlan(
        topic_normalized="Is X better than Y?",
        topic_domain="automotive",
        research_posture="Compare the named product and the comparison class.",
        subtopics=[
            ResearchSubtopic(
                name="What is actually being compared and by what standard",
                core_questions=["What is the right standard?"],
                source_targets=SourceTargets(
                    wikipedia_anchors=["BMW iX3"],
                    youtube_evidence_targets=2,
                ),
            )
        ]
        * 4,
        core_questions=["What is the right standard?"],
        query_sets=[],
        freshness_policy="mixed",
        source_targets={},
        source_family_targets={},
        episode_arc=["Hook"],
        topic_feasibility="medium",
        novelty_hook="A tradeoff debate.",
        supportive_case="Best case for the EV.",
        critical_case="Best case for petrol BMWs.",
        agreement_points=["There is a real EV vs ICE tradeoff."],
        disagreement_points=["Whether sophistication beats driving feel."],
    )
    classification = TopicClassification(
        raw_topic="Is X better than Y?",
        normalized_topic="is x better than y",
        topic_kind="comparison",
        comparison_subtype="comparison_product",
        comparison_mode="product_vs_class",
        comparison_side_a="BMW Car",
        comparison_side_b="Car Enthusiasts",
        comparison_sides_confident=False,
        debate_goal="Bad frame.",
        intent_signals=["explicit_comparison"],
        topic_entities=["BMW Car", "Car Enthusiasts"],
        classification_warnings=["comparison_side_a_invalid", "comparison_side_audience_leak"],
        topic_domain="automotive",
        freshness_policy_hint="mixed",
        opposition_frame="best case for each side",
        research_posture="Compare things.",
        reasoning_notes=[],
    )

    evaluation = evaluator.evaluate_plan(plan, classification=classification)

    assert evaluation.pass_ is False
    assert any(
        "classification frame is invalid" in item.lower() for item in evaluation.missing_subtopics
    )


def test_planner_uses_product_comparison_subtopics_not_entertainment_template() -> None:
    planner = ResearchPlanner(text_provider=None, fixture_mode=False, enable_model_generation=False)
    classification = TopicClassification(
        raw_topic=(
            "Is BMW's EV iX3 the most sophisticated BMW car ever made? "
            "Is it better than BMW petrol cars?"
        ),
        normalized_topic=(
            "is bmw's ev ix3 the most sophisticated bmw car ever made is it better than "
            "bmw petrol cars"
        ),
        topic_kind="comparison",
        comparison_subtype="comparison_product",
        comparison_mode="product_vs_class",
        comparison_side_a="BMW iX3",
        comparison_side_b="BMW petrol cars",
        comparison_sides_confident=True,
        debate_goal=(
            "Test whether BMW iX3 is more sophisticated or more BMW-like than BMW petrol cars."
        ),
        intent_signals=["explicit_comparison", "ev_vs_ice", "brand_identity_tradeoff"],
        topic_entities=["BMW iX3", "BMW petrol cars"],
        classification_warnings=[],
        topic_domain="automotive",
        freshness_policy_hint="freshness-sensitive",
        opposition_frame="best case for each side, plus where the comparison breaks down",
        research_posture="Focus on product shifts, competitive pressure, and driving tradeoffs.",
        reasoning_notes=[],
    )
    request = _podcast_request(
        job_id="job-bmw-2",
        topic=classification.raw_topic,
        audience="BMW Car Fans and EV enthusiasts",
        angle="EV vs ICE and what counts as a pure BMW driving experience",
    )

    plan = planner.plan(request, classification=classification)

    subtopics = {subtopic.name for subtopic in plan.subtopics}
    assert "What is actually being compared and by what standard" in subtopics
    assert "Engineering sophistication and platform tradeoffs" in subtopics
    assert "Career breakout and franchise leverage" not in subtopics
    assert "Commercial visibility and mainstream reach" not in subtopics
    query_text = " ".join(query for group in plan.query_sets for query in group.queries).lower()
    assert (
        "bmw ix3 vs bmw petrol cars" in query_text
        or "bmw ix3 compared with bmw petrol cars" in query_text
    )
    assert "pure bmw" in query_text or "driving experience" in query_text
    assert classification.raw_topic.lower() not in query_text
    assert all(
        anchor.lower() != classification.raw_topic.lower()
        for subtopic in plan.subtopics
        for anchor in subtopic.source_targets.wikipedia_anchors
    )


def test_web_candidate_rejects_off_topic_reference_for_bmw_prompt() -> None:
    profile = build_topic_profile(
        "Is BMW's EV iX3 the most sophisticated BMW car ever made? "
        "Is it better than BMW petrol cars?"
    )

    candidate = {
        "title": "Signalling (economics)",
        "snippet": "Signalling studies how agents convey hidden information in markets.",
        "source_family": "reference",
        "reliability_tier": "B",
    }

    assert web_candidate_is_topical(candidate, topic_profile=profile) is False


def test_topic_profile_classifies_domain_and_research_posture():
    profile = build_topic_profile("The Atlantic ceasefire talks in March 2026")

    assert profile.topic_kind == "current_event"
    assert profile.topic_domain == "geopolitics"
    assert "confirmed events" in profile.research_posture.lower()


def test_research_summarizer_builds_distinct_subtopic_syntheses():
    summarizer = ResearchSummarizer()
    plan = ResearchPlan(
        topic_normalized="How container shipping changed global trade",
        subtopics=[
            ResearchSubtopic(
                name="Container standardization",
                core_questions=["How did standardized box sizes change shipping?"],
                source_targets=SourceTargets(
                    wikipedia_anchors=["Containerization"],
                    youtube_evidence_targets=3,
                ),
            ),
            ResearchSubtopic(
                name="Ports, cranes, and intermodal redesign",
                core_questions=["What infrastructure had to change around the box?"],
                source_targets=SourceTargets(
                    wikipedia_anchors=["Containerization"],
                    youtube_evidence_targets=3,
                ),
            ),
        ],
        core_questions=[],
        query_sets=[],
        freshness_policy="mixed",
        source_targets={"wikipedia_pages": 2, "youtube_videos": 10, "youtube_channels": 5},
        source_family_targets={},
        episode_arc=[],
        topic_feasibility="high",
        novelty_hook="A standard box reshaped global trade.",
    )
    timestamp = datetime.now(UTC)
    sources = [
        SourceDocument(
            source_id="src_wiki_01",
            platform="wikipedia",
            url="https://en.wikipedia.org/wiki/Containerization",
            title="Containerization",
            source_kind="article",
            retrieved_at=timestamp,
            content_hash="hash1",
            text_path="outputs/src_wiki_01.txt",
            summary=(
                "Standardized container sizes allowed cargo to move across ships, "
                "trucks, and trains without repacking."
            ),
            quality_score=0.95,
            cleaned_text=(
                "Standardized box sizes meant the same container could move across ships, "
                "railcars, "
                "and trucks without repacking. The standard unlocked scale and simpler handling."
            ),
        ),
        SourceDocument(
            source_id="src_yt_01",
            platform="youtube",
            url="https://youtube.com/watch?v=abc123",
            title="How ports changed for containers",
            source_kind="video",
            retrieved_at=timestamp,
            content_hash="hash2",
            text_path="outputs/src_yt_01.txt",
            summary="Ports installed cranes and storage yards built for container flows.",
            quality_score=0.9,
            cleaned_text="",
            transcript_segments=[
                "Container ports needed giant cranes, paved container yards, and truck "
                "gates designed for steady box flows.",
                "Rail terminals also changed because boxes had to move directly between "
                "ships, trains, and trucks.",
            ],
        ),
    ]

    syntheses, refs = summarizer.build_subtopic_syntheses(
        plan,
        sources,
        topic=plan.topic_normalized,
    )

    assert "standardized box sizes" in syntheses["Container standardization"].lower()
    assert "cranes" in syntheses["Ports, cranes, and intermodal redesign"].lower()
    assert (
        syntheses["Container standardization"]
        != syntheses["Ports, cranes, and intermodal redesign"]
    )
    assert refs["Container standardization"]
    assert refs["Ports, cranes, and intermodal redesign"]


def test_web_ranking_prefers_release_coverage_over_derivative_gpt_story() -> None:
    profile = build_topic_profile("OpenAI GPT-5.4 release in March 2026")
    release_story = {
        "title": "OpenAI releases GPT-5.4 mini and nano in March 2026",
        "snippet": (
            "OpenAI announced the GPT-5.4 release in March 2026, outlining pricing, "
            "timing, and what changed in the launch."
        ),
        "reliability_tier": "B",
        "source_family": "news",
        "author": "Reporter",
        "published_at": datetime(2026, 3, 18, tzinfo=UTC),
    }
    derivative_story = {
        "title": "OpenAI releases GPT-5.4 prompting guide for frontend design",
        "snippet": (
            "A design playbook for GPT-5.4 focuses on real content over placeholder text "
            "and better UI prompting."
        ),
        "reliability_tier": "B",
        "source_family": "analysis",
        "author": "Reporter",
        "published_at": datetime(2026, 3, 23, tzinfo=UTC),
    }

    assert score_web_candidate(
        release_story,
        freshness_sensitive=True,
        topic_profile=profile,
    ) > score_web_candidate(
        derivative_story,
        freshness_sensitive=True,
        topic_profile=profile,
    )


def test_verifier_claim_selection_prefers_release_relevant_sentences() -> None:
    verifier = EvidenceVerifier(text_provider=None, fixture_mode=False)
    topic_profile = build_topic_profile("OpenAI GPT-5.4 release in March 2026")
    sources = [
        SourceDocument(
            source_id="src_web_release",
            platform="web",
            url="https://example.com/release",
            title="OpenAI releases GPT-5.4 mini and nano in March 2026",
            source_kind="article",
            content_hash="release",
            text_path="release.txt",
            summary=(
                "OpenAI announced GPT-5.4 mini and nano on March 17, 2026, extending the "
                "March 2026 release with faster and cheaper variants."
            ),
            quality_score=0.94,
            cleaned_text=(
                "OpenAI announced GPT-5.4 mini and nano on March 17, 2026, extending the "
                "March 2026 release with faster and cheaper variants for developers."
            ),
            source_family="news",
            reliability_tier="B",
            domain="example.com",
            freshness_score=0.9,
        ),
        SourceDocument(
            source_id="src_web_derivative",
            platform="web",
            url="https://example.com/design",
            title="OpenAI releases GPT-5.4 prompting guide for frontend design",
            source_kind="article",
            content_hash="design",
            text_path="design.txt",
            summary=(
                "The guide tells designers to use real content over placeholder text and "
                "generate stronger layouts."
            ),
            quality_score=0.9,
            cleaned_text=(
                "Feeding real content rather than placeholder text causes the model to "
                "generate more appropriate structures and more believable copy."
            ),
            source_family="analysis",
            reliability_tier="B",
            domain="example.com",
            freshness_score=0.9,
        ),
    ]

    claims = verifier._claim_texts(
        "OpenAI announced GPT-5.4 mini and nano on March 17, 2026. "
        "Feeding real content rather than placeholder text improves frontend prompts.",
        sources,
        "What happened and what changed most recently",
        topic_profile=topic_profile,
    )

    assert claims
    assert "march 17, 2026" in claims[0].lower() or "announced gpt-5.4" in claims[0].lower()
    assert "placeholder text" not in claims[0].lower()
