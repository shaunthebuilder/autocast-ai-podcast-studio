from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np

from app.schemas.audio import AudioSegment
from app.schemas.script import ScriptTurn
from app.services.tts.base import save_audio_array


class AudioStitcher:
    def stitch(
        self,
        turns: list[ScriptTurn],
        segments: list[AudioSegment],
        *,
        final_wav_path: Path,
        final_mp3_path: Path,
    ) -> float:
        segment_lookup = {segment.turn_id: segment for segment in segments}
        master = np.zeros(1, dtype=np.float32)
        cursor_seconds = 0.0
        for turn in turns:
            segment = segment_lookup[turn.turn_id]
            audio = _load_wav_audio(Path(segment.wav_path))
            cursor_seconds += turn.pause_before_ms / 1000.0
            overlap_seconds = min(max(turn.overlap_with_previous_ms, 0) / 1000.0, 0.35)
            start_seconds = max(0.0, cursor_seconds - overlap_seconds)
            start_sample = int(start_seconds * 24_000)
            overlap_samples = max(0, int(overlap_seconds * 24_000))
            end_sample = start_sample + len(audio)
            if end_sample > len(master):
                master = np.pad(master, (0, end_sample - len(master)))
            if overlap_samples > 0 and start_sample < len(master):
                duck_end = min(start_sample + overlap_samples, len(master))
                master[start_sample:duck_end] *= 0.72
            master[start_sample:end_sample] += audio
            cursor_seconds = max(cursor_seconds, end_sample / 24_000) + (
                turn.pause_after_ms / 1000.0
            )

        save_audio_array(master * 0.98, final_wav_path)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(final_wav_path),
                "-codec:a",
                "libmp3lame",
                "-q:a",
                "4",
                str(final_mp3_path),
            ],
            check=True,
            capture_output=True,
        )
        duration = self.probe_duration(final_mp3_path)
        final_wav_path.unlink(missing_ok=True)
        return duration

    @staticmethod
    def probe_duration(path: Path) -> float:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return round(float(result.stdout.strip()), 2)


def _load_wav_audio(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32767.0
    return audio
