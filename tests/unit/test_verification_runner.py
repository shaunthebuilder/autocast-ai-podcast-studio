from __future__ import annotations

import os
import sys
from pathlib import Path

from app.services.verification.subprocess_runner import (
    SubprocessSpec,
    classify_subprocess_result,
    run_subprocess_with_retry,
)


def test_classify_subprocess_result_variants() -> None:
    assert classify_subprocess_result(0, timed_out=False) == "success"
    assert classify_subprocess_result(134, timed_out=False) == "crash"
    assert classify_subprocess_result(-11, timed_out=False) == "crash"
    assert classify_subprocess_result(1, timed_out=False) == "failure"
    assert classify_subprocess_result(None, timed_out=True) == "timeout"


def test_run_subprocess_with_retry_recovers_after_first_crash(tmp_path: Path) -> None:
    marker = tmp_path / "attempt.marker"
    code = (
        "from pathlib import Path; import sys; marker = Path(sys.argv[1]); "
        "exists = marker.exists(); marker.write_text('seen', encoding='utf-8'); "
        "print('retry-ok' if exists else 'first-crash'); "
        "raise SystemExit(0 if exists else 134)"
    )
    spec = SubprocessSpec(
        command=[sys.executable, "-c", code, str(marker)],
        cwd=Path.cwd(),
        env=os.environ.copy(),
        timeout_seconds=30,
    )

    attempts = run_subprocess_with_retry(spec, retry_count=1)

    assert [attempt.status for attempt in attempts] == ["crash", "success"]
    assert "retry-ok" in attempts[-1].stdout
