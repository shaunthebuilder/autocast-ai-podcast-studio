from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SourceType = Literal["upload", "youtube", "fixture"]
TrainingStatus = Literal["idle", "queued", "running", "completed", "failed"]
CertificationStatus = Literal["pending", "certifying", "certified", "rejected"]
PersonaJobStatus = Literal["queued", "running", "completed", "failed"]


class VoicePersona(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona_id: str
    display_name: str
    source_type: SourceType
    source_ref: str | None = None
    ref_audio_path: str | None = None
    anchor_audio_path: str | None = None
    conditioning_long_path: str | None = None
    speaker_embedding_path: str | None = None
    duration_sec: float | None = None
    training_status: TrainingStatus = "idle"
    training_progress: float = 0.0
    training_job_id: int | None = None
    training_error: str | None = None
    training_audio_seconds: float | None = None
    training_source_duration_seconds: float | None = None
    certification_status: CertificationStatus = "pending"
    certification_error: str | None = None
    certification_report: dict[str, object] | None = None
    render_profile: dict[str, object] | None = None
    anchor_candidates: list[dict[str, object]] = Field(default_factory=list)
    certified_profile_version: int = 1
    fixture_seed: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class VoicePersonaSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona_id: str
    display_name: str
    source_type: SourceType
    training_status: TrainingStatus
    training_progress: float
    certification_status: CertificationStatus
    training_audio_seconds: float | None = None
    training_source_duration_seconds: float | None = None
    certified_profile_version: int = 1
    fixture_seed: bool = False


class VoiceCatalogResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    personas: list[VoicePersona]
    default_host_a_persona_id: str | None = None
    default_host_b_persona_id: str | None = None
    certified_persona_count: int = 0


class VoicePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["quality", "fast"] = "quality"


class VoicePreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: VoicePersonaSummary
    mode: Literal["quality", "fast"]
    provider: str
    voice_id: str
    audio_url: str
    cached: bool
    approximate: bool = False
    preview_label: str
    certified_profile_version: int = 1


class SelectedVoicePair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host_a_persona_id: str
    host_b_persona_id: str

    @model_validator(mode="after")
    def validate_distinct(self) -> SelectedVoicePair:
        if self.host_a_persona_id == self.host_b_persona_id:
            raise ValueError("Host Persona A and Host Persona B must be different personas.")
        return self


class PersonaCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str
    source_type: Literal["upload", "youtube"]
    youtube_url: str | None = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Persona name must not be empty.")
        return cleaned


class PersonaRenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Persona name must not be empty.")
        return cleaned


class PersonaCreateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: VoicePersona
    job_id: int


class PersonaJobResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    persona_id: str
    job_type: Literal["ingest", "retrain", "recertify"]
    status: PersonaJobStatus
    progress: float
    result: dict[str, object] | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
