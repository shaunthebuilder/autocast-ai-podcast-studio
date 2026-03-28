from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class VoiceInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    voice_id: str
    label: str
    gender: str
    provider: str
    description: str


class ProviderHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    available: bool
    detail: str


class AudioSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str
    turn_id: int
    speaker: str
    voice_id: str
    wav_path: str
    duration_seconds: float
    cache_key: str
