from __future__ import annotations

from app.schemas.audio import AudioSegment
from app.schemas.script import ScriptTurn


def format_srt_timestamp(seconds: float) -> str:
    total_ms = int(seconds * 1000)
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_srt(turns: list[ScriptTurn], segments: list[AudioSegment]) -> str:
    segment_lookup = {segment.turn_id: segment for segment in segments}
    current = 0.0
    previous_end = 0.0
    blocks: list[str] = []
    for index, turn in enumerate(turns, start=1):
        current += turn.pause_before_ms / 1000.0
        segment = segment_lookup[turn.turn_id]
        overlap = min(max(turn.overlap_with_previous_ms, 0) / 1000.0, 0.35)
        start = max(previous_end, current - overlap)
        end = start + segment.duration_seconds
        blocks.append(
            "\n".join(
                [
                    str(index),
                    f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}",
                    turn.text,
                ]
            )
        )
        previous_end = end
        current = max(current, end) + (turn.pause_after_ms / 1000.0)
    return "\n\n".join(blocks) + "\n"
