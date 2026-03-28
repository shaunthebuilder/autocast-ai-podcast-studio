from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INSUFFICIENT_SOURCES = "insufficient_sources"


class JobStage(StrEnum):
    REQUEST_INTAKE = "request_intake"
    TOPIC_UNDERSTANDING = "topic_understanding"
    TOPIC_CLASSIFICATION = "topic_classification"
    RESEARCH_PLANNING = "research_planning"
    PLAN_EVALUATION = "plan_evaluation"
    SOURCE_RETRIEVAL = "source_retrieval"
    RESEARCH_EVALUATION = "research_evaluation"
    EVIDENCE_VERIFICATION = "evidence_verification"
    EDITORIAL_FRAMING = "editorial_framing"
    EPISODE_OUTLINE = "episode_outline"
    SCRIPT_DRAFT = "script_draft"
    SCRIPT_EVALUATION = "script_evaluation"
    DIALOGUE_POLISH = "dialogue_polish"
    DIALOGUE_EVALUATION = "dialogue_evaluation"
    TTS_RENDER = "tts_render"
    FINALIZATION = "finalization"


class ArtifactsManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    artifact_basename: str
    app_build_id: str | None = None
    research_contract_version: str | None = None
    topic_understanding_contract_version: str | None = None
    stage_contract_version: str | None = None
    request_path: str
    topic_understanding_path: str | None = None
    topic_classification_path: str | None = None
    research_plan_path: str
    research_report_path: str
    research_dossier_path: str
    coverage_report_path: str
    evidence_graph_path: str
    source_clusters_path: str
    source_fetch_log_path: str
    argument_map_json_path: str
    argument_map_md_path: str
    sources_json_path: str
    research_quality_path: str
    script_md_path: str
    script_json_path: str
    final_wav_path: str
    final_mp3_path: str
    srt_path: str
    stage_diagnostics_path: str
    quality_report_path: str
    logs_path: str
    host_a_persona_id: str | None = None
    host_b_persona_id: str | None = None
    host_a_persona_name: str | None = None
    host_b_persona_name: str | None = None
    voice_assignments: dict[str, str] = Field(default_factory=dict)
    voice_profile_versions: dict[str, int] = Field(default_factory=dict)
    voice_render_engine: str | None = None
    final_wav_available: bool = False
    final_audio_duration_seconds: float | None = None


class JobSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    topic: str
    status: JobStatus
    current_stage: JobStage
    warnings: list[str]
    error_message: str | None
    metadata: dict[str, object] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None
