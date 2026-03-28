from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.research import ResearchAcceptanceThresholds


class SubprocessAttemptReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt: int
    status: Literal["success", "timeout", "crash", "failure"]
    returncode: int | None = None
    duration_seconds: float
    stdout: str = ""
    stderr: str = ""


class LiveRunReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str
    launch: Literal["cli", "ui"]
    clean_success: bool
    job_id: str | None = None
    status: str = "unknown"
    current_stage: str | None = None
    failure_reason: str | None = None
    duration_seconds: float | None = None
    voice_ids: list[str] = Field(default_factory=list)
    selected_persona_ids: dict[str, str] = Field(default_factory=dict)
    voice_assignments: dict[str, str] = Field(default_factory=dict)
    voice_personas: dict[str, str] = Field(default_factory=dict)
    voice_profile_versions: dict[str, int] = Field(default_factory=dict)
    voice_render_engine: str | None = None
    script_quality: dict[str, float | int | bool | str] = Field(default_factory=dict)
    stage_sources: dict[str, str] = Field(default_factory=dict)
    fallback_stages: list[str] = Field(default_factory=list)
    contextual_filenames_ok: bool = False
    artifact_basename: str | None = None
    artifact_paths: dict[str, str] = Field(default_factory=dict)
    opening_excerpt: str = ""
    closing_excerpt: str = ""
    warnings: list[str] = Field(default_factory=list)
    process_attempts: list[SubprocessAttemptReport] = Field(default_factory=list)


class LiveSuiteReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    live_ready: bool
    all_clean_success: bool
    report_path: str
    run_reports: list[LiveRunReport] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)


class LiveResearchRunReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str
    clean_success: bool
    job_id: str | None = None
    status: str = "unknown"
    failure_reason: str | None = None
    coverage_passed: bool = False
    proceed_with_warnings: bool = False
    advisory_summary: str | None = None
    accepted_source_count: int = 0
    source_family_count: int = 0
    domain_diversity: int = 0
    recent_source_count: int = 0
    non_social_tier_ab_count: int = 0
    contradiction_count: int = 0
    claim_card_count: int = 0
    viewpoint_source_count: int = 0
    viewpoint_card_count: int = 0
    viewpoint_coverage_passed: bool = False
    source_retrieval_elapsed_seconds: float | None = None
    coverage_evaluation_elapsed_seconds: float | None = None
    web_fetch_count: int = 0
    web_fallback_count: int = 0
    youtube_transcript_attempt_count: int = 0
    youtube_metadata_only_count: int = 0
    thresholds: ResearchAcceptanceThresholds = Field(default_factory=ResearchAcceptanceThresholds)
    artifact_paths: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    diagnostics: list[str] = Field(default_factory=list)
    process_attempts: list[SubprocessAttemptReport] = Field(default_factory=list)


class LiveResearchSuiteReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    live_ready: bool
    all_clean_success: bool
    report_path: str
    run_reports: list[LiveResearchRunReport] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
