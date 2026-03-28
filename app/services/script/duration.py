from __future__ import annotations

from app.schemas.script import ScriptTurn

WORDS_PER_MINUTE = 110


def estimate_turn_seconds(
    text: str,
    *,
    speaking_rate: float = 1.0,
    pause_before_ms: int = 0,
    pause_after_ms: int = 0,
) -> float:
    words = max(len(text.split()), 1)
    speech_seconds = (words / WORDS_PER_MINUTE) * 60.0
    adjusted = speech_seconds / max(speaking_rate, 0.75)
    pauses = (pause_before_ms + pause_after_ms) / 1000.0
    return round(adjusted + pauses, 2)


def estimate_script_minutes(turns: list[ScriptTurn]) -> float:
    return round(sum(turn.estimated_seconds for turn in turns) / 60.0, 2)
