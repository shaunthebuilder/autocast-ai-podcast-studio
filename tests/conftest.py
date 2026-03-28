from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.runtime import Runtime, build_runtime
from app.core.settings import Settings


@pytest.fixture()
def fixture_topics() -> dict[str, object]:
    path = Path("tests/fixtures/topics.json")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "autocast.db",
        preview_dir=tmp_path / "data" / "previews",
        enable_fixture_mode=True,
        log_level="DEBUG",
    )


@pytest.fixture()
def runtime(test_settings: Settings) -> Runtime:
    return build_runtime(test_settings)
