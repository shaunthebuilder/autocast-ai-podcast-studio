from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PodcastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    topic: str
    target_length_min: int = 8
    audience: str | None = None
    angle: str | None = None
    host_a_persona_id: str
    host_b_persona_id: str
    mode: Literal["fast", "quality"] = "quality"
    language: str = "en"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("topic")
    @classmethod
    def validate_topic(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Topic must not be empty.")
        return cleaned

    @field_validator("host_a_persona_id", "host_b_persona_id")
    @classmethod
    def validate_persona_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Voice persona id must not be empty.")
        return cleaned

    @field_validator("host_b_persona_id")
    @classmethod
    def validate_distinct_host_b(cls, value: str, info) -> str:
        host_a = info.data.get("host_a_persona_id")
        if host_a and host_a == value:
            raise ValueError("Host Persona A and Host Persona B must be different personas.")
        return value


class CreatePodcastJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str
    target_length_min: int = 8
    audience: str | None = None
    angle: str | None = None
    host_a_persona_id: str | None = None
    host_b_persona_id: str | None = None
    mode: Literal["fast", "quality"] = "quality"
    language: str = "en"

    @field_validator("host_a_persona_id", "host_b_persona_id")
    @classmethod
    def validate_optional_persona_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Voice persona id must not be empty.")
        return cleaned

    @field_validator("host_b_persona_id")
    @classmethod
    def validate_optional_distinct_host_b(cls, value: str | None, info) -> str | None:
        host_a = info.data.get("host_a_persona_id")
        if value is not None and host_a and host_a == value:
            raise ValueError("Host Persona A and Host Persona B must be different personas.")
        return value
