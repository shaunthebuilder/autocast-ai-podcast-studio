from __future__ import annotations

from typing import Any

from app.core.fixtures import get_fixture_topic
from app.core.settings import Settings
from app.services.sources.ytdlp_options import build_ytdlp_options


class YouTubeSearchClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def search(
        self, query: str, *, topic_hint: str | None = None, max_results: int | None = None
    ) -> list[dict[str, Any]]:
        limit = max_results or self.settings.youtube_max_results_per_query
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint)
            if fixture is None:
                return []
            videos = fixture["youtube_videos"][:limit]
            return [dict(video) for video in videos]
        try:
            from yt_dlp import YoutubeDL
        except ImportError as exc:
            raise RuntimeError("yt-dlp is not installed.") from exc
        opts = build_ytdlp_options(self.settings, extract_flat=True)
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        return [entry for entry in info.get("entries", []) if entry]
