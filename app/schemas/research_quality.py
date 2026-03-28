from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.research import SourcePlatform


class SourceTopicalityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    title: str
    platform: SourcePlatform
    topicality_score: float
    title_fit_score: float
    content_fit_score: float
    entity_fit_score: float
    cross_source_agreement_score: float
    transcript_backed: bool = False
    metadata_only: bool = False
    matched_entities: list[str] = Field(default_factory=list)
    accepted: bool
    reasons: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)


class ClaimIntegrityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    subtopic: str
    claim_text: str
    topicality_score: float
    specificity_score: float
    support_score: float
    accepted: bool
    reasons: list[str] = Field(default_factory=list)


class ResearchCoherenceReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str
    normalized_topic: str
    topic_kind: Literal["canonical", "brand", "current_event", "normative", "generic", "comparison"]
    comparison_subtype: str | None = None
    comparison_mode: str | None = None
    comparison_side_a: str | None = None
    comparison_side_b: str | None = None
    comparison_sides_confident: bool = False
    comparison_balance_applied: bool = False
    accepted_source_ids: list[str] = Field(default_factory=list)
    rejected_source_ids: list[str] = Field(default_factory=list)
    topic_safety_coherent: bool = True
    source_family_coherent: bool = True
    comparison_balance_ok: bool = True
    source_family_counts: dict[str, int] = Field(default_factory=dict)
    reliability_tier_counts: dict[str, int] = Field(default_factory=dict)
    domain_diversity: int = 0
    recent_source_count: int = 0
    primary_source_count: int = 0
    social_source_count: int = 0
    named_subject_source_count: int = 0
    comparison_target_source_count: int = 0
    named_side_source_count_a: int = 0
    named_side_source_count_b: int = 0
    generic_context_source_count: int = 0
    background_exception_source_count: int = 0
    entity_coverage: dict[str, int] = Field(default_factory=dict)
    entity_platform_coverage: dict[str, list[str]] = Field(default_factory=dict)
    imbalance_warnings: list[str] = Field(default_factory=list)
    classification_warnings: list[str] = Field(default_factory=list)
    failure_category: str | None = None
    insufficiency_reason: str | None = None
    source_assessments: list[SourceTopicalityAssessment] = Field(default_factory=list)
    claim_integrity_assessments: list[ClaimIntegrityAssessment] = Field(default_factory=list)
