from __future__ import annotations

from pathlib import Path

from app.schemas.audio import AudioSegment
from app.schemas.script import ScriptTurn
from app.services.script.duration import estimate_script_minutes, estimate_turn_seconds
from app.services.tts.base import build_turn_cache_key, save_audio_array, synthesize_sine_wave
from app.services.tts.stitcher import AudioStitcher
from app.services.tts.subtitles import build_srt


def test_duration_estimator_accounts_for_pauses():
    seconds = estimate_turn_seconds(
        "Containerization reduced loading time dramatically.",
        speaking_rate=1.0,
        pause_before_ms=150,
        pause_after_ms=250,
    )
    assert seconds > 1.0


def test_script_minutes_roll_up():
    turns = [
        ScriptTurn(
            turn_id=1,
            speaker="host_a",
            role="curious",
            emotion="curious",
            pause_before_ms=100,
            pause_after_ms=200,
            speaking_rate=1.0,
            text="Wait, really?",
            estimated_seconds=3.0,
            source_refs=["src_01"],
        ),
        ScriptTurn(
            turn_id=2,
            speaker="host_b",
            role="explainer",
            emotion="grounded",
            pause_before_ms=80,
            pause_after_ms=280,
            speaking_rate=1.0,
            text="Yes, standardization changed the cost structure.",
            estimated_seconds=5.0,
            source_refs=["src_01", "src_02"],
        ),
    ]
    assert estimate_script_minutes(turns) == 0.13


def test_cache_key_changes_when_text_changes():
    turn = ScriptTurn(
        turn_id=1,
        speaker="host_a",
        role="curious",
        emotion="curious",
        pause_before_ms=100,
        pause_after_ms=200,
        speaking_rate=1.0,
        text="Wait, really?",
        estimated_seconds=3.0,
        source_refs=["src_01"],
    )
    original = build_turn_cache_key("fixture_tts", "fixture", "host_a_fixture", turn)
    updated = turn.model_copy(update={"text": "Wait, really. The box did that?"})
    changed = build_turn_cache_key("fixture_tts", "fixture", "host_a_fixture", updated)
    assert original != changed


def test_stitcher_supports_brief_overlap_and_srt_stays_sequential(tmp_path: Path):
    first_path = tmp_path / "seg1.wav"
    second_path = tmp_path / "seg2.wav"
    save_audio_array(synthesize_sine_wave(duration_seconds=0.8, frequency=180), first_path)
    save_audio_array(synthesize_sine_wave(duration_seconds=0.8, frequency=260), second_path)
    turns = [
        ScriptTurn(
            turn_id=1,
            speaker="host_b",
            role="litigator",
            emotion="authoritative",
            pause_before_ms=100,
            pause_after_ms=200,
            speaking_rate=1.0,
            debate_move="thesis",
            text="Pluto forced astronomy to choose a sharper definition.",
            estimated_seconds=1.1,
            source_refs=["src_01"],
        ),
        ScriptTurn(
            turn_id=2,
            speaker="host_a",
            role="challenger",
            emotion="urgent",
            pause_before_ms=0,
            pause_after_ms=200,
            speaking_rate=1.0,
            debate_move="challenge",
            overlap_with_previous_ms=180,
            text="And that choice is exactly why the argument still feels unsettled.",
            estimated_seconds=1.1,
            source_refs=["src_02"],
        ),
    ]
    segments = [
        AudioSegment(
            segment_id="seg_001",
            turn_id=1,
            speaker="host_b",
            voice_id="host_b_fixture",
            wav_path=str(first_path),
            duration_seconds=0.8,
            cache_key="cache1",
        ),
        AudioSegment(
            segment_id="seg_002",
            turn_id=2,
            speaker="host_a",
            voice_id="host_a_fixture",
            wav_path=str(second_path),
            duration_seconds=0.8,
            cache_key="cache2",
        ),
    ]

    final_wav = tmp_path / "final.wav"
    final_mp3 = tmp_path / "final.mp3"
    duration = AudioStitcher().stitch(
        turns,
        segments,
        final_wav_path=final_wav,
        final_mp3_path=final_mp3,
    )
    srt = build_srt(turns, segments)

    assert final_mp3.exists()
    assert not final_wav.exists()
    assert duration > 1.0
    assert "00:00:00,100 --> 00:00:00,900" in srt
    assert "00:00:00,900 -->" in srt or "00:00:00,920 -->" in srt
