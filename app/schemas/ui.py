from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.job import JobSummary
from app.schemas.script import ScriptTurn


class DashboardJobCardView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    topic: str
    status: str
    status_label: str
    status_tone: str
    current_stage_label: str
    progress_percent: int
    warning_count: int
    warning_preview: str | None = None
    updated_label: str
    voice_pair_label: str | None = None
    playable_audio_url: str | None = None
    delete_allowed: bool = False
    delete_reason: str | None = None


class StageStepView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    detail: str
    state: str
    progress_percent: int


class EvidenceCardView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    claim_text: str
    card_type: str = "fact"
    group_label: str = "Facts"
    attribution_text: str | None = None
    confidence_percent: int
    status: str
    subtopic: str
    support_reason: str
    source_labels: list[str] = Field(default_factory=list)


class SourceCardView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    title: str
    platform: str
    platform_label: str
    source_kind: str
    url: str
    summary: str
    meta: str
    quality_percent: int
    acceptance_reasons: list[str] = Field(default_factory=list)


class ArtifactLinkView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    href: str
    filename: str
    emphasis: bool = False


class AudioSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duration_seconds: float | None = None
    segment_count: int = 0
    voice_ids: list[str] = Field(default_factory=list)
    ready: bool = False
    playable_audio_url: str | None = None
    final_mp3_filename: str | None = None
    persona_pair_label: str | None = None


class SelectedVoiceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host_a_persona_id: str | None = None
    host_a_display_name: str | None = None
    host_b_persona_id: str | None = None
    host_b_display_name: str | None = None


class JobPageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job: JobSummary
    stage_steps: list[StageStepView]
    overall_progress_percent: int
    grounding_stage_state: str = "pending"
    grounding_stage_detail: str | None = None
    app_build_id: str | None = None
    research_contract_version: str | None = None
    topic_understanding_contract_version: str | None = None
    stage_contract_version: str | None = None
    research_contract_current: bool = False
    research_brief: str
    research_warnings: list[str] = Field(default_factory=list)
    evidence_cards: list[EvidenceCardView] = Field(default_factory=list)
    source_cards: list[SourceCardView] = Field(default_factory=list)
    script_turns: list[ScriptTurn] = Field(default_factory=list)
    script_markdown: str = ""
    audio_summary: AudioSummaryView = Field(default_factory=AudioSummaryView)
    artifact_links: list[ArtifactLinkView] = Field(default_factory=list)
    console_lines: list[str] = Field(default_factory=list)
    source_policy_label: str = "Curated web + news + social (social for corroboration)"
    delete_allowed: bool = False
    delete_reason: str | None = None
    selected_voices: SelectedVoiceView = Field(default_factory=SelectedVoiceView)
