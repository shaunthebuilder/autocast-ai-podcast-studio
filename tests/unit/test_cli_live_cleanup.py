from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import typer

from app import main


def test_run_live_once_command_cleans_up_running_jobs_on_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cleanup_calls: list[tuple[object, str]] = []
    runtime = SimpleNamespace(settings=SimpleNamespace())
    report_path = tmp_path / "live-run-report.json"

    monkeypatch.setattr(main, "build_runtime", lambda recover_running_jobs=True: runtime)
    monkeypatch.setattr(
        main,
        "run_live_once",
        lambda runtime, topic, launch, port: (_ for _ in ()).throw(KeyboardInterrupt()),
    )
    monkeypatch.setattr(
        main,
        "cleanup_running_jobs",
        lambda settings, reason: cleanup_calls.append((settings, reason)) or 1,
    )

    with pytest.raises(typer.Exit) as excinfo:
        main.run_live_once_command(
            "How container shipping changed global trade",
            launch="ui",
            report_path=report_path,
            port=8126,
        )

    assert excinfo.value.exit_code == 1
    assert cleanup_calls == [
        (runtime.settings, "Live verification interrupted. Cleanup marked in-flight jobs failed.")
    ]
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["clean_success"] is False
    assert report["failure_reason"] == "Live verification interrupted."
