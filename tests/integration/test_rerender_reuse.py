from __future__ import annotations

from pathlib import Path

from app.schemas.request import CreatePodcastJob
from app.schemas.script import ScriptDocument
from app.services.script.duration import estimate_turn_seconds


def test_rerender_reuses_unchanged_audio(runtime):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )
    manifest = runtime.run_job_sync(request)
    before_segments = runtime.repository.get_audio_segments(request.job_id)
    script_path = Path(manifest.script_json_path)
    script = ScriptDocument.model_validate_json(script_path.read_text(encoding="utf-8"))
    updated_turns = script.turns.copy()
    updated_turn = updated_turns[0].model_copy()
    updated_turn.text = updated_turn.text + " Seriously."
    updated_turn.estimated_seconds = estimate_turn_seconds(
        updated_turn.text,
        speaking_rate=updated_turn.speaking_rate,
        pause_before_ms=updated_turn.pause_before_ms,
        pause_after_ms=updated_turn.pause_after_ms,
    )
    updated_turns[0] = updated_turn

    runtime.pipeline.rerender(request, turns=updated_turns)
    after_segments = runtime.repository.get_audio_segments(request.job_id)
    before_paths = {segment.turn_id: segment.wav_path for segment in before_segments}
    after_paths = {segment.turn_id: segment.wav_path for segment in after_segments}
    reused = sum(1 for turn_id, path in before_paths.items() if after_paths.get(turn_id) == path)
    assert reused >= len(before_segments) - 1
    assert before_paths[1] != after_paths[1]
