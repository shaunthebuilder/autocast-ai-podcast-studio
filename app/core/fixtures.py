from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

FIXTURE_FILE = Path("tests/fixtures/topics.json")
FRESHNESS_DATE_FIELDS = frozenset({"last_updated_at", "published_at", "upload_date"})


@lru_cache(maxsize=1)
def load_fixture_topics() -> dict[str, Any]:
    with FIXTURE_FILE.open("r", encoding="utf-8") as handle:
        fixtures = json.load(handle)
    return _rebase_freshness_sensitive_fixture_dates(fixtures)


def get_fixture_topic(topic: str) -> dict[str, Any] | None:
    normalized = topic.strip().lower()
    fixtures = load_fixture_topics()
    for fixture in fixtures.values():
        if fixture["topic"].strip().lower() == normalized:
            return fixture
    return None


def _rebase_freshness_sensitive_fixture_dates(fixtures: dict[str, Any]) -> dict[str, Any]:
    rebased = deepcopy(fixtures)
    anchor = datetime.now(UTC) - timedelta(days=1)
    for fixture in rebased.values():
        if not isinstance(fixture, dict):
            continue
        if fixture.get("freshness_policy") != "freshness-sensitive":
            continue
        timestamps = _collect_fixture_timestamps(fixture)
        if not timestamps:
            continue
        delta = anchor - max(timestamps)
        _shift_fixture_dates(fixture, delta)
    return rebased


def _collect_fixture_timestamps(node: Any) -> list[datetime]:
    timestamps: list[datetime] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in FRESHNESS_DATE_FIELDS:
                parsed = _parse_fixture_datetime(value)
                if parsed is not None:
                    timestamps.append(parsed)
                continue
            timestamps.extend(_collect_fixture_timestamps(value))
    elif isinstance(node, list):
        for item in node:
            timestamps.extend(_collect_fixture_timestamps(item))
    return timestamps


def _shift_fixture_dates(node: Any, delta: timedelta) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in FRESHNESS_DATE_FIELDS:
                shifted = _shift_fixture_datetime(value, delta)
                if shifted is not None:
                    node[key] = shifted
                continue
            _shift_fixture_dates(value, delta)
    elif isinstance(node, list):
        for item in node:
            _shift_fixture_dates(item, delta)


def _shift_fixture_datetime(value: Any, delta: timedelta) -> str | None:
    parsed = _parse_fixture_datetime(value)
    if parsed is None:
        return None
    shifted = parsed + delta
    if isinstance(value, str) and len(value.strip()) == 10:
        return shifted.date().isoformat()
    return shifted.isoformat(timespec="seconds")


def _parse_fixture_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        raw = f"{raw}T00:00:00+00:00"
    else:
        raw = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
