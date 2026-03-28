from __future__ import annotations

from app.schemas.research import SourceDocument


def build_source_lookup(sources: list[SourceDocument]) -> dict[str, SourceDocument]:
    return {source.source_id: source for source in sources}


def source_label(source: SourceDocument) -> str:
    if source.platform == "wikipedia":
        return f"Wikipedia: {source.title}"
    channel = source.channel_name or "Unknown channel"
    return f"YouTube: {source.title} ({channel})"
