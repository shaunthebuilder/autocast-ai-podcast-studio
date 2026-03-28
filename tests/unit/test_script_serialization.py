from __future__ import annotations

from app.schemas.script import EpisodeOutline, OutlineSegment, ScriptDocument, ScriptTurn
from app.services.script.writer import render_script_markdown


def test_script_markdown_serialization():
    outline = EpisodeOutline(
        segments=[
            OutlineSegment(
                name="Hook",
                summary="A standardized box transformed logistics.",
                estimated_minutes=0.5,
                claim_refs=["claim_01"],
            )
        ],
        estimated_minutes_total=0.5,
        hook="A standardized box transformed logistics.",
        surprise_moment="The boring standard mattered most.",
        wrap_up="That box changed trade.",
    )
    script = ScriptDocument(
        title="How container shipping changed global trade",
        outline=outline,
        turns=[
            ScriptTurn(
                turn_id=1,
                speaker="host_a",
                role="curious",
                emotion="curious",
                pause_before_ms=100,
                pause_after_ms=200,
                speaking_rate=1.0,
                text="Wait, the box is the whole story?",
                estimated_seconds=3.8,
                source_refs=["src_wiki_01", "src_yt_01"],
            )
        ],
        estimated_minutes_total=0.06,
    )
    markdown = render_script_markdown(script)
    assert "# How container shipping changed global trade" in markdown
    assert "**host_a**" in markdown
    assert "src_wiki_01" in markdown
