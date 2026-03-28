from __future__ import annotations

from typing import Any

from app.core.settings import Settings


def build_ytdlp_options(settings: Settings, *, extract_flat: bool = False) -> dict[str, Any]:
    return {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": extract_flat,
        "noplaylist": True,
        "socket_timeout": 20,
        "retries": 1,
        "extractor_retries": 1,
        "js_runtimes": settings.ytdlp_js_runtimes,
        "remote_components": settings.ytdlp_remote_components_list,
    }
