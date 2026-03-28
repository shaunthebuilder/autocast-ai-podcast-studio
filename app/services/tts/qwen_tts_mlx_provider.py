from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any

from app.core.settings import Settings
from app.schemas.audio import AudioSegment, ProviderHealth, VoiceInfo
from app.schemas.script import ScriptTurn
from app.services.model_preload import mlx_operation_lock, release_mlx_resources
from app.services.tts.base import (
    build_turn_cache_key,
    extract_generation_audio,
    save_audio_array,
)


class QwenTTSMLXProvider:
    provider_name = "qwen3_tts_mlx"
    supported_speakers = (
        "serena",
        "vivian",
        "uncle_fu",
        "ryan",
        "aiden",
        "ono_anna",
        "sohee",
        "eric",
        "dylan",
    )

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model_name = settings.qwen_tts_model
        self._loaded: Any | None = None
        self._health: ProviderHealth | None = None
        self._lock = RLock()

    def _load(self) -> Any:
        with self._lock, mlx_operation_lock():
            if self._loaded is not None:
                return self._loaded
            try:
                from mlx_audio.tts.utils import load_model
            except ImportError as exc:
                raise RuntimeError(
                    "mlx-audio is not installed. Install it to use the Qwen3-TTS MLX provider."
                ) from exc
            self._loaded = load_model(self.model_name)
            return self._loaded

    def list_voice_options(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                voice_id=speaker,
                label=speaker.replace("_", " ").title(),
                gender="unknown",
                provider=self.provider_name,
                description=f"Qwen CustomVoice preset speaker {speaker}.",
            )
            for speaker in self.supported_speakers
        ]

    def synthesize_turn(
        self,
        turn: ScriptTurn,
        voice_id: str,
        out_path: Path,
        *,
        voice_prompt: str | None = None,
        persona_id: str | None = None,
    ) -> AudioSegment:
        with self._lock, mlx_operation_lock():
            model = self._load()
            result = model.generate(
                text=turn.text,
                voice=voice_id,
                instruct=voice_prompt or self._build_instruct(turn, voice_id),
                speed=turn.speaking_rate,
                lang_code="en",
                temperature=0.6,
                top_p=0.9,
                verbose=False,
            )
            audio, sample_rate = extract_generation_audio(result)
            save_audio_array(audio, out_path, sample_rate=sample_rate)
            cache_key = build_turn_cache_key(
                self.provider_name,
                self.model_name,
                voice_id,
                turn,
                persona_id=persona_id,
            )
            return AudioSegment(
                segment_id=f"seg_{turn.turn_id:03d}",
                turn_id=turn.turn_id,
                speaker=turn.speaker,
                voice_id=voice_id,
                wav_path=str(out_path),
                duration_seconds=round(len(audio) / sample_rate, 2),
                cache_key=cache_key,
            )

    def healthcheck(self) -> ProviderHealth:
        with self._lock, mlx_operation_lock():
            if self._health is not None:
                return self._health
            try:
                model = self._load()
                result = model.generate(
                    text="Readiness probe.",
                    voice=self.settings.qwen_host_a_speaker,
                    instruct=self._build_probe_instruct(),
                    lang_code="en",
                    speed=1.0,
                    temperature=0.6,
                    top_p=0.9,
                    verbose=False,
                )
                extract_generation_audio(result)
            except Exception as exc:  # noqa: BLE001
                self._health = ProviderHealth(
                    provider=self.provider_name,
                    available=False,
                    detail=str(exc),
                )
                return self._health
            self._health = ProviderHealth(
                provider=self.provider_name,
                available=True,
                detail=(
                    f"Loaded {self.model_name} and synthesized a readiness probe for "
                    f"{self.settings.qwen_host_a_speaker}."
                ),
            )
            return self._health

    def release(self) -> None:
        with self._lock, mlx_operation_lock():
            if self._loaded is None:
                return
            loaded = self._loaded
            self._loaded = None
            self._health = None
            del loaded
            release_mlx_resources()

    def _build_instruct(self, turn: ScriptTurn, voice_id: str) -> str:
        if turn.speaker == "host_a":
            emotion = turn.emotion.replace("_", " ").strip() if turn.emotion else "incisive"
            return (
                f"{self.settings.host_a_voice_desc} Keep the fixed {voice_id} speaker "
                "identity stable. Deliver the line as a sharp, high-pressure female lead in a "
                f"serious debate. Use {emotion} force, clipped emphasis, and urgent but controlled "
                "timing. Keep the words clear, the edge real, and avoid cheeriness or caricature."
            )
        emotion = turn.emotion.replace("_", " ").strip() if turn.emotion else "authoritative"
        return (
            f"{self.settings.host_b_voice_desc} Keep the fixed {voice_id} speaker identity "
            "stable. Deliver the line as a deep male co-host with calm authority, legal-style "
            f"precision, and a {emotion} explanatory cadence. Keep the pacing steady, the logic "
            "clear, and the authority weighty without becoming theatrical."
        )

    def _build_probe_instruct(self) -> str:
        return (
            f"{self.settings.host_a_voice_desc} Keep the fixed "
            f"{self.settings.qwen_host_a_speaker} speaker identity stable."
        )
