from __future__ import annotations

from app.core.runtime import build_runtime
from app.core.settings import Settings
from app.schemas.request import PodcastRequest
from app.schemas.research import EvidenceClaim, VerifiedResearch
from app.schemas.script import (
    EpisodeArgumentMap,
    EpisodeOutline,
    OutlineSegment,
    ScriptDocument,
    ScriptTurn,
)
from app.services.orchestrator.evaluator import OrchestratorEvaluator
from app.services.script.analysis import (
    challenge_rebuttal_pairs,
    closing_aftertaste_present,
    closing_payoff_present,
    counterargument_present,
    debate_turn_count,
    early_counterpressure_present,
    filler_question_turns,
    generic_analogy_turns,
    generic_filler_turns,
    host_a_challenge_ratio,
    host_b_rebuttal_ratio,
    host_role_alignment_ok,
    normalize_turn_text,
    opening_hook_present,
    overlap_turn_count,
    reasoning_chain_score,
    repeated_turn_count,
    reversal_present,
    source_backed_turn_ratio,
    stakes_present,
    summary_only_turns,
    unique_turn_ratio,
)
from app.services.script.editor import DialogueEditor
from app.services.script.framer import EditorialFramer
from app.services.script.outline import OutlineGenerator
from app.services.script.writer import ScriptWriter
from app.services.tts.chatterbox_mlx_provider import ChatterboxMLXProvider


def _podcast_request(**overrides: object) -> PodcastRequest:
    payload: dict[str, object] = {
        "job_id": "job-default",
        "topic": "How container shipping changed global trade",
        "target_length_min": 8,
        "host_a_persona_id": "fixture_host_a",
        "host_b_persona_id": "fixture_host_b",
        "mode": "quality",
    }
    payload.update(overrides)
    return PodcastRequest(**payload)


def _verified_research() -> VerifiedResearch:
    return VerifiedResearch(
        claims=[
            EvidenceClaim(
                claim_id="claim_01",
                claim_text="Containerization sharply reduced loading delays and cargo theft.",
                subtopic="Hook",
                supporting_source_ids=["src_wiki_01", "src_yt_01"],
                confidence=0.9,
                contradictions=[],
                status="supported",
                support_reason="Wikipedia plus transcript-backed YouTube support.",
            ),
            EvidenceClaim(
                claim_id="claim_02",
                claim_text=(
                    "Ports invested in specialized cranes, yards, and rail links because "
                    "standard boxes only paid off after the network was rebuilt around them."
                ),
                subtopic="Infrastructure",
                supporting_source_ids=["src_wiki_01", "src_yt_02"],
                confidence=0.88,
                contradictions=[],
                status="supported",
                support_reason="Independent source families support the mechanism.",
            ),
            EvidenceClaim(
                claim_id="claim_03",
                claim_text=(
                    "Reliable cheap shipping let firms split production across countries, "
                    "which changed who could compete and where factories could sit."
                ),
                subtopic="Stakes",
                supporting_source_ids=["src_wiki_01", "src_yt_03"],
                confidence=0.9,
                contradictions=[],
                status="supported",
                support_reason="Wikipedia plus transcript-backed YouTube support.",
            ),
        ],
        research_brief=(
            "Supported sources show that standardized boxes changed time, reliability, and "
            "industrial geography."
        ),
        subtopic_syntheses={
            "Hook": (
                "Before containers, cargo was handled piece by piece and ships sat in port "
                "for days. Standard boxes cut loading time and reduced theft."
            ),
            "Infrastructure": (
                "Container ports needed cranes, storage yards, and rail connections built "
                "for those boxes, because the same box had to move through the whole network."
            ),
            "Stakes": (
                "Cheaper, more predictable shipping let companies separate factories, "
                "suppliers, and markets across borders."
            ),
        },
        warnings=[],
    )


def _argument_map() -> EpisodeArgumentMap:
    return EpisodeArgumentMap(
        central_question=(
            "What really changed global trade: the steel box itself, or the fact that it forced "
            "the entire transport network to behave differently?"
        ),
        opening_hook=(
            "Most people remember containerization as a logistics upgrade, but the stronger claim "
            "is that it rewrote the economics of distance."
        ),
        stakes=(
            "This matters because once distance became predictable, production, bargaining power, "
            "and industrial geography all shifted."
        ),
        core_thesis=(
            "Containerization mattered because it turned uncertainty into schedule discipline."
        ),
        counter_thesis=(
            "The tempting counterargument is that containerization was just a faster loading "
            "method rather than a deeper restructuring of the system."
        ),
        reasoning_beats=[
            {
                "label": "Beat 1",
                "subtopic": "Hook",
                "claim_refs": ["claim_01"],
                "evidence": "Containerization sharply reduced loading delays and cargo theft.",
                "challenge": (
                    "Is that just operational efficiency, or the start of a different market logic?"
                ),
                "implication": (
                    "If port time collapses, reliability becomes tradable "
                    "power rather than a nice bonus."
                ),
            },
            {
                "label": "Beat 2",
                "subtopic": "Infrastructure",
                "claim_refs": ["claim_02"],
                "evidence": (
                    "Ports invested in specialized cranes, yards, and rail links because the "
                    "box only paid off after the network was rebuilt around it."
                ),
                "challenge": (
                    "If the system had to be rebuilt, then was the box really "
                    "the invention or just the trigger?"
                ),
                "implication": (
                    "The infrastructure response is what turns a tool into a systemic advantage."
                ),
            },
            {
                "label": "Beat 3",
                "subtopic": "Stakes",
                "claim_refs": ["claim_03"],
                "evidence": (
                    "Reliable cheap shipping let firms split production across countries, "
                    "which changed who could compete."
                ),
                "challenge": (
                    "If that is true, the argument is no longer about ports; it is about power."
                ),
                "implication": "The winner is whoever can design around predictability fastest.",
            },
        ],
        misconception_or_reversal=(
            "The misconception is that containers matter because they move boxes faster. "
            "The reversal is that they mattered because they made planning radically "
            "more reliable."
        ),
        unresolved_tension=(
            "The unresolved tension is whether the same predictability that made trade "
            "cheaper also made supply chains more brittle and politically explosive."
        ),
        closing_payoff=(
            "The payoff is that containerization still matters because it changed not just freight "
            "handling, but the strategic shape of production itself."
        ),
    )


class _CapturingTextProvider:
    provider_name = "capturing_text"

    def __init__(self) -> None:
        self.prompt = ""

    def generate_text(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        max_tokens: int = 1200,
    ) -> str:
        raise AssertionError("generate_text should not be used in this test")

    def generate_structured(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        response_model,
        max_tokens: int = 1600,
    ):
        del mode, temperature, max_tokens
        self.prompt = prompt
        return response_model.model_validate(
            {
                "turns": [
                    {
                        "speaker": "host_a",
                        "text": (
                            "Most people think Pluto was demoted for a petty technicality, "
                            "but the real dispute is about what kind of rule a planet needs."
                        ),
                        "source_refs": ["src_wiki_01"],
                    },
                    {
                        "speaker": "host_b",
                        "text": (
                            "The mechanism is definitional discipline: once astronomers demanded "
                            "orbital dominance, Pluto stopped fitting the stronger standard."
                        ),
                        "source_refs": ["src_yt_01"],
                    },
                    {
                        "speaker": "host_a",
                        "text": (
                            "But that still leaves the harder question: was the rule clarifying "
                            "science, or just exposing how unstable the old category already was?"
                        ),
                        "source_refs": ["src_wiki_02"],
                    },
                    {
                        "speaker": "host_b",
                        "text": (
                            "That is why the Pluto fight lingers. It is really an argument about "
                            "whether taxonomy should protect intuition or force precision."
                        ),
                        "source_refs": ["src_yt_02"],
                    },
                ]
            }
        )

    def healthcheck(self):
        raise AssertionError("healthcheck should not be used in this test")


def test_script_analysis_flags_duplicates_and_fillers() -> None:
    turns = [
        ScriptTurn(
            turn_id=1,
            speaker="host_a",
            role="challenger",
            emotion="probing",
            text="Okay, but why does that matter for the rest of us?",
            estimated_seconds=4.0,
            source_refs=["src_01"],
        ),
        ScriptTurn(
            turn_id=2,
            speaker="host_b",
            role="litigator",
            emotion="authoritative",
            text="Container ports needed cranes, rail links, and yard systems built for boxes.",
            estimated_seconds=6.0,
            source_refs=["src_02"],
        ),
        ScriptTurn(
            turn_id=3,
            speaker="host_b",
            role="litigator",
            emotion="authoritative",
            text="Container ports needed cranes, rail links, and yard systems built for boxes.",
            estimated_seconds=6.0,
            source_refs=["src_02"],
        ),
    ]

    assert normalize_turn_text("Wait, really?!") == "wait really"
    assert repeated_turn_count(turns) == 1
    assert unique_turn_ratio(turns) < 1.0
    assert generic_filler_turns(turns) == 1
    assert source_backed_turn_ratio(turns) == 1.0


def test_script_analysis_tracks_reasoning_and_debate_tension() -> None:
    turns = [
        ScriptTurn(
            turn_id=1,
            speaker="host_a",
            role="challenger",
            emotion="probing",
            debate_move="hook",
            text=(
                "Most people treat containerization like a boring logistics upgrade, but I want "
                "to put a harder claim on trial: did it actually rewrite the economics of distance?"
            ),
            estimated_seconds=10.0,
            argument_beat_refs=["Beat 1"],
            source_refs=["src_01"],
        ),
        ScriptTurn(
            turn_id=2,
            speaker="host_b",
            role="litigator",
            emotion="authoritative",
            debate_move="thesis",
            text=(
                "It did, because the mechanism was reliability. Once ships stopped sitting in port "
                "for days, planning became disciplined enough to reorganize whole supply chains."
            ),
            estimated_seconds=10.0,
            argument_beat_refs=["Beat 1"],
            source_refs=["src_02"],
        ),
        ScriptTurn(
            turn_id=3,
            speaker="host_a",
            role="challenger",
            emotion="incisive",
            debate_move="challenge",
            text=(
                "But here is the problem. Faster loading sounds like efficiency, "
                "not transformation. Why should anyone accept the stronger conclusion?"
            ),
            estimated_seconds=8.0,
            argument_beat_refs=["Beat 1"],
            source_refs=["src_03"],
        ),
        ScriptTurn(
            turn_id=4,
            speaker="host_b",
            role="litigator",
            emotion="measured",
            debate_move="rebuttal",
            text=(
                "Because the mechanism is hiding in plain sight. Ports and rail links "
                "had to be rebuilt around the box, which meant the entire network "
                "started behaving differently."
            ),
            estimated_seconds=10.0,
            argument_beat_refs=["Beat 1", "Beat 2"],
            source_refs=["src_04"],
        ),
        ScriptTurn(
            turn_id=5,
            speaker="host_a",
            role="challenger",
            emotion="urgent",
            debate_move="stakes",
            text=(
                "And that is where the stakes change. If predictability becomes the real product, "
                "then the winners are whoever can redesign around it first."
            ),
            estimated_seconds=9.0,
            argument_beat_refs=["Beat 3"],
            source_refs=["src_05"],
        ),
        ScriptTurn(
            turn_id=6,
            speaker="host_b",
            role="litigator",
            emotion="wry",
            debate_move="closing_question",
            text=(
                "That is the payoff and the lingering tension. Containerization made "
                "trade cheaper, but it also created a system whose brittleness still "
                "shapes global shocks today."
            ),
            estimated_seconds=9.0,
            argument_beat_refs=["Beat 3"],
            source_refs=["src_06"],
        ),
    ]

    assert opening_hook_present(turns) is True
    assert closing_payoff_present(turns) is True
    assert closing_aftertaste_present(turns) is True
    assert debate_turn_count(turns) >= 2
    assert challenge_rebuttal_pairs(turns) >= 1
    assert counterargument_present(turns) is True
    assert early_counterpressure_present(turns) is True
    assert stakes_present(turns) is True
    assert reversal_present(turns) is True
    assert filler_question_turns(turns) == 0
    assert summary_only_turns(turns) <= 1
    assert generic_analogy_turns(turns) == 0
    assert host_a_challenge_ratio(turns) >= 0.5
    assert host_b_rebuttal_ratio(turns) >= 0.5
    assert host_role_alignment_ok(turns) is True
    assert reasoning_chain_score(turns) >= 0.75


def test_evaluator_accepts_structural_debate_without_canned_markers() -> None:
    evaluator = OrchestratorEvaluator()
    script = _strong_script_for_evaluator()

    evaluation = evaluator.evaluate_script(script, _verified_research())

    assert evaluation.pass_ is True


def test_outline_composes_case_for_against_and_fault_line_from_research() -> None:
    request = _podcast_request(
        job_id="job789",
        topic="Is Pluto a planet or not?",
    )

    outline = OutlineGenerator().create_outline(request, _argument_map(), _verified_research())

    assert [segment.name for segment in outline.segments] == [
        "Hook",
        "Baseline",
        "Case For",
        "Case Against",
        "Fault Line",
        "Verdict",
    ]


def _strong_script_for_evaluator() -> ScriptDocument:
    outline = OutlineGenerator().create_outline(
        _podcast_request(
            job_id="job789",
            topic="Is Pluto a planet or not?",
        ),
        _argument_map(),
        _verified_research(),
    )
    return ScriptDocument(
        title="Is Pluto a planet or not?",
        outline=outline,
        turns=[
            ScriptTurn(
                turn_id=1,
                speaker="host_a",
                role="challenger",
                emotion="incisive",
                debate_move="hook",
                argument_beat_refs=["Beat 1"],
                text=(
                    "Pluto was not demoted for being small; it was demoted because astronomy "
                    "chose a harsher rule for what counts as a planet."
                ),
                estimated_seconds=8.0,
                source_refs=["src_wiki_01"],
            ),
            ScriptTurn(
                turn_id=2,
                speaker="host_b",
                role="litigator",
                emotion="authoritative",
                debate_move="thesis",
                argument_beat_refs=["Beat 1"],
                text=(
                    "That harsher rule was orbital dominance, and the point of it was to "
                    "separate bodies that govern their zone from bodies that share it."
                ),
                estimated_seconds=9.0,
                source_refs=["src_yt_01"],
            ),
            ScriptTurn(
                turn_id=3,
                speaker="host_a",
                role="challenger",
                emotion="probing",
                debate_move="challenge",
                argument_beat_refs=["Beat 1"],
                text=(
                    "Then the real dispute is not Pluto itself. It is whether a category should "
                    "follow intuitive resemblance or the deeper system logic behind it."
                ),
                estimated_seconds=9.0,
                source_refs=["src_wiki_02"],
            ),
            ScriptTurn(
                turn_id=4,
                speaker="host_b",
                role="litigator",
                emotion="measured",
                debate_move="rebuttal",
                argument_beat_refs=["Beat 1", "Beat 2"],
                text=(
                    "The scientific answer favors system logic, because once the category stops "
                    "tracking dominance, the definition stops explaining why the eight larger "
                    "planets structure the solar system differently."
                ),
                estimated_seconds=10.0,
                source_refs=["src_yt_02"],
            ),
            ScriptTurn(
                turn_id=5,
                speaker="host_a",
                role="challenger",
                emotion="urgent",
                debate_move="stakes",
                argument_beat_refs=["Beat 3"],
                text=(
                    "And that matters because the Pluto vote exposed a larger tension over "
                    "whether science owes the public a category that feels true or one that "
                    "stays analytically clean."
                ),
                estimated_seconds=9.0,
                source_refs=["src_wiki_01"],
            ),
            ScriptTurn(
                turn_id=6,
                speaker="host_b",
                role="litigator",
                emotion="authoritative",
                debate_move="reversal",
                argument_beat_refs=["Beat 3"],
                text=(
                    "The reversal is that Pluto survives culturally not because the science is "
                    "weak, but because the stronger rule also reveals how unstable the older "
                    "intuition always was."
                ),
                estimated_seconds=9.0,
                source_refs=["src_yt_01"],
            ),
            ScriptTurn(
                turn_id=7,
                speaker="host_a",
                role="challenger",
                emotion="incisive",
                debate_move="challenge",
                argument_beat_refs=["Beat 3"],
                text=(
                    "So the real accusation is not that astronomers were wrong, but that they "
                    "solved a technical problem by creating a public one that still refuses to "
                    "die."
                ),
                estimated_seconds=8.0,
                source_refs=["src_wiki_02"],
            ),
            ScriptTurn(
                turn_id=8,
                speaker="host_b",
                role="litigator",
                emotion="surgical",
                debate_move="closing_question",
                argument_beat_refs=["Beat 3"],
                text=(
                    "Which leaves the listener with the hard question: should a planet be the "
                    "kind of world that feels familiar, or the kind of body whose gravity "
                    "actually wins?"
                ),
                estimated_seconds=8.0,
                source_refs=["src_yt_02"],
            ),
        ],
        estimated_minutes_total=6.3,
        warnings=[],
    )


def test_argument_map_generation_extracts_tension_structure() -> None:
    framer = EditorialFramer(text_provider=None, fixture_mode=False)
    request = _podcast_request(
        job_id="job123",
        topic="How container shipping changed global trade",
    )
    argument_map, diagnostic = framer.frame_with_diagnostic(request, _verified_research())

    assert diagnostic.source == "fallback"
    assert argument_map.central_question.endswith("?")
    assert len(argument_map.reasoning_beats) >= 3
    assert (
        "counterargument" in argument_map.counter_thesis.lower()
        or "tempting" in argument_map.counter_thesis.lower()
    )
    assert len(argument_map.unresolved_tension.split()) >= 8


def test_script_evaluation_allows_draft_under_hard_ten_minute_cap() -> None:
    evaluator = OrchestratorEvaluator()
    base_script = _strong_script_for_evaluator()
    script = base_script.model_copy(update={"estimated_minutes_total": 9.77})

    evaluation = evaluator.evaluate_script(script, _verified_research())

    assert evaluation.pass_ is True


def test_editorial_framer_stays_deterministic_when_model_stage_is_disabled() -> None:
    framer = EditorialFramer(
        text_provider=_CapturingTextProvider(),
        fixture_mode=False,
        enable_model_generation=False,
    )
    request = _podcast_request(
        job_id="job124",
        topic="Why did Audi lose its sheen in the luxury market?",
    )

    argument_map, diagnostic = framer.frame_with_diagnostic(request, _verified_research())

    assert diagnostic.source == "fallback"
    assert diagnostic.error_message == "Model framing is disabled by settings."
    assert argument_map.reasoning_beats


def test_deterministic_writer_builds_distinct_argument_turns() -> None:
    writer = ScriptWriter(text_provider=None, fixture_mode=False)
    request = _podcast_request(
        job_id="job123",
        topic="How container shipping changed global trade",
    )
    verified = _verified_research()
    outline = OutlineGenerator().create_outline(request, _argument_map(), verified)

    script, diagnostic = writer.draft_with_diagnostic(request, _argument_map(), outline, verified)

    assert diagnostic.source == "fallback"
    assert len(script.turns) >= 8
    assert repeated_turn_count(script.turns) == 0
    assert unique_turn_ratio(script.turns) >= 0.95
    assert challenge_rebuttal_pairs(script.turns) >= 1
    assert generic_analogy_turns(script.turns) == 0
    assert {turn.speaker for turn in script.turns} == {"host_a", "host_b"}
    assert any(turn.debate_move == "stakes" for turn in script.turns)
    assert any(turn.debate_move == "reversal" for turn in script.turns)


def test_model_writer_prompt_includes_argument_map_placeholder_inputs() -> None:
    provider = _CapturingTextProvider()
    writer = ScriptWriter(text_provider=provider, fixture_mode=False)
    request = _podcast_request(
        job_id="job456",
        topic="Is Pluto a planet or not?",
    )
    verified = VerifiedResearch(
        claims=[
            EvidenceClaim(
                claim_id="claim_01",
                claim_text=(
                    "The IAU definition requires a planet to clear its orbital neighborhood."
                ),
                subtopic="Definition",
                supporting_source_ids=["src_wiki_01"],
                confidence=0.9,
                contradictions=[],
                status="supported",
                support_reason="Wikipedia support.",
            ),
            EvidenceClaim(
                claim_id="claim_02",
                claim_text=(
                    "Pluto remains geologically complex, which is why many "
                    "people feel the demotion is unsatisfying."
                ),
                subtopic="Counterargument",
                supporting_source_ids=["src_yt_01"],
                confidence=0.85,
                contradictions=[],
                status="supported",
                support_reason="YouTube support.",
            ),
        ],
        research_brief=("Pluto became a classification fight, not just an astronomy trivia fact."),
        subtopic_syntheses={
            "Definition": (
                "The IAU standard narrowed the category to bodies that dominate their orbital zone."
            ),
            "Counterargument": (
                "Pluto still looks planet-like to many listeners because its "
                "physical character is rich and intuitive."
            ),
        },
        warnings=[],
    )
    argument_map = EpisodeArgumentMap(
        central_question=(
            "Was Pluto demoted because the science improved, or because the "
            "category was never stable?"
        ),
        opening_hook=(
            "Pluto was not just kicked out of a club; it exposed a fight "
            "over what scientific categories are for."
        ),
        stakes=(
            "This matters because the Pluto decision reveals how scientific "
            "rules trade off intuition against precision."
        ),
        core_thesis=(
            "Pluto stopped qualifying once astronomers prioritized orbital "
            "dominance over cultural familiarity."
        ),
        counter_thesis=(
            "The counterargument is that Pluto still behaves like the kind "
            "of world people mean when they say planet."
        ),
        reasoning_beats=[
            {
                "label": "Beat 1",
                "subtopic": "Definition",
                "claim_refs": ["claim_01"],
                "evidence": (
                    "The IAU definition requires a planet to clear its orbital neighborhood."
                ),
                "challenge": (
                    "Does that rule clarify the category or simply privilege "
                    "one kind of solar-system power?"
                ),
                "implication": (
                    "The debate is really about whether definition should "
                    "follow mechanism or intuition."
                ),
            },
            {
                "label": "Beat 2",
                "subtopic": "Counterargument",
                "claim_refs": ["claim_02"],
                "evidence": (
                    "Pluto remains geologically complex, which keeps the old intuition alive."
                ),
                "challenge": (
                    "If physical complexity still feels planet-like, why "
                    "should orbital dominance get the last word?"
                ),
                "implication": (
                    "The classification dispute becomes a proxy fight over "
                    "what counts as the essence of a planet."
                ),
            },
            {
                "label": "Beat 3",
                "subtopic": "Verdict",
                "claim_refs": ["claim_01", "claim_02"],
                "evidence": (
                    "The demotion survives because the newer rule values "
                    "system structure over familiar labels."
                ),
                "challenge": (
                    "That may be cleaner science, but does it produce a "
                    "category listeners can actually believe in?"
                ),
                "implication": (
                    "Pluto lingers because the definition solved one "
                    "scientific problem while creating a public one."
                ),
            },
        ],
        misconception_or_reversal=(
            "The reversal is that the Pluto fight is less about Pluto itself "
            "and more about how taxonomy claims authority."
        ),
        unresolved_tension=(
            "The unresolved tension is whether scientific precision should "
            "overrule a category that still feels experientially true."
        ),
        closing_payoff=(
            "Pluto matters because it turns a naming dispute into a deeper "
            "argument about what science owes clarity and what it owes "
            "intuition."
        ),
    )
    outline = OutlineGenerator().create_outline(request, argument_map, verified)

    script, diagnostic = writer.draft_with_diagnostic(
        request,
        argument_map,
        outline,
        verified,
        retry_feedback=["Host B is not landing enough evidence-led rebuttals."],
    )

    assert diagnostic.source == "model"
    assert "Argument map:" in provider.prompt
    assert "central_question=" in provider.prompt
    assert "counter_thesis=" in provider.prompt
    assert "Retry feedback from the evaluator:" in provider.prompt
    assert script.turns[0].debate_move == "hook"
    assert script.turns[0].source_refs == ["src_wiki_01"]


def test_evaluator_rejects_flat_summary_script() -> None:
    evaluator = OrchestratorEvaluator()
    outline = EpisodeOutline(
        segments=[
            OutlineSegment(
                name="Hook",
                summary="Containerization reduced shipping costs.",
                estimated_minutes=1.0,
                claim_refs=["claim_01"],
            )
        ],
        estimated_minutes_total=1.0,
        hook="Containerization reduced shipping costs.",
        surprise_moment="Ports changed too.",
        wrap_up="Trade changed.",
    )
    script = ScriptDocument(
        title="Container shipping",
        outline=outline,
        turns=[
            ScriptTurn(
                turn_id=1,
                speaker="host_a",
                role="challenger",
                emotion="probing",
                text="Containerization reduced shipping costs.",
                estimated_seconds=6.0,
                source_refs=["src_01"],
            ),
            ScriptTurn(
                turn_id=2,
                speaker="host_b",
                role="litigator",
                emotion="authoritative",
                text="Ports changed too.",
                estimated_seconds=5.0,
                source_refs=["src_02"],
            ),
            ScriptTurn(
                turn_id=3,
                speaker="host_a",
                role="challenger",
                emotion="probing",
                text="Trade changed a lot.",
                estimated_seconds=5.0,
                source_refs=["src_03"],
            ),
            ScriptTurn(
                turn_id=4,
                speaker="host_b",
                role="litigator",
                emotion="authoritative",
                text="That is the story.",
                estimated_seconds=4.0,
                source_refs=["src_04"],
            ),
        ],
        estimated_minutes_total=3.5,
        warnings=[],
    )

    evaluation = evaluator.evaluate_script(script, _verified_research())

    assert evaluation.pass_ is False
    assert any(
        "debate" in claim.lower() or "reasoning" in claim.lower()
        for claim in evaluation.weak_claims
    )


def test_quality_and_fast_chatterbox_providers_expose_certified_personas(tmp_path) -> None:
    settings = Settings(
        app_env="test",
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "autocast.db",
        preview_dir=tmp_path / "data" / "previews",
        enable_fixture_mode=True,
    )

    runtime = build_runtime(settings)
    quality_provider = ChatterboxMLXProvider(
        settings,
        runtime.persona_repository,
        render_mode="quality",
    )
    fast_provider = ChatterboxMLXProvider(
        settings,
        runtime.persona_repository,
        render_mode="fast",
    )
    library = runtime.voice_library
    host_a = library.resolve_for_provider("fixture_host_a", quality_provider.provider_name)
    host_b = library.resolve_for_provider("fixture_host_b", quality_provider.provider_name)
    fast_host_a = library.resolve_for_provider("fixture_host_a", fast_provider.provider_name)
    fast_host_b = library.resolve_for_provider("fixture_host_b", fast_provider.provider_name)

    assert host_a.provider_voice_id == "fixture_host_a"
    assert host_b.provider_voice_id == "fixture_host_b"
    assert fast_host_a.provider_voice_id == "fixture_host_a"
    assert fast_host_b.provider_voice_id == "fixture_host_b"
    assert {"fixture_host_a", "fixture_host_b"} <= {
        voice.voice_id for voice in quality_provider.list_voice_options()
    }
    assert {"fixture_host_a", "fixture_host_b"} <= {
        voice.voice_id for voice in fast_provider.list_voice_options()
    }


def test_dialogue_editor_bounds_overlap_to_heated_turns() -> None:
    script = ScriptDocument(
        title="Pluto",
        outline=OutlineGenerator().create_outline(
            _podcast_request(job_id="job999", topic="Is Pluto a planet or not?"),
            _argument_map(),
            _verified_research(),
        ),
        turns=[
            ScriptTurn(
                turn_id=1,
                speaker="host_a",
                role="challenger",
                emotion="probing",
                debate_move="hook",
                text="Pluto exposed a fight over what a planet is for.",
                estimated_seconds=4.0,
                source_refs=["src_01"],
            ),
            ScriptTurn(
                turn_id=2,
                speaker="host_b",
                role="litigator",
                emotion="authoritative",
                debate_move="thesis",
                text="The stricter rule separated dominant worlds from shared orbital bodies.",
                estimated_seconds=5.0,
                source_refs=["src_02"],
            ),
            ScriptTurn(
                turn_id=3,
                speaker="host_a",
                role="challenger",
                emotion="incisive",
                debate_move="challenge",
                text=(
                    "But that still leaves the public asking whether the rule solved the right "
                    "problem."
                ),
                estimated_seconds=5.0,
                source_refs=["src_03"],
            ),
            ScriptTurn(
                turn_id=4,
                speaker="host_b",
                role="litigator",
                emotion="measured",
                debate_move="rebuttal",
                text="It solved the scientific problem, even if it sharpened the cultural one.",
                estimated_seconds=5.0,
                source_refs=["src_04"],
            ),
            ScriptTurn(
                turn_id=5,
                speaker="host_a",
                role="challenger",
                emotion="urgent",
                debate_move="reversal",
                text="And that reversal is exactly why Pluto still will not leave the dock.",
                estimated_seconds=5.0,
                source_refs=["src_05"],
            ),
        ],
        estimated_minutes_total=5.8,
        warnings=[],
    )

    editor = DialogueEditor(text_provider=None, fixture_mode=False)
    polished = editor._deterministic_polish(
        _podcast_request(job_id="job999", topic="Is Pluto a planet or not?"),
        script,
    )

    assert overlap_turn_count(polished.turns) <= 2
    assert max(turn.overlap_with_previous_ms for turn in polished.turns) <= 180
