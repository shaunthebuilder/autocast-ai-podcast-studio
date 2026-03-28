from __future__ import annotations

import math
import wave
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

import numpy as np

from app.core.hashing import stable_hash
from app.schemas.audio import AudioSegment, ProviderHealth, VoiceInfo
from app.schemas.script import ScriptTurn

SAMPLE_RATE = 24_000


class TTSProvider(Protocol):
    provider_name: str
    model_name: str

    def list_voice_options(self) -> list[VoiceInfo]: ...

    def synthesize_turn(
        self,
        turn: ScriptTurn,
        voice_id: str,
        out_path: Path,
        *,
        voice_prompt: str | None = None,
        persona_id: str | None = None,
        certified_profile_version: int | None = None,
    ) -> AudioSegment: ...

    def healthcheck(self) -> ProviderHealth: ...


def build_turn_cache_key(
    provider_name: str,
    model_name: str,
    voice_id: str,
    turn: ScriptTurn,
    *,
    persona_id: str | None = None,
    certified_profile_version: int | None = None,
) -> str:
    return stable_hash(
        {
            "provider": provider_name,
            "model": model_name,
            "voice_id": voice_id,
            "persona_id": persona_id or "",
            "certified_profile_version": certified_profile_version or 0,
            "turn_id": turn.turn_id,
            "speaker": turn.speaker,
            "emotion": turn.emotion,
            "speaking_rate": turn.speaking_rate,
            "pause_before_ms": turn.pause_before_ms,
            "pause_after_ms": turn.pause_after_ms,
            "text": turn.text,
        }
    )


def save_audio_array(audio: np.ndarray, out_path: Path, sample_rate: int = SAMPLE_RATE) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767).astype(np.int16)
    with wave.open(str(out_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())


def extract_generation_audio(result: object) -> tuple[np.ndarray, int]:
    outputs: list[object]
    if hasattr(result, "audio"):
        outputs = [result]
    elif isinstance(result, list):
        outputs = result
    elif isinstance(result, Iterable):
        outputs = list(result)
    else:
        raise RuntimeError("TTS generation returned an unsupported result object.")

    if not outputs:
        raise RuntimeError("TTS generation returned no audio.")

    sample_rate = int(getattr(outputs[-1], "sample_rate", SAMPLE_RATE))
    audio_parts = [np.asarray(output.audio) for output in outputs if hasattr(output, "audio")]
    if not audio_parts:
        raise RuntimeError("TTS generation did not include an audio payload.")
    if len(audio_parts) == 1:
        return audio_parts[0], sample_rate
    return np.concatenate(audio_parts), sample_rate


def synthesize_sine_wave(
    *,
    duration_seconds: float,
    frequency: float,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    sample_count = max(1, int(duration_seconds * sample_rate))
    samples = np.arange(sample_count)
    return 0.15 * np.sin((2 * math.pi * frequency * samples) / sample_rate)


class FixtureTTSProvider:
    provider_name = "fixture_tts"
    model_name = "fixture_sine"

    def list_voice_options(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                voice_id="host_a_fixture",
                label="Fixture Host A",
                gender="male",
                provider=self.provider_name,
                description="Synthetic male fixture voice.",
            ),
            VoiceInfo(
                voice_id="host_b_fixture",
                label="Fixture Host B",
                gender="female",
                provider=self.provider_name,
                description="Synthetic female fixture voice.",
            ),
        ]

    def synthesize_turn(
        self,
        turn: ScriptTurn,
        voice_id: str,
        out_path: Path,
        *,
        voice_prompt: str | None = None,
        persona_id: str | None = None,
        certified_profile_version: int | None = None,
    ) -> AudioSegment:
        duration_seconds = max(
            turn.estimated_seconds - ((turn.pause_before_ms + turn.pause_after_ms) / 1000.0),
            0.8,
        )
        fingerprint = persona_id or voice_id
        frequency = 160.0 + (sum(ord(char) for char in fingerprint) % 120)
        audio = synthesize_sine_wave(duration_seconds=duration_seconds, frequency=frequency)
        save_audio_array(audio, out_path)
        cache_key = build_turn_cache_key(
            self.provider_name,
            self.model_name,
            voice_id,
            turn,
            persona_id=persona_id,
            certified_profile_version=certified_profile_version,
        )
        return AudioSegment(
            segment_id=f"seg_{turn.turn_id:03d}",
            turn_id=turn.turn_id,
            speaker=turn.speaker,
            voice_id=persona_id or voice_id,
            wav_path=str(out_path),
            duration_seconds=round(duration_seconds, 2),
            cache_key=cache_key,
        )

    def healthcheck(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name, available=True, detail="Fixture audio provider active."
        )
