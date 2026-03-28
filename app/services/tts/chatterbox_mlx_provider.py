from __future__ import annotations

import re
from pathlib import Path
from threading import RLock

import numpy as np

from app.core.settings import Settings
from app.db.persona_repository import PersonaRepository
from app.schemas.audio import AudioSegment, ProviderHealth, VoiceInfo
from app.schemas.script import ScriptTurn
from app.services.tts.base import build_turn_cache_key, save_audio_array
from app.services.tts.chatterbox_engine import ChatterboxMLEngine


class ChatterboxMLXProvider:
    def __init__(
        self,
        settings: Settings,
        persona_repository: PersonaRepository,
        *,
        render_mode: str,
    ) -> None:
        self.settings = settings
        self.persona_repository = persona_repository
        self.render_mode = render_mode
        self.provider_name = (
            "chatterbox_mlx_final" if render_mode == "quality" else "chatterbox_mlx_preview"
        )
        self.model_name = (
            settings.chatterbox_final_model
            if render_mode == "quality"
            else settings.chatterbox_preview_model
        )
        self._engine = ChatterboxMLEngine(
            "chatterbox_full" if render_mode == "quality" else "chatterbox_turbo"
        )
        self._health: ProviderHealth | None = None
        self._lock = RLock()

    def list_voice_options(self) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                voice_id=persona.persona_id,
                label=persona.display_name,
                gender="unknown",
                provider=self.provider_name,
                description=f"Certified persona sourced from {persona.source_type}.",
            )
            for persona in self.persona_repository.list_personas()
            if persona.certification_status == "certified"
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
        del voice_prompt
        resolved_persona_id = persona_id or voice_id
        persona = self.persona_repository.get_persona(resolved_persona_id)
        if persona is None:
            raise RuntimeError(f"Unknown persona: {resolved_persona_id}")
        ref_audio_path = (
            persona.conditioning_long_path or persona.anchor_audio_path or persona.ref_audio_path
        )
        if not ref_audio_path:
            raise RuntimeError(f"Persona {resolved_persona_id} is missing conditioning audio.")

        rendered_parts: list[np.ndarray] = []
        sample_rate = self.settings.persona_audio_sample_rate
        with self._lock:
            self._engine.initialize_or_raise(self.model_name)
            for segment_text in _segment_text_for_engine(
                turn.text,
                target_chars=self.settings.persona_segment_target_chars,
                max_chars=self.settings.persona_segment_max_chars,
            ):
                wav, sample_rate = self._engine.synthesize_raw(
                    text=segment_text,
                    ref_audio_path=ref_audio_path,
                    requested_model_id=self.model_name,
                    generation_options=_generation_options(self.settings, self.render_mode),
                )
                rendered_parts.append(wav.astype(np.float32))

        if not rendered_parts:
            raise RuntimeError("Chatterbox returned no audio for this turn.")
        merged = rendered_parts[0]
        for chunk in rendered_parts[1:]:
            merged = _crossfade_concat(
                merged,
                chunk,
                sample_rate,
                self.settings.persona_segment_crossfade_ms,
            )
        save_audio_array(merged, out_path, sample_rate=sample_rate)
        cache_key = build_turn_cache_key(
            self.provider_name,
            self.model_name,
            resolved_persona_id,
            turn,
            persona_id=resolved_persona_id,
            certified_profile_version=certified_profile_version,
        )
        return AudioSegment(
            segment_id=f"seg_{turn.turn_id:03d}",
            turn_id=turn.turn_id,
            speaker=turn.speaker,
            voice_id=resolved_persona_id,
            wav_path=str(out_path),
            duration_seconds=round(len(merged) / max(sample_rate, 1), 2),
            cache_key=cache_key,
        )

    def healthcheck(self) -> ProviderHealth:
        with self._lock:
            if self._health is not None:
                return self._health
            try:
                self._engine.initialize_or_raise(self.model_name)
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
                detail=f"Loaded {self.model_name} for {self.render_mode} podcast rendering.",
            )
            return self._health

    def release(self) -> None:
        with self._lock:
            self._engine.release()
            self._health = None


def _segment_text_for_engine(text: str, *, target_chars: int, max_chars: int) -> list[str]:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_chars:
        return [cleaned]
    sentence_candidates = [
        part.strip() for part in re.split(r"(?<=[.!?])\s+", cleaned) if part.strip()
    ]
    segments: list[str] = []
    for sentence in sentence_candidates:
        if len(sentence) <= max_chars:
            segments.append(sentence)
            continue
        words = sentence.split()
        bucket: list[str] = []
        char_count = 0
        for word in words:
            bucket.append(word)
            char_count += len(word) + 1
            if char_count >= target_chars:
                segments.append(" ".join(bucket).strip())
                bucket = []
                char_count = 0
        if bucket:
            segments.append(" ".join(bucket).strip())
    return segments or [cleaned]


def _generation_options(settings: Settings, render_mode: str) -> dict[str, float | int]:
    style_strength = settings.podcast_dramatic_style_strength
    if render_mode == "fast":
        style_strength = min(style_strength, 0.82)
    return {
        "temperature": 0.55 if render_mode == "quality" else 0.5,
        "exaggeration": round(style_strength, 3),
        "cfg_weight": 0.5 if render_mode == "quality" else 0.35,
    }


def _crossfade_concat(
    first: np.ndarray,
    second: np.ndarray,
    sample_rate: int,
    crossfade_ms: int,
) -> np.ndarray:
    if first.size == 0:
        return second
    if second.size == 0:
        return first
    fade_samples = max(1, int(sample_rate * (crossfade_ms / 1000.0)))
    fade_samples = min(fade_samples, first.shape[0], second.shape[0])
    if fade_samples <= 1:
        return np.concatenate([first, second]).astype(np.float32)
    fade_out = np.linspace(1.0, 0.0, fade_samples, dtype=np.float32)
    fade_in = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
    overlap = (first[-fade_samples:] * fade_out) + (second[:fade_samples] * fade_in)
    return np.concatenate([first[:-fade_samples], overlap, second[fade_samples:]]).astype(
        np.float32
    )
