from __future__ import annotations

import re
from pathlib import Path


def slugify_topic(topic: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")
    if not cleaned:
        return "podcast"
    parts = [part for part in cleaned.split("-") if part]
    return "-".join(parts[:12])


def contextual_artifact_basename(topic: str, job_id: str) -> str:
    return f"{slugify_topic(topic)}__{job_id}"


def topic_from_request_path(request_path: Path) -> str | None:
    if not request_path.exists():
        return None
    try:
        text = request_path.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r'"topic"\s*:\s*"([^"]+)"', text)
    if match is None:
        return None
    return match.group(1)
