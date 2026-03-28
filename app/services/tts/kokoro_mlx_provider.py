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


class KokoroMLXProvider:
    provider_name = "kokoro_mlx"
    supported_voices = ("bf_emma", "bf_isabella", "af_heart", "bm_george", "bm_lewis", "am_michael")

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model_name = settings.kokoro_model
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
                    "mlx-audio is not installed. Install it to use the Kokoro MLX provider."
                ) from exc
            self._loaded = load_model(self.model_name)
            return self._loaded

    def list_voice_options(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                voice_id=voice_id,
                label=voice_id.replace("_", " ").title(),
                gender="unknown",
                provider=self.provider_name,
                description=f"Kokoro fallback voice {voice_id}.",
            )
            for voice_id in self.supported_voices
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
                speed=turn.speaking_rate,
                lang_code="a",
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
                    voice="af_heart",
                    speed=1.0,
                    lang_code="a",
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
                detail=f"Loaded {self.model_name} and synthesized a readiness probe",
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
