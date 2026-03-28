from __future__ import annotations

import json
import shutil
import subprocess
import sys
import uuid
import wave
from pathlib import Path

import numpy as np

from app.core.settings import Settings


class IngestError(Exception):
    pass


def _run(cmd: list[str]) -> None:
    try:
        process = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise IngestError(
            f"Executable not found: {cmd[0]}. Ensure required tools are installed and available."
        ) from exc
    if process.returncode != 0:
        raise IngestError(f"Command failed: {' '.join(cmd)}\n{process.stderr}")


def _resolve_yt_dlp_cmd() -> list[str]:
    from shutil import which

    binary = which("yt-dlp")
    if binary:
        return [binary]
    script = Path(sys.executable).parent / "yt-dlp"
    if script.exists():
        return [str(script)]
    return [sys.executable, "-m", "yt_dlp"]


def probe_duration(path: Path) -> float:
    process = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        raise IngestError(f"ffprobe failed: {process.stderr}")
    payload = json.loads(process.stdout)
    return float(payload["format"]["duration"])


def save_upload_tmp(settings: Settings, file_bytes: bytes, suffix: str) -> Path:
    scratch_dir = settings.data_dir / "persona_jobs"
    scratch_dir.mkdir(parents=True, exist_ok=True)
    path = scratch_dir / f"upload_{uuid.uuid4().hex}{suffix}"
    path.write_bytes(file_bytes)
    return path


def download_youtube_audio(settings: Settings, url: str) -> Path:
    scratch_dir = settings.data_dir / "persona_jobs"
    scratch_dir.mkdir(parents=True, exist_ok=True)
    out_base = scratch_dir / f"yt_{uuid.uuid4().hex}"
    _run(
        [
            *_resolve_yt_dlp_cmd(),
            "-x",
            "--audio-format",
            "wav",
            "-o",
            f"{out_base}.%(ext)s",
            url,
        ]
    )
    matches = list(scratch_dir.glob(f"{out_base.name}.*"))
    if not matches:
        raise IngestError("Could not locate downloaded YouTube audio.")
    return matches[0]


def normalize_and_trim(settings: Settings, input_path: Path, output_path: Path) -> float:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-ac",
            "1",
            "-ar",
            str(settings.persona_audio_sample_rate),
            "-t",
            str(settings.persona_max_train_seconds),
            str(output_path),
        ]
    )
    duration = probe_duration(output_path)
    if duration < settings.persona_min_train_seconds:
        raise IngestError(
            f"Audio too short ({duration:.2f}s). Minimum is {settings.persona_min_train_seconds}s."
        )
    return min(duration, float(settings.persona_max_train_seconds))


def cleanup_tmp(path: Path | None) -> None:
    if path is None:
        return
    try:
        if path.exists():
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                shutil.rmtree(path)
    except OSError:
        pass


def ensure_fixture_reference_audio(
    path: Path,
    *,
    sample_rate: int,
    seconds: float,
    frequency: float,
) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_count = max(1, int(sample_rate * seconds))
    samples = np.arange(sample_count, dtype=np.float32)
    audio = 0.15 * np.sin((2 * np.pi * frequency * samples) / sample_rate)
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())
