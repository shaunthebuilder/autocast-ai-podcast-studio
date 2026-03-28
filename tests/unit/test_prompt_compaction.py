from __future__ import annotations

from app.schemas.research import (
    EvidenceClaim,
    QueryGroup,
    ResearchPlan,
    ResearchSubtopic,
    SourceDocument,
    SourceTargets,
    VerifiedResearch,
    ViewpointCard,
)
from app.schemas.script import (
    EpisodeArgumentMap,
    EpisodeOutline,
    OutlineSegment,
    ScriptDocument,
    ScriptTurn,
)
from app.services.llm.prompt_compaction import (
    compact_argument_map,
    compact_outline,
    compact_plan,
    compact_retry_feedback,
    compact_script,
    compact_sources,
    compact_verified_research,
)


def test_prompt_compaction_helpers_keep_high_signal_fields() -> None:
    plan = ResearchPlan(
        topic_normalized="How container shipping changed global trade",
        subtopics=[
            ResearchSubtopic(
                name="Container standardization",
                core_questions=["Why did box size matter?", "How did intermodal links change?"],
                source_targets=SourceTargets(
                    wikipedia_anchors=["Containerization"],
                    youtube_evidence_targets=3,
                ),
            )
        ],
        core_questions=["Why did box size matter?"],
        query_sets=[QueryGroup(intent="overview", queries=["container shipping overview"])],
        freshness_policy="mixed",
        source_targets={"wikipedia_pages": 2, "youtube_videos": 10, "youtube_channels": 5},
        source_family_targets={"reference": 1, "video": 2},
        episode_arc=["hook", "mechanism", "impact"],
        topic_feasibility="high",
        novelty_hook="The boring box changed the map of trade.",
        supportive_case="The strongest case is that reliability scaled.",
        critical_case="The strongest pushback is that costs shifted elsewhere.",
        agreement_points=["Serious sources agree the standard box changed handling."],
        disagreement_points=["Sources disagree on whether logistics or labor mattered more."],
    )
    source = SourceDocument(
        source_id="src_01",
        platform="wikipedia",
        url="https://example.com",
        title="Containerization",
        source_kind="article",
        content_hash="abc",
        text_path="article.txt",
        summary="A short summary about standardized containers.",
        quality_score=0.9,
        cleaned_text=(
            "Standardized containers reduced handling cost and let ships, trucks, and "
            "trains share the same cargo unit."
        ),
    )
    verified = VerifiedResearch(
        claims=[
            EvidenceClaim(
                claim_id="claim_01",
                claim_text="Standardized boxes reduced handling cost.",
                subtopic="Container standardization",
                supporting_source_ids=["src_01"],
                confidence=0.9,
                contradictions=[],
                status="supported",
                support_reason="Wikipedia support.",
            )
        ],
        research_brief="The box mattered because the whole network reorganized around it.",
        subtopic_syntheses={
            "Container standardization": (
                "The same box could move by ship, truck, and rail without repacking cargo."
            )
        },
        viewpoint_cards=[
            ViewpointCard(
                viewpoint_id="view_01",
                viewpoint_text="The bigger story is that reliability, not steel, changed trade.",
                subtopic="Container standardization",
                signal_strength="strong",
                source_ids=["src_01"],
                source_family="analysis",
                source_platforms=["wikipedia"],
                speaker_name="Logistics historian",
                attribution_text="In a logistics historian's view",
                stance="supportive",
                opinion_confidence=0.74,
            )
        ],
        warnings=[],
    )
    outline = EpisodeOutline(
        segments=[
            OutlineSegment(
                name="Hook",
                summary="The standardized box changed time and reliability.",
                estimated_minutes=1.2,
                claim_refs=["claim_01"],
            )
        ],
        estimated_minutes_total=1.2,
        hook="The boring box changed trade.",
        surprise_moment="Infrastructure mattered more than the box.",
        wrap_up="Reliability changed the geography of production.",
    )
    argument_map = EpisodeArgumentMap(
        central_question="What really changed trade: the box or the network it forced into line?",
        opening_hook="The simple box mattered because it disciplined time.",
        stakes="That shift changed where firms could produce and compete.",
        core_thesis="Containerization mattered because it made reliability scalable.",
        counter_thesis="The tempting counterargument is that it was only a loading innovation.",
        reasoning_beats=[
            {
                "label": "Beat 1",
                "subtopic": "Container standardization",
                "claim_refs": ["claim_01"],
                "evidence": "Standardized boxes reduced handling cost.",
                "challenge": "Is that just efficiency, or a wider market shift?",
                "implication": "Reliability became a strategic advantage.",
            }
        ],
        misconception_or_reversal="The box mattered because the network changed around it.",
        unresolved_tension=(
            "The open question is whether the same predictability created new fragility."
        ),
        closing_payoff="The boring box changed trade by rewriting coordination.",
    )
    script = ScriptDocument(
        title="Container shipping",
        outline=outline,
        turns=[
            ScriptTurn(
                turn_id=1,
                speaker="host_a",
                role="curious",
                emotion="curious",
                text="How did a steel box change global trade so dramatically?",
                estimated_seconds=5.0,
                source_refs=["src_01"],
            )
        ],
        estimated_minutes_total=0.08,
    )

    assert "novelty_hook" in compact_plan(plan)
    assert "supportive_case" in compact_plan(plan)
    assert "agreement_points" in compact_plan(plan)
    assert "source_id=src_01" in compact_sources([source])
    assert "claim_01" in compact_verified_research(verified)
    assert "logistics historian" in compact_verified_research(verified).lower()
    assert "central_question" in compact_argument_map(argument_map)
    assert "Hook" in compact_outline(outline)
    assert "host_a" in compact_script(script)
    assert "reasoning chain is incomplete" in compact_retry_feedback(
        ["reasoning chain is incomplete", "counterargument arrived too late"]
    )
