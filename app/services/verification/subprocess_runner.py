from __future__ import annotations

import os
import signal
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from app.schemas.verification import SubprocessAttemptReport

_CRASH_EXIT_CODES = {134, 139, -6, -11}


@dataclass(frozen=True)
class SubprocessSpec:
    command: list[str]
    cwd: Path
    env: dict[str, str]
    timeout_seconds: int


def classify_subprocess_result(
    returncode: int | None,
    *,
    timed_out: bool,
) -> str:
    if timed_out:
        return "timeout"
    if returncode == 0:
        return "success"
    if returncode in _CRASH_EXIT_CODES or (returncode is not None and returncode < 0):
        return "crash"
    return "failure"


def run_subprocess_with_retry(
    spec: SubprocessSpec,
    *,
    retry_count: int,
    on_retry: Callable[[SubprocessAttemptReport], object] | None = None,
) -> list[SubprocessAttemptReport]:
    attempts: list[SubprocessAttemptReport] = []
    total_attempts = max(1, retry_count + 1)
    for attempt in range(1, total_attempts + 1):
        started = perf_counter()
        process = subprocess.Popen(
            spec.command,
            cwd=spec.cwd,
            env=spec.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        timed_out = False
        stdout = ""
        stderr = ""
        returncode: int | None = None
        try:
            stdout, stderr = process.communicate(timeout=spec.timeout_seconds)
            returncode = process.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_process_group(process.pid)
            stdout, stderr = process.communicate()
            returncode = process.returncode
        status = classify_subprocess_result(returncode, timed_out=timed_out)
        attempts.append(
            SubprocessAttemptReport(
                attempt=attempt,
                status=status,  # type: ignore[arg-type]
                returncode=returncode,
                duration_seconds=round(perf_counter() - started, 3),
                stdout=stdout[-8000:],
                stderr=stderr[-8000:],
            )
        )
        if status == "success":
            break
        if attempt < total_attempts and on_retry is not None:
            on_retry(attempts[-1])
    return attempts


def _kill_process_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        return
