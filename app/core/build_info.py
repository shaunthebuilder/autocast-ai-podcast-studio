from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

from app.schemas.research import (
    CURRENT_RESEARCH_CONTRACT_VERSION,
    CURRENT_STAGE_CONTRACT_VERSION,
    CURRENT_TOPIC_UNDERSTANDING_VERSION,
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def detect_app_build_id() -> str:
    configured = os.getenv("APP_BUILD_ID", "").strip()
    if configured:
        return configured
    root = _repo_root()
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if dirty:
            return f"{commit}-dirty"
        if commit:
            return commit
    except Exception:  # noqa: BLE001
        pass
    return "unknown"


@lru_cache(maxsize=1)
def runtime_fingerprint() -> dict[str, str]:
    return {
        "app_build_id": detect_app_build_id(),
        "research_contract_version": CURRENT_RESEARCH_CONTRACT_VERSION,
        "topic_understanding_contract_version": CURRENT_TOPIC_UNDERSTANDING_VERSION,
        "stage_contract_version": CURRENT_STAGE_CONTRACT_VERSION,
    }
