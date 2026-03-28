from __future__ import annotations

from typing import Any


def normalize_search_result(raw: dict[str, Any]) -> dict[str, Any]:
    chapters = raw.get("chapters") or []
    if chapters and isinstance(chapters[0], str):
        chapter_titles = [str(chapter) for chapter in chapters if chapter]
    else:
        chapter_titles = [chapter.get("title", "") for chapter in chapters if chapter.get("title")]
    channel = raw.get("channel") or raw.get("channel_name") or ""
    return {
        "video_id": raw.get("id") or raw.get("video_id"),
        "url": raw.get("webpage_url") or raw.get("url"),
        "title": raw.get("title", ""),
        "channel_name": channel,
        "channel_id": raw.get("channel_id") or channel.lower().replace(" ", "_"),
        "upload_date": raw.get("upload_date"),
        "duration_seconds": int(raw.get("duration") or raw.get("duration_seconds") or 0),
        "description": raw.get("description", ""),
        "chapters": chapter_titles or raw.get("chapters", []),
        "transcript_quality": raw.get("transcript_quality"),
        "transcript_segments": raw.get("transcript_segments", []),
    }
