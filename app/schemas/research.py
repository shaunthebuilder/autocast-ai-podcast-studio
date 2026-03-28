from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourcePlatform = Literal["youtube", "wikipedia", "web", "official", "reddit", "bluesky", "mastodon"]
SourceFamily = Literal["reference", "video", "news", "official", "analysis", "social"]
ReliabilityTier = Literal["A", "B", "C", "D"]
FreshnessPolicy = Literal["stable", "mixed", "freshness-sensitive"]
SourceContentType = Literal["fact", "analysis", "opinion", "reported_opinion", "mixed"]
TopicDomain = Literal[
    "general",
    "technology",
    "business",
    "industry",
    "geopolitics",
    "policy",
    "science",
    "automotive",
    "entertainment",
    "history",
]

CURRENT_RESEARCH_CONTRACT_VERSION = "relevance_first_v4"
CURRENT_TOPIC_UNDERSTANDING_VERSION = "topic_understanding_v2"
CURRENT_STAGE_CONTRACT_VERSION = "stage_set_v2"


class QueryGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str
    queries: list[str]
    source_families: list[SourceFamily] = Field(default_factory=list)
    freshness_intent: str | None = None


class SourceTargets(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wikipedia_anchors: list[str]
    youtube_evidence_targets: int


class ResearchSubtopic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    core_questions: list[str]
    source_targets: SourceTargets


class ResearchPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_normalized: str
    primary_subject: str | None = None
    comparison_target: str | None = None
    debate_shape: str = ""
    topic_domain: TopicDomain = "general"
    research_posture: str = ""
    subtopics: list[ResearchSubtopic]
    core_questions: list[str]
    query_sets: list[QueryGroup]
    freshness_policy: FreshnessPolicy
    source_targets: dict[str, int]
    source_family_targets: dict[str, int] = Field(default_factory=dict)
    episode_arc: list[str]
    topic_feasibility: Literal["high", "medium", "low"]
    novelty_hook: str
    supportive_case: str = ""
    critical_case: str = ""
    agreement_points: list[str] = Field(default_factory=list)
    disagreement_points: list[str] = Field(default_factory=list)


class SourceDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    platform: SourcePlatform
    url: str
    title: str
    source_kind: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    content_hash: str
    text_path: str
    summary: str
    quality_score: float
    language: str = "en"
    last_updated_at: datetime | None = None
    cleaned_text: str = ""

    source_family: SourceFamily = "analysis"
    reliability_tier: ReliabilityTier = "C"
    canonical_url: str | None = None
    domain: str | None = None
    author: str | None = None
    published_at: datetime | None = None
    discovery_query: str | None = None
    discovery_channel: str | None = None
    extraction_method: str | None = None
    freshness_score: float = 0.0
    stance: str = "neutral"
    content_type: SourceContentType = "analysis"
    is_primary: bool = False
    is_social: bool = False
    corroboration_count: int = 0
    speaker_name: str | None = None
    opinion_holder: str | None = None
    attribution_text: str | None = None
    acceptance_reasons: list[str] = Field(default_factory=list)

    video_id: str | None = None
    channel_name: str | None = None
    channel_id: str | None = None
    upload_date: str | None = None
    duration_seconds: int | None = None
    transcript_quality: str | None = None
    transcript_segments: list[str] = Field(default_factory=list)
    chapter_titles: list[str] = Field(default_factory=list)
    page_title: str | None = None
    page_id: str | None = None
    revision_id: str | None = None
    section_titles: list[str] = Field(default_factory=list)
    social_metrics: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _hydrate_defaults(self) -> SourceDocument:
        if self.canonical_url is None:
            self.canonical_url = self.url
        if self.domain is None and self.url:
            self.domain = urlparse(self.url).netloc.lower().removeprefix("www.") or None
        if self.platform == "wikipedia":
            if self.source_family == "analysis":
                self.source_family = "reference"
            if self.reliability_tier == "C":
                self.reliability_tier = "B"
        elif self.platform == "youtube" and self.source_family == "analysis":
            self.source_family = "video"
        elif self.platform == "official":
            self.source_family = "official"
            self.reliability_tier = "A"
            self.is_primary = True
        elif self.platform in {"reddit", "bluesky", "mastodon"}:
            self.source_family = "social"
            self.reliability_tier = "D"
            self.is_social = True
        if self.source_family == "official":
            self.is_primary = True
        if self.source_family == "social":
            self.is_social = True
        if not self.speaker_name:
            self.speaker_name = self.author or self.channel_name or None
        if not self.opinion_holder:
            self.opinion_holder = self.speaker_name or self.page_title or self.title
        if self.content_type == "analysis":
            self.content_type = _infer_content_type(self)
        if self.attribution_text is None and self.content_type in {
            "opinion",
            "reported_opinion",
            "mixed",
        }:
            holder = self.opinion_holder or self.speaker_name or self.author or self.title
            self.attribution_text = f"In {holder}'s view"
        return self


class EvidenceClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    claim_text: str
    subtopic: str
    supporting_source_ids: list[str]
    confidence: float
    contradictions: list[str]
    status: Literal["supported", "weak", "unsupported"]
    support_reason: str


class FactClaimCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    claim_text: str
    subtopic: str
    claim_type: Literal["fact"] = "fact"
    support_level: Literal["strong", "moderate", "weak"]
    supporting_source_ids: list[str] = Field(default_factory=list)
    reliability_tiers: list[ReliabilityTier] = Field(default_factory=list)
    recent_support_count: int = 0
    non_social_support_count: int = 0
    social_only: bool = False
    tension: str | None = None
    safe_to_narrate_as_fact: bool = True


class ClaimCard(FactClaimCard):
    model_config = ConfigDict(extra="forbid")


class ViewpointCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    viewpoint_id: str
    viewpoint_text: str
    subtopic: str
    signal_strength: Literal["strong", "moderate", "weak"] = "moderate"
    source_ids: list[str] = Field(default_factory=list)
    source_family: SourceFamily = "analysis"
    source_platforms: list[SourcePlatform] = Field(default_factory=list)
    speaker_name: str | None = None
    attribution_text: str
    stance: str = "neutral"
    opinion_confidence: float = 0.0
    counter_viewpoint_ids: list[str] = Field(default_factory=list)
    supporting_fact_claim_ids: list[str] = Field(default_factory=list)
    rebuttal_fact_claim_ids: list[str] = Field(default_factory=list)
    is_social: bool = False


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    event_date: str
    significance: str
    source_ids: list[str] = Field(default_factory=list)


class KeyActor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    role: str
    source_ids: list[str] = Field(default_factory=list)


class KeyNumber(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    value: str
    context: str
    source_ids: list[str] = Field(default_factory=list)


class DebateAngle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    angle: str
    supporting_claim_ids: list[str] = Field(default_factory=list)
    counter_claim_ids: list[str] = Field(default_factory=list)
    supporting_viewpoint_ids: list[str] = Field(default_factory=list)
    counter_viewpoint_ids: list[str] = Field(default_factory=list)
    tension: str


class ContradictionNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str
    source_ids: list[str] = Field(default_factory=list)
    resolution: str = ""


class OpenQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    source_ids: list[str] = Field(default_factory=list)


class AgreementPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str
    source_ids: list[str] = Field(default_factory=list)


class ResearchAcceptanceThresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: str = "generic"
    accepted_source_target: int = 0
    source_family_target: int = 0
    domain_target: int = 0
    recent_target: int = 0
    tier_ab_target: int = 0
    claim_target: int = 0
    accepted_claim_target: int = 0
    contradiction_target: int = 0
    primary_source_target: int = 0
    viewpoint_source_target: int = 0
    viewpoint_card_target: int = 0
    recent_non_social_target: int = 0
    supportive_view_target: int = 1
    critical_view_target: int = 1
    agreement_point_target: int = 1
    disagreement_point_target: int = 1


class IntentFrame(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_subject: str | None = None
    comparison_target: str | None = None
    topic_entities: list[str] = Field(default_factory=list)
    comparison_mode: str | None = None
    comparison_side_a: str | None = None
    comparison_side_b: str | None = None
    judgment_standard: str = ""
    desired_disagreement: str = ""
    debate_mode: str = ""


class TopicEnrichmentSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    channel: Literal["web_search", "news_search", "wikipedia", "youtube"]
    title: str
    url: str | None = None
    snippet: str = ""
    non_evidentiary: bool = True


class TopicUnderstandingBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: str = CURRENT_TOPIC_UNDERSTANDING_VERSION
    raw_topic: str
    normalized_topic: str
    primary_subject: str | None = None
    comparison_target: str | None = None
    debate_shape: str = ""
    extracted_keywords: list[str] = Field(default_factory=list)
    normalized_entities: list[str] = Field(default_factory=list)
    candidate_domain: TopicDomain = "general"
    candidate_topic_kind: str = "generic"
    likely_freshness: FreshnessPolicy = "stable"
    likely_comparison_mode: str | None = None
    candidate_side_a: str | None = None
    candidate_side_b: str | None = None
    debate_goal: str = ""
    judgment_standard: str = ""
    supportive_hypothesis: str = ""
    critical_hypothesis: str = ""
    agreement_hypotheses: list[str] = Field(default_factory=list)
    disagreement_hypotheses: list[str] = Field(default_factory=list)
    intent_signals: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    query_bundle: list[str] = Field(default_factory=list)
    enrichment_sources: list[TopicEnrichmentSource] = Field(default_factory=list)


class TopicClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_topic: str
    normalized_topic: str
    topic_kind: Literal["canonical", "brand", "current_event", "normative", "generic", "comparison"]
    comparison_subtype: str | None = None
    comparison_mode: str | None = None
    comparison_side_a: str | None = None
    comparison_side_b: str | None = None
    comparison_sides_confident: bool = False
    debate_goal: str = ""
    judgment_standard: str = ""
    intent_signals: list[str] = Field(default_factory=list)
    topic_entities: list[str] = Field(default_factory=list)
    classification_warnings: list[str] = Field(default_factory=list)
    understanding_confidence: float = 0.0
    understanding_sources: list[TopicEnrichmentSource] = Field(default_factory=list)
    intent_frame: IntentFrame = Field(default_factory=IntentFrame)
    topic_domain: TopicDomain = "general"
    freshness_policy_hint: FreshnessPolicy = "stable"
    opposition_frame: str
    research_posture: str
    reasoning_notes: list[str] = Field(default_factory=list)


class ResearchTrackCoverageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    source_count: int = 0
    source_family_count: int = 0
    domain_diversity: int = 0
    recent_source_count: int = 0
    tier_ab_non_social_count: int = 0
    primary_source_count: int = 0
    card_count: int = 0
    attributed_count: int = 0
    shortfalls: list[str] = Field(default_factory=list)
    coverage_passed: bool = False


class ResearchCoverageReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: str | None = None
    app_build_id: str | None = None
    topic_understanding_contract_version: str | None = None
    stage_contract_version: str | None = None
    runtime_contract_current: bool = False
    accepted_source_count: int = 0
    source_family_counts: dict[str, int] = Field(default_factory=dict)
    reliability_tier_counts: dict[str, int] = Field(default_factory=dict)
    domain_diversity: int = 0
    recent_source_count: int = 0
    primary_source_count: int = 0
    social_source_count: int = 0
    non_social_tier_ab_count: int = 0
    named_subject_source_count: int = 0
    comparison_target_source_count: int = 0
    named_side_source_count_a: int = 0
    named_side_source_count_b: int = 0
    generic_context_source_count: int = 0
    background_exception_source_count: int = 0
    contradiction_count: int = 0
    claim_card_count: int = 0
    supported_claim_count: int = 0
    accepted_claim_count: int = 0
    social_only_claim_count: int = 0
    social_corroborated_claim_count: int = 0
    thresholds: ResearchAcceptanceThresholds = Field(default_factory=ResearchAcceptanceThresholds)
    fact_coverage: ResearchTrackCoverageSummary = Field(
        default_factory=lambda: ResearchTrackCoverageSummary(label="facts")
    )
    viewpoint_coverage: ResearchTrackCoverageSummary = Field(
        default_factory=lambda: ResearchTrackCoverageSummary(label="viewpoints")
    )
    shortfalls: list[str] = Field(default_factory=list)
    viewpoint_shortfalls: list[str] = Field(default_factory=list)
    blocking_shortfalls: list[str] = Field(default_factory=list)
    advisory_shortfalls: list[str] = Field(default_factory=list)
    coverage_passed: bool = False
    proceed_with_warnings: bool = False
    advisory_summary: str | None = None
    debate_balance_passed: bool = False
    supportive_view_count: int = 0
    critical_view_count: int = 0
    agreement_point_count: int = 0
    disagreement_point_count: int = 0
    source_retrieval_elapsed_seconds: float | None = None
    coverage_evaluation_elapsed_seconds: float | None = None
    web_fetch_count: int = 0
    web_fallback_count: int = 0
    youtube_transcript_attempt_count: int = 0
    youtube_metadata_only_count: int = 0
    failure_category: str | None = None
    insufficiency_reason: str | None = None


class ResearchDossier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_brief: str
    timeline_events: list[TimelineEvent] = Field(default_factory=list)
    key_actors: list[KeyActor] = Field(default_factory=list)
    key_numbers: list[KeyNumber] = Field(default_factory=list)
    agreement_points: list[AgreementPoint] = Field(default_factory=list)
    debate_angles: list[DebateAngle] = Field(default_factory=list)
    contradictions: list[ContradictionNote] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    fact_claim_cards: list[FactClaimCard] = Field(default_factory=list)
    viewpoint_cards: list[ViewpointCard] = Field(default_factory=list)
    claim_cards: list[FactClaimCard] = Field(default_factory=list)
    coverage_report: ResearchCoverageReport = Field(default_factory=ResearchCoverageReport)


class VerifiedResearch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[EvidenceClaim]
    research_brief: str
    subtopic_syntheses: dict[str, str]
    warnings: list[str]
    insufficiency_reason: str | None = None
    fact_claim_cards: list[FactClaimCard] = Field(default_factory=list)
    viewpoint_cards: list[ViewpointCard] = Field(default_factory=list)
    dossier: ResearchDossier | None = None
    coverage_report: ResearchCoverageReport | None = None


class ResearchBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: ResearchPlan
    sources: list[SourceDocument]
    verified_research: VerifiedResearch


def _infer_content_type(source: SourceDocument) -> SourceContentType:
    lowered = " ".join(
        [
            source.title.lower(),
            source.summary.lower(),
            source.cleaned_text[:320].lower(),
        ]
    )
    if source.is_primary or source.platform == "official":
        return "fact"
    if source.is_social:
        return "opinion"
    if any(marker in lowered for marker in ("opinion", "editorial", "column", "op-ed")):
        return "opinion"
    if any(marker in lowered for marker in ("argues", "argued", "in their view", "commentary")):
        return "reported_opinion"
    if source.source_family == "reference":
        return "fact"
    if source.source_family in {"analysis", "video"} and source.stance != "neutral":
        return "mixed"
    return "analysis"
