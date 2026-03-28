from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


class JobRecord(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    audience: Mapped[str | None] = mapped_column(Text)
    angle: Mapped[str | None] = mapped_column(Text)
    target_length_min: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en")
    status: Mapped[str] = mapped_column(String(32), default="queued")
    current_stage: Mapped[str] = mapped_column(String(64), default="request_intake")
    fixture_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    sources: Mapped[list[SourceRecord]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    claims: Mapped[list[ClaimRecord]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    script_turns: Mapped[list[ScriptTurnRecord]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    audio_segments: Mapped[list[AudioSegmentRecord]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
    evaluations: Mapped[list[EvaluationRecord]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class PersonaRecord(Base):
    __tablename__ = "personas"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(Text)
    ref_audio_path: Mapped[str | None] = mapped_column(Text)
    anchor_audio_path: Mapped[str | None] = mapped_column(Text)
    conditioning_long_path: Mapped[str | None] = mapped_column(Text)
    speaker_embedding_path: Mapped[str | None] = mapped_column(Text)
    duration_sec: Mapped[float | None] = mapped_column(Float)
    training_status: Mapped[str] = mapped_column(String(24), default="idle")
    training_progress: Mapped[float] = mapped_column(Float, default=0.0)
    training_job_id: Mapped[int | None] = mapped_column(Integer)
    training_error: Mapped[str | None] = mapped_column(Text)
    training_audio_seconds: Mapped[float | None] = mapped_column(Float)
    training_source_duration_seconds: Mapped[float | None] = mapped_column(Float)
    certification_status: Mapped[str] = mapped_column(String(24), default="pending")
    certification_error: Mapped[str | None] = mapped_column(Text)
    certification_report_json: Mapped[dict[str, object] | None] = mapped_column(JSON)
    render_profile_json: Mapped[dict[str, object] | None] = mapped_column(JSON)
    anchor_candidates_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    fixture_seed: Mapped[bool] = mapped_column(Boolean, default=False)
    certified_profile_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    jobs: Mapped[list[PersonaJobRecord]] = relationship(
        back_populates="persona", cascade="all, delete-orphan"
    )


class PersonaJobRecord(Base):
    __tablename__ = "persona_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    persona_id: Mapped[str] = mapped_column(ForeignKey("personas.id"), index=True)
    job_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    result_json: Mapped[dict[str, object] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    persona: Mapped[PersonaRecord] = relationship(back_populates="jobs")


class SourceRecord(Base):
    __tablename__ = "sources"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), primary_key=True, index=True)
    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    source_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    text_path: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    cleaned_text: Mapped[str] = mapped_column(Text, default="")
    quality_score: Mapped[float] = mapped_column(Float, default=0.0)
    language: Mapped[str] = mapped_column(String(16), default="en")
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    last_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)

    job: Mapped[JobRecord] = relationship(back_populates="sources")


class ClaimRecord(Base):
    __tablename__ = "claims"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), primary_key=True, index=True)
    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    subtopic: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_source_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    contradictions: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    support_reason: Mapped[str] = mapped_column(Text, default="")

    job: Mapped[JobRecord] = relationship(back_populates="claims")


class ScriptTurnRecord(Base):
    __tablename__ = "script_turns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    turn_id: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    emotion: Mapped[str] = mapped_column(String(32), nullable=False)
    pause_before_ms: Mapped[int] = mapped_column(Integer, default=0)
    pause_after_ms: Mapped[int] = mapped_column(Integer, default=0)
    speaking_rate: Mapped[float] = mapped_column(Float, default=1.0)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    source_refs: Mapped[list[str]] = mapped_column(JSON, default=list)
    cache_key: Mapped[str] = mapped_column(String(128), default="")

    job: Mapped[JobRecord] = relationship(back_populates="script_turns")


class AudioSegmentRecord(Base):
    __tablename__ = "audio_segments"

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), primary_key=True, index=True)
    segment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    turn_id: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)
    voice_id: Mapped[str] = mapped_column(String(64), nullable=False)
    wav_path: Mapped[str] = mapped_column(Text, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    cache_key: Mapped[str] = mapped_column(String(128), default="")

    job: Mapped[JobRecord] = relationship(back_populates="audio_segments")


class EvaluationRecord(Base):
    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    score: Mapped[int] = mapped_column(Integer, default=0)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[JobRecord] = relationship(back_populates="evaluations")
