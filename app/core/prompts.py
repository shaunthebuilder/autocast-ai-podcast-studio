from __future__ import annotations

from pathlib import Path

PROMPTS_DIR = Path("app/prompts")


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / name).read_text(encoding="utf-8")
