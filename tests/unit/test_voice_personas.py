from __future__ import annotations

import pytest

from app.core.runtime import build_runtime
from app.core.settings import Settings
from app.schemas.request import CreatePodcastJob, PodcastRequest
from app.schemas.research import EvidenceClaim, VerifiedResearch
from app.schemas.script import ScriptTurn
from app.services.llm.prompt_compaction import compact_verified_research_for_framing
from app.services.tts.base import build_turn_cache_key


def test_fixture_persona_catalog_is_seeded_and_certified(test_settings) -> None:
    runtime = build_runtime(test_settings)

    personas = runtime.voice_library.list_personas()
    persona_ids = {persona.persona_id for persona in personas}

    assert {"fixture_host_a", "fixture_host_b"} <= persona_ids
    assert runtime.voice_library.certified_persona_count() >= 2
    assert all(
        persona.certification_status == "certified"
        for persona in personas
        if persona.persona_id in {"fixture_host_a", "fixture_host_b"}
    )


def test_create_request_defaults_to_certified_pair(test_settings) -> None:
    runtime = build_runtime(test_settings)

    request = runtime.create_job_request(CreatePodcastJob(topic="Is Pluto a planet or not?"))

    assert request.host_a_persona_id == runtime.voice_library.default_pair().host_a_persona_id
    assert request.host_b_persona_id == runtime.voice_library.default_pair().host_b_persona_id


def test_duplicate_persona_selection_is_rejected() -> None:
    with pytest.raises(ValueError):
        PodcastRequest(
            job_id="job123",
            topic="Is Pluto a planet or not?",
            host_a_persona_id="fixture_host_a",
            host_b_persona_id="fixture_host_a",
        )


def test_persona_resolution_uses_logical_persona_ids(test_settings) -> None:
    runtime = build_runtime(test_settings)
    library = runtime.voice_library

    quality = library.resolve_for_provider("fixture_host_a", "chatterbox_mlx_final")
    fast = library.resolve_for_provider("fixture_host_b", "chatterbox_mlx_preview")
    fixture = library.resolve_for_provider("fixture_host_a", "fixture_tts")

    assert quality.provider_voice_id == "fixture_host_a"
    assert quality.approximate is False
    assert fast.provider_voice_id == "fixture_host_b"
    assert fast.approximate is False
    assert fixture.provider_voice_id == "fixture_host_a"


def test_turn_cache_key_changes_with_profile_version() -> None:
    turn = ScriptTurn(
        turn_id=1,
        speaker="host_a",
        role="challenger",
        emotion="probing",
        text="Definitions become political when power is involved.",
        estimated_seconds=4.2,
        source_refs=["src_01"],
    )

    first = build_turn_cache_key(
        "chatterbox_mlx_final",
        "model",
        "fixture_host_a",
        turn,
        persona_id="fixture_host_a",
        certified_profile_version=1,
    )
    second = build_turn_cache_key(
        "chatterbox_mlx_final",
        "model",
        "fixture_host_a",
        turn,
        persona_id="fixture_host_a",
        certified_profile_version=2,
    )

    assert first != second


def test_live_runtime_uses_single_generation_worker(tmp_path) -> None:
    settings = Settings(
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "autocast.db",
        preview_dir=tmp_path / "data" / "previews",
        enable_fixture_mode=False,
    )

    runtime = build_runtime(settings)

    assert runtime.runner.executor._max_workers == 1


def test_fixture_runtime_keeps_two_workers_for_fast_test_feedback(tmp_path) -> None:
    settings = Settings(
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "autocast.db",
        preview_dir=tmp_path / "data" / "previews",
        enable_fixture_mode=True,
    )

    runtime = build_runtime(settings)

    assert runtime.runner.executor._max_workers == 2


def test_framing_compaction_limits_claim_volume() -> None:
    verified = VerifiedResearch(
        claims=[
            EvidenceClaim(
                claim_id=f"cl_{index}",
                claim_text=f"Claim {index} explains a structural shift in the topic.",
                subtopic=f"Subtopic {index}",
                supporting_source_ids=[f"src_{index}"],
                confidence=0.8,
                contradictions=[],
                status="supported",
                support_reason=f"Support reason {index} with enough detail to compact.",
            )
            for index in range(1, 7)
        ],
        research_brief="brief",
        subtopic_syntheses={f"Subtopic {index}": f"Summary {index}" for index in range(1, 7)},
        warnings=[],
    )

    compacted = compact_verified_research_for_framing(verified)

    assert compacted.count("- cl_") <= 4
