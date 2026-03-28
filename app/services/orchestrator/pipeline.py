from __future__ import annotations

import signal
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import current_thread, main_thread
from time import perf_counter
from typing import Any

from app.core.logging import JobLogger
from app.core.paths import JobPaths, ensure_job_paths
from app.core.settings import Settings
from app.db.repository import JobRepository
from app.schemas.audio import AudioSegment
from app.schemas.diagnostics import (
    QualityDiagnosticsDocument,
    QualityStageDiagnostic,
    StageDiagnosticsDocument,
    StageGenerationDiagnostic,
)
from app.schemas.job import ArtifactsManifest, JobStage, JobStatus
from app.schemas.request import PodcastRequest
from app.schemas.research import ResearchPlan, TopicUnderstandingBrief, VerifiedResearch
from app.schemas.research_quality import ResearchCoherenceReport
from app.schemas.script import ScriptDocument, ScriptTurn
from app.services.artifacts.exporter import write_json, write_text
from app.services.artifacts.manifest import build_manifest
from app.services.orchestrator.evaluator import OrchestratorEvaluator
from app.services.orchestrator.stages import RETRY_BUDGETS
from app.services.orchestrator.state_machine import StageTimer
from app.services.research.classifier import TopicClassifier
from app.services.research.coherence import TopicCoherenceAnalyzer
from app.services.research.executor import ResearchExecutor
from app.services.research.planner import ResearchPlanner
from app.services.research.topic_understanding import TopicUnderstandingService
from app.services.research.verifier import EvidenceVerifier
from app.services.script.analysis import script_quality_snapshot
from app.services.script.editor import DialogueEditor
from app.services.script.framer import EditorialFramer, render_argument_map_markdown
from app.services.script.outline import OutlineGenerator
from app.services.script.writer import ScriptWriter, render_script_markdown
from app.services.tts.base import TTSProvider, build_turn_cache_key
from app.services.tts.personas import VoicePersonaLibrary
from app.services.tts.stitcher import AudioStitcher
from app.services.tts.subtitles import build_srt


class InsufficientSourcesError(RuntimeError):
    pass


@dataclass
class PipelineDependencies:
    settings: Settings
    repository: JobRepository
    runtime_fingerprint: dict[str, str]
    topic_understanding: TopicUnderstandingService
    topic_classifier: TopicClassifier
    planner: ResearchPlanner
    research_executor: ResearchExecutor
    coherence_analyzer: TopicCoherenceAnalyzer
    verifier: EvidenceVerifier
    framer: EditorialFramer
    outline_generator: OutlineGenerator
    script_writer: ScriptWriter
    dialogue_editor: DialogueEditor
    evaluator: OrchestratorEvaluator
    primary_tts: TTSProvider
    fallback_tts: TTSProvider | None
    stitcher: AudioStitcher
    voice_library: VoicePersonaLibrary


@dataclass
class AudioRenderResult:
    duration_seconds: float
    segments: list[AudioSegment]
    provider_name: str


class PodcastPipeline:
    def __init__(self, dependencies: PipelineDependencies) -> None:
        self.dependencies = dependencies

    def run(self, request: PodcastRequest) -> ArtifactsManifest:
        repository = self.dependencies.repository
        paths = ensure_job_paths(
            self.dependencies.settings.output_dir,
            request.job_id,
            topic=request.topic,
        )
        logger = JobLogger(paths.log_path)
        write_json(paths.request_path, request)
        write_json(paths.stage_diagnostics_path, StageDiagnosticsDocument())
        write_json(paths.quality_report_path, QualityDiagnosticsDocument())
        repository.update_job(
            request.job_id,
            status=JobStatus.RUNNING,
            stage=JobStage.REQUEST_INTAKE,
        )
        repository.merge_job_metadata(
            request.job_id,
            {"runtime_fingerprint": dict(self.dependencies.runtime_fingerprint)},
        )
        self._record_stage_diagnostic(
            request.job_id,
            paths,
            StageGenerationDiagnostic(
                stage="request_intake",
                source="fallback",
                provider="runtime",
                model_name=None,
                input_summary=dict(self.dependencies.runtime_fingerprint),
                notes="Runtime fingerprint recorded for stale-build detection.",
            ),
        )
        try:
            understanding = self._run_topic_understanding_stage(request, paths, logger)
            classification = self._run_classification_stage(
                request,
                understanding,
                paths,
                logger,
            )
            plan = self._run_plan_stage(request, classification, paths, logger)
            sources, coherence_report = self._run_research_stage(request, plan, paths, logger)
            verified = self._run_verification_stage(
                request,
                plan,
                sources,
                coherence_report,
                paths,
                logger,
            )
            self._annotate_runtime_contract(verified)
            coverage_report = verified.coverage_report or (
                verified.dossier.coverage_report if verified.dossier is not None else None
            )
            if coverage_report is None or not coverage_report.coverage_passed:
                insufficiency_reason = (
                    coverage_report.insufficiency_reason
                    if coverage_report is not None
                    else verified.insufficiency_reason
                    or "Research coverage did not satisfy the dossier acceptance contract."
                )
                repository.update_job(
                    request.job_id,
                    status=JobStatus.INSUFFICIENT_SOURCES,
                    stage=JobStage.EVIDENCE_VERIFICATION,
                    warnings=verified.warnings,
                    error_message=insufficiency_reason,
                    finished=True,
                )
                repository.merge_job_metadata(
                    request.job_id,
                    {
                        "research_coverage": (
                            coverage_report.model_dump(mode="json")
                            if coverage_report is not None
                            else {
                                "coverage_passed": False,
                                "insufficiency_reason": insufficiency_reason,
                            }
                        )
                    },
                )
                return self._finalize_manifest(request.job_id, paths)

            argument_map = self._run_framing_stage(request, verified, paths, logger)
            outline = self._run_outline_stage(request, argument_map, verified, logger)
            script = self._run_script_stage(request, argument_map, outline, verified, paths, logger)
            polished = self._run_dialogue_stage(request, script, paths, logger)
            final_script = self._run_tts_and_finalize(request, polished, paths, logger)

            repository.update_job(
                request.job_id,
                status=JobStatus.SUCCEEDED,
                stage=JobStage.FINALIZATION,
                warnings=final_script.warnings,
                finished=True,
            )
            return self._finalize_manifest(request.job_id, paths)
        except InsufficientSourcesError as exc:
            logger.write("warning", "Insufficient sources", reason=str(exc))
            repository.update_job(
                request.job_id,
                status=JobStatus.INSUFFICIENT_SOURCES,
                error_message=str(exc),
                finished=True,
            )
            repository.merge_job_metadata(
                request.job_id,
                {
                    "failed_stage": str(
                        repository.get_job_summary(request.job_id).current_stage.value
                    ),
                    "failure_origin": "insufficient_sources",
                },
            )
            return self._finalize_manifest(request.job_id, paths)
        except Exception as exc:  # noqa: BLE001
            logger.write("error", "Pipeline failed", error=str(exc))
            failed_summary = repository.get_job_summary(request.job_id)
            failed_stage = (
                failed_summary.current_stage.value
                if failed_summary is not None
                else JobStage.FINALIZATION.value
            )
            repository.merge_job_metadata(
                request.job_id,
                {
                    "failed_stage": failed_stage,
                    "failure_origin": "pipeline_exception",
                },
            )
            repository.update_job(
                request.job_id,
                status=JobStatus.FAILED,
                error_message=str(exc),
                finished=True,
            )
            self._finalize_manifest(request.job_id, paths)
            raise

    def rerender(
        self, request: PodcastRequest, turns: list[ScriptTurn] | None = None
    ) -> ArtifactsManifest:
        paths = ensure_job_paths(
            self.dependencies.settings.output_dir,
            request.job_id,
            topic=request.topic,
        )
        logger = JobLogger(paths.log_path)
        script = self._load_script(paths)
        if turns is not None:
            script.turns = turns
            script.estimated_minutes_total = round(
                sum(turn.estimated_seconds for turn in turns) / 60.0,
                2,
            )
            write_json(paths.script_json_path, script)
            write_text(paths.script_md_path, render_script_markdown(script))
        self.dependencies.repository.update_job(
            request.job_id,
            status=JobStatus.RUNNING,
            stage=JobStage.TTS_RENDER,
        )
        try:
            self._render_audio(request, script, paths, logger)
            self.dependencies.repository.update_job(
                request.job_id,
                status=JobStatus.SUCCEEDED,
                stage=JobStage.FINALIZATION,
                finished=True,
            )
            return self._finalize_manifest(request.job_id, paths)
        finally:
            self._release_tts_runtime()

    def _run_plan_stage(
        self,
        request: PodcastRequest,
        classification,
        paths: JobPaths,
        logger: JobLogger,
    ) -> ResearchPlan:
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.RESEARCH_PLANNING)
        evaluation = None
        plan = None
        for attempt in range(1, RETRY_BUDGETS["plan"] + 1):
            timer = StageTimer.start(JobStage.RESEARCH_PLANNING)
            plan, diagnostic = self.dependencies.planner.plan_with_diagnostic(
                request,
                classification=classification,
            )
            self._record_stage_diagnostic(
                request.job_id,
                paths,
                diagnostic.model_copy(
                    update={
                        "attempt": attempt,
                        "elapsed_seconds": timer.elapsed(),
                        "budget_seconds": self.dependencies.settings.planner_stage_budget_seconds,
                    }
                ),
            )
            write_json(paths.research_plan_path, plan)
            evaluation = self.dependencies.evaluator.evaluate_plan(
                plan,
                classification=classification,
            )
            repository.add_evaluation(request.job_id, "plan", attempt, evaluation)
            logger.write(
                "info",
                "Plan attempt completed",
                attempt=attempt,
                elapsed_seconds=timer.elapsed(),
                passed=evaluation.pass_,
                generation_source=diagnostic.source,
            )
            if evaluation.pass_:
                break
        if plan is None or evaluation is None or not evaluation.pass_:
            if evaluation is not None and any(
                "classification frame is invalid" in message.lower()
                or "query plan leaked audience nouns" in message.lower()
                for message in evaluation.missing_subtopics
            ):
                raise RuntimeError(
                    "Research planning failed because the topic intent was framed incorrectly."
                )
            if evaluation is not None and any(
                "curated source universe" in message.lower() or "source universe" in message.lower()
                for message in evaluation.missing_subtopics
            ):
                raise InsufficientSourcesError(
                    "Topic is not sufficiently covered by the curated research stack."
                )
            raise RuntimeError("Research planning failed after retries.")
        repository.update_job(request.job_id, stage=JobStage.PLAN_EVALUATION)
        return plan

    def _run_classification_stage(
        self,
        request: PodcastRequest,
        understanding: TopicUnderstandingBrief,
        paths: JobPaths,
        logger: JobLogger,
    ):
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.TOPIC_CLASSIFICATION)
        timer = StageTimer.start(JobStage.TOPIC_CLASSIFICATION)
        classification = self.dependencies.topic_classifier.classify(
            request,
            understanding=understanding,
        )
        write_json(paths.topic_classification_path, classification)
        repository.merge_job_metadata(
            request.job_id,
            {"topic_classification": classification.model_dump(mode="json")},
        )
        self._record_stage_diagnostic(
            request.job_id,
            paths,
            StageGenerationDiagnostic(
                stage="topic_classification",
                source="fallback",
                provider="topic_classifier",
                model_name=None,
                elapsed_seconds=timer.elapsed(),
                input_summary={
                    "understanding_confidence": f"{classification.understanding_confidence:.2f}",
                    "topic_kind": classification.topic_kind,
                    "comparison_subtype": classification.comparison_subtype or "",
                    "comparison_mode": classification.comparison_mode or "",
                    "topic_domain": classification.topic_domain,
                    "freshness_policy_hint": classification.freshness_policy_hint,
                },
                notes="Classified topic domain, debate shape, and research posture.",
            ),
        )
        logger.write(
            "info",
            "Topic classification completed",
            elapsed_seconds=timer.elapsed(),
            topic_kind=classification.topic_kind,
            comparison_subtype=classification.comparison_subtype,
            comparison_mode=classification.comparison_mode,
            topic_domain=classification.topic_domain,
        )
        return classification

    def _run_topic_understanding_stage(
        self,
        request: PodcastRequest,
        paths: JobPaths,
        logger: JobLogger,
    ) -> TopicUnderstandingBrief:
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.TOPIC_UNDERSTANDING)
        timer = StageTimer.start(JobStage.TOPIC_UNDERSTANDING)
        understanding = self.dependencies.topic_understanding.understand(request)
        write_json(paths.topic_understanding_path, understanding)
        repository.merge_job_metadata(
            request.job_id,
            {"topic_understanding": understanding.model_dump(mode="json")},
        )
        self._record_stage_diagnostic(
            request.job_id,
            paths,
            StageGenerationDiagnostic(
                stage="topic_understanding",
                source="fallback",
                provider="topic_understanding_service",
                model_name=None,
                elapsed_seconds=timer.elapsed(),
                input_summary={
                    "candidate_domain": understanding.candidate_domain,
                    "candidate_topic_kind": understanding.candidate_topic_kind,
                    "comparison_mode": understanding.likely_comparison_mode or "",
                    "primary_subject": understanding.primary_subject or "",
                    "comparison_target": understanding.comparison_target or "",
                    "enrichment_sources": len(understanding.enrichment_sources),
                    "confidence": f"{understanding.confidence:.2f}",
                },
                notes="Lightweight search enrichment clarified topic entities and debate framing.",
            ),
        )
        logger.write(
            "info",
            "Topic understanding completed",
            elapsed_seconds=timer.elapsed(),
            candidate_domain=understanding.candidate_domain,
            candidate_topic_kind=understanding.candidate_topic_kind,
            confidence=understanding.confidence,
            enrichment_sources=len(understanding.enrichment_sources),
        )
        return understanding

    def _run_research_stage(
        self,
        request: PodcastRequest,
        plan: ResearchPlan,
        paths: JobPaths,
        logger: JobLogger,
    ) -> tuple[list[Any], ResearchCoherenceReport]:
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.SOURCE_RETRIEVAL)
        sources = []
        coherence_report = ResearchCoherenceReport(
            topic=request.topic,
            normalized_topic=request.topic,
            topic_kind="generic",
        )
        evaluation = None
        for attempt in range(1, RETRY_BUDGETS["retrieval_loops"] + 1):
            timer = StageTimer.start(JobStage.SOURCE_RETRIEVAL)
            retrieved_sources = self.dependencies.research_executor.execute(request, plan, paths)
            retrieval_elapsed = timer.elapsed()
            retrieval_metrics = dict(self.dependencies.research_executor.last_run_metrics)
            sources, coherence_report = self.dependencies.coherence_analyzer.analyze(
                request.topic,
                retrieved_sources,
            )
            self._record_stage_diagnostic(
                request.job_id,
                paths,
                StageGenerationDiagnostic(
                    stage="source_retrieval",
                    source="fallback",
                    provider="research_executor",
                    model_name=None,
                    attempt=attempt,
                    elapsed_seconds=retrieval_elapsed,
                    input_summary={
                        "accepted_sources": len(sources),
                        "web_fetch_count": int(retrieval_metrics.get("web_fetch_count", 0)),
                        "web_fallback_count": int(retrieval_metrics.get("web_fallback_count", 0)),
                        "youtube_transcript_attempt_count": int(
                            retrieval_metrics.get("youtube_transcript_attempt_count", 0)
                        ),
                        "youtube_metadata_only_count": int(
                            retrieval_metrics.get("youtube_metadata_only_count", 0)
                        ),
                    },
                    notes="Progressive fast-pass retrieval completed.",
                ),
            )
            repository.replace_sources(request.job_id, sources)
            write_json(
                paths.sources_json_path, [source.model_dump(mode="json") for source in sources]
            )
            write_json(
                paths.source_fetch_log_path, self.dependencies.research_executor.last_fetch_log
            )
            write_json(
                paths.source_clusters_path, self.dependencies.research_executor.last_source_clusters
            )
            write_json(paths.research_quality_path, coherence_report)
            repository.merge_job_metadata(
                request.job_id,
                {
                    "research_quality": {
                        "topic_kind": coherence_report.topic_kind,
                        "comparison_subtype": coherence_report.comparison_subtype,
                        "comparison_mode": coherence_report.comparison_mode,
                        "comparison_side_a": coherence_report.comparison_side_a,
                        "comparison_side_b": coherence_report.comparison_side_b,
                        "comparison_sides_confident": (coherence_report.comparison_sides_confident),
                        "comparison_balance_applied": (coherence_report.comparison_balance_applied),
                        "accepted_sources": len(coherence_report.accepted_source_ids),
                        "rejected_sources": len(coherence_report.rejected_source_ids),
                        "topic_safety_coherent": coherence_report.topic_safety_coherent,
                        "source_family_coherent": coherence_report.source_family_coherent,
                        "comparison_balance_ok": coherence_report.comparison_balance_ok,
                        "source_family_counts": coherence_report.source_family_counts,
                        "reliability_tier_counts": coherence_report.reliability_tier_counts,
                        "domain_diversity": coherence_report.domain_diversity,
                        "recent_source_count": coherence_report.recent_source_count,
                        "primary_source_count": coherence_report.primary_source_count,
                        "social_source_count": coherence_report.social_source_count,
                        "named_subject_source_count": coherence_report.named_subject_source_count,
                        "comparison_target_source_count": (
                            coherence_report.comparison_target_source_count
                        ),
                        "background_exception_source_count": (
                            coherence_report.background_exception_source_count
                        ),
                        "entity_coverage": coherence_report.entity_coverage,
                        "entity_platform_coverage": coherence_report.entity_platform_coverage,
                        "imbalance_warnings": coherence_report.imbalance_warnings,
                        "insufficiency_reason": coherence_report.insufficiency_reason,
                        "failure_category": coherence_report.failure_category,
                        "source_retrieval_elapsed_seconds": retrieval_elapsed,
                        "web_fetch_count": int(retrieval_metrics.get("web_fetch_count", 0)),
                        "web_fallback_count": int(retrieval_metrics.get("web_fallback_count", 0)),
                        "youtube_transcript_attempt_count": int(
                            retrieval_metrics.get("youtube_transcript_attempt_count", 0)
                        ),
                        "youtube_metadata_only_count": int(
                            retrieval_metrics.get("youtube_metadata_only_count", 0)
                        ),
                    }
                },
            )
            evaluation = self.dependencies.evaluator.evaluate_research(
                plan,
                sources,
                coherence_report,
            )
            repository.add_evaluation(request.job_id, "research", attempt, evaluation)
            logger.write(
                "info",
                "Research loop completed",
                attempt=attempt,
                elapsed_seconds=retrieval_elapsed,
                passed=evaluation.pass_,
                source_count=len(sources),
                source_family_count=len(coherence_report.source_family_counts),
                domain_diversity=coherence_report.domain_diversity,
                rejected_source_count=len(coherence_report.rejected_source_ids),
                coherence_ok=(
                    (
                        coherence_report.comparison_balance_ok
                        if coherence_report.comparison_balance_applied
                        else True
                    )
                    if coherence_report.topic_kind == "comparison"
                    else coherence_report.topic_safety_coherent
                ),
            )
            if evaluation.pass_:
                break
        repository.update_job(request.job_id, stage=JobStage.RESEARCH_EVALUATION)
        return sources, coherence_report

    def _run_verification_stage(
        self,
        request: PodcastRequest,
        plan: ResearchPlan,
        sources: list[Any],
        coherence_report: ResearchCoherenceReport,
        paths: JobPaths,
        logger: JobLogger,
    ) -> VerifiedResearch:
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.EVIDENCE_VERIFICATION)
        timer = StageTimer.start(JobStage.EVIDENCE_VERIFICATION)
        verified, diagnostic, claim_integrity = self.dependencies.verifier.verify_with_diagnostic(
            request.topic,
            plan,
            sources,
            mode=request.mode,
            coherence_report=coherence_report,
        )
        coherence_report.claim_integrity_assessments = claim_integrity
        coverage_report = verified.coverage_report or (
            verified.dossier.coverage_report if verified.dossier is not None else None
        )
        retrieval_meta = self.dependencies.repository.get_job_summary(request.job_id)
        retrieval_diag = {}
        if retrieval_meta is not None:
            retrieval_diag = retrieval_meta.metadata.get("research_quality", {})
        if coverage_report is not None:
            coverage_report = coverage_report.model_copy(
                update={
                    "coverage_evaluation_elapsed_seconds": timer.elapsed(),
                    "source_retrieval_elapsed_seconds": retrieval_diag.get(
                        "source_retrieval_elapsed_seconds"
                    ),
                    "web_fetch_count": int(retrieval_diag.get("web_fetch_count", 0)),
                    "web_fallback_count": int(retrieval_diag.get("web_fallback_count", 0)),
                    "youtube_transcript_attempt_count": int(
                        retrieval_diag.get("youtube_transcript_attempt_count", 0)
                    ),
                    "youtube_metadata_only_count": int(
                        retrieval_diag.get("youtube_metadata_only_count", 0)
                    ),
                }
            )
            verified = verified.model_copy(update={"coverage_report": coverage_report})
            if verified.dossier is not None:
                verified = verified.model_copy(
                    update={
                        "dossier": verified.dossier.model_copy(
                            update={"coverage_report": coverage_report}
                        )
                    }
                )
        write_json(paths.research_quality_path, coherence_report)
        self.dependencies.repository.merge_job_metadata(
            request.job_id,
            {
                "research_quality": {
                    "topic_kind": coherence_report.topic_kind,
                    "comparison_subtype": coherence_report.comparison_subtype,
                    "comparison_mode": coherence_report.comparison_mode,
                    "comparison_side_a": coherence_report.comparison_side_a,
                    "comparison_side_b": coherence_report.comparison_side_b,
                    "comparison_sides_confident": (coherence_report.comparison_sides_confident),
                    "comparison_balance_applied": (coherence_report.comparison_balance_applied),
                    "accepted_sources": len(coherence_report.accepted_source_ids),
                    "rejected_sources": len(coherence_report.rejected_source_ids),
                    "topic_safety_coherent": coherence_report.topic_safety_coherent,
                    "source_family_coherent": coherence_report.source_family_coherent,
                    "comparison_balance_ok": coherence_report.comparison_balance_ok,
                    "source_family_counts": coherence_report.source_family_counts,
                    "reliability_tier_counts": coherence_report.reliability_tier_counts,
                    "domain_diversity": coherence_report.domain_diversity,
                    "recent_source_count": coherence_report.recent_source_count,
                    "primary_source_count": coherence_report.primary_source_count,
                    "social_source_count": coherence_report.social_source_count,
                    "named_side_source_count_a": coherence_report.named_side_source_count_a,
                    "named_side_source_count_b": coherence_report.named_side_source_count_b,
                    "generic_context_source_count": (coherence_report.generic_context_source_count),
                    "entity_coverage": coherence_report.entity_coverage,
                    "entity_platform_coverage": coherence_report.entity_platform_coverage,
                    "imbalance_warnings": coherence_report.imbalance_warnings,
                    "classification_warnings": coherence_report.classification_warnings,
                    "failure_category": coherence_report.failure_category,
                    "insufficiency_reason": verified.insufficiency_reason,
                    "accepted_claims": (
                        coverage_report.accepted_claim_count if coverage_report is not None else 0
                    ),
                    "contract_version": (
                        coverage_report.contract_version if coverage_report is not None else None
                    ),
                    "coverage_passed": (
                        coverage_report.coverage_passed if coverage_report is not None else False
                    ),
                    "proceed_with_warnings": (
                        coverage_report.proceed_with_warnings
                        if coverage_report is not None
                        else False
                    ),
                    "advisory_summary": (
                        coverage_report.advisory_summary if coverage_report is not None else None
                    ),
                }
            },
        )
        self._record_stage_diagnostic(
            request.job_id,
            paths,
            diagnostic.model_copy(
                update={
                    "elapsed_seconds": timer.elapsed(),
                    "budget_seconds": self.dependencies.settings.verifier_stage_budget_seconds,
                }
            ),
        )
        repository.replace_claims(request.job_id, verified.claims)
        write_json(paths.research_report_path, verified)
        if verified.dossier is not None:
            write_json(paths.research_dossier_path, verified.dossier)
            write_json(paths.coverage_report_path, verified.dossier.coverage_report)
        elif verified.coverage_report is not None:
            write_json(paths.coverage_report_path, verified.coverage_report)
        write_json(paths.evidence_graph_path, self.dependencies.verifier.last_evidence_graph)
        logger.write(
            "info",
            "Verification completed",
            elapsed_seconds=timer.elapsed(),
            warnings=verified.warnings,
            insufficiency_reason=verified.insufficiency_reason,
            generation_source=diagnostic.source,
        )
        return verified

    def _run_outline_stage(
        self,
        request: PodcastRequest,
        argument_map,
        verified: VerifiedResearch,
        logger: JobLogger,
    ):
        self.dependencies.repository.update_job(request.job_id, stage=JobStage.EPISODE_OUTLINE)
        timer = StageTimer.start(JobStage.EPISODE_OUTLINE)
        outline = self.dependencies.outline_generator.create_outline(
            request,
            argument_map,
            verified,
        )
        logger.write("info", "Outline completed", elapsed_seconds=timer.elapsed())
        return outline

    def _run_framing_stage(
        self,
        request: PodcastRequest,
        verified: VerifiedResearch,
        paths: JobPaths,
        logger: JobLogger,
    ):
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.EDITORIAL_FRAMING)
        evaluation = None
        argument_map = None
        for attempt in range(1, RETRY_BUDGETS["script"] + 1):
            timer = StageTimer.start(JobStage.EDITORIAL_FRAMING)
            try:
                with self._stage_timeout(self.dependencies.settings.script_stage_budget_seconds):
                    argument_map, diagnostic = self.dependencies.framer.frame_with_diagnostic(
                        request,
                        verified,
                    )
            except TimeoutError as exc:
                argument_map = self.dependencies.framer._deterministic_frame(request, verified)
                diagnostic = StageGenerationDiagnostic(
                    stage="editorial_framing",
                    source="fallback",
                    provider="timeout_guard",
                    model_name=getattr(
                        self.dependencies.framer,
                        "_model_name",
                        lambda mode: None,
                    )(request.mode),
                    error_message=str(exc),
                    notes="Model framing exceeded budget and fell back to deterministic framing.",
                    input_summary={"claims": len(verified.claims)},
                )
            self._record_stage_diagnostic(
                request.job_id,
                paths,
                diagnostic.model_copy(
                    update={
                        "attempt": attempt,
                        "elapsed_seconds": timer.elapsed(),
                        "budget_seconds": self.dependencies.settings.script_stage_budget_seconds,
                    }
                ),
            )
            evaluation = self.dependencies.evaluator.evaluate_argument_map(argument_map, verified)
            repository.add_evaluation(request.job_id, "framing", attempt, evaluation)
            write_json(paths.argument_map_json_path, argument_map)
            write_text(paths.argument_map_md_path, render_argument_map_markdown(argument_map))
            logger.write(
                "info",
                "Editorial framing completed",
                attempt=attempt,
                elapsed_seconds=timer.elapsed(),
                passed=evaluation.pass_,
                generation_source=diagnostic.source,
            )
            if evaluation.pass_:
                break
        if argument_map is None or evaluation is None or not evaluation.pass_:
            raise RuntimeError("Editorial framing failed after retries.")
        return argument_map

    def _run_script_stage(
        self,
        request: PodcastRequest,
        argument_map,
        outline,
        verified: VerifiedResearch,
        paths: JobPaths,
        logger: JobLogger,
    ) -> ScriptDocument:
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.SCRIPT_DRAFT)
        evaluation = None
        script = None
        retry_feedback: list[str] = []
        for attempt in range(1, RETRY_BUDGETS["script"] + 1):
            timer = StageTimer.start(JobStage.SCRIPT_DRAFT)
            try:
                with self._stage_timeout(self.dependencies.settings.script_stage_budget_seconds):
                    script, diagnostic = self.dependencies.script_writer.draft_with_diagnostic(
                        request,
                        argument_map,
                        outline,
                        verified,
                        retry_feedback=retry_feedback,
                    )
            except TimeoutError as exc:
                script = self.dependencies.script_writer._deterministic_draft(
                    request,
                    argument_map,
                    outline,
                    verified,
                )
                diagnostic = StageGenerationDiagnostic(
                    stage="script_draft",
                    source="fallback",
                    provider="timeout_guard",
                    model_name=getattr(
                        self.dependencies.script_writer,
                        "_model_name",
                        lambda mode: None,
                    )(request.mode),
                    error_message=str(exc),
                    notes="Model script draft exceeded budget and used deterministic drafting.",
                    input_summary={
                        "claims": len(verified.claims),
                        "beats": len(argument_map.reasoning_beats),
                        "segments": len(outline.segments),
                        "retry_feedback": len(retry_feedback),
                    },
                )
            self._record_stage_diagnostic(
                request.job_id,
                paths,
                diagnostic.model_copy(
                    update={
                        "attempt": attempt,
                        "elapsed_seconds": timer.elapsed(),
                        "budget_seconds": self.dependencies.settings.script_stage_budget_seconds,
                    }
                ),
            )
            evaluation = self.dependencies.evaluator.evaluate_script(script, verified)
            quality_snapshot = script_quality_snapshot(script)
            self._record_quality_diagnostic(
                paths,
                QualityStageDiagnostic(
                    stage="script_draft",
                    attempt=attempt,
                    quality={key: value for key, value in quality_snapshot.items()},
                    evaluation=evaluation,
                ),
            )
            repository.add_evaluation(request.job_id, "script", attempt, evaluation)
            logger.write(
                "info",
                "Script attempt completed",
                attempt=attempt,
                elapsed_seconds=timer.elapsed(),
                passed=evaluation.pass_,
                estimated_minutes=script.estimated_minutes_total,
                generation_source=diagnostic.source,
                script_quality=quality_snapshot,
            )
            if evaluation.pass_:
                break
            retry_feedback = list(dict.fromkeys(evaluation.weak_claims))[:5]
            if script.estimated_minutes_total > 9.5:
                script = self.dependencies.dialogue_editor.tighten_to_cap(request, script, 9.5)
        if script is None or evaluation is None:
            raise RuntimeError("Script generation failed.")
        write_json(paths.script_json_path, script)
        write_text(paths.script_md_path, render_script_markdown(script))
        repository.update_job(request.job_id, stage=JobStage.SCRIPT_EVALUATION)
        placeholder_keys = [""] * len(script.turns)
        repository.replace_script_turns(request.job_id, script.turns, placeholder_keys)
        if not evaluation.pass_:
            raise RuntimeError("Script evaluation failed after retries.")
        return script

    def _run_dialogue_stage(
        self,
        request: PodcastRequest,
        script: ScriptDocument,
        paths: JobPaths,
        logger: JobLogger,
    ) -> ScriptDocument:
        repository = self.dependencies.repository
        repository.update_job(request.job_id, stage=JobStage.DIALOGUE_POLISH)
        polished = script
        evaluation = None
        for attempt in range(1, RETRY_BUDGETS["dialogue"] + 1):
            timer = StageTimer.start(JobStage.DIALOGUE_POLISH)
            try:
                with self._stage_timeout(self.dependencies.settings.dialogue_stage_budget_seconds):
                    polished, diagnostic = self.dependencies.dialogue_editor.polish_with_diagnostic(
                        request,
                        polished,
                    )
            except TimeoutError as exc:
                polished = self.dependencies.dialogue_editor._deterministic_polish(
                    request,
                    polished,
                )
                diagnostic = StageGenerationDiagnostic(
                    stage="dialogue_polish",
                    source="fallback",
                    provider="timeout_guard",
                    model_name=getattr(
                        self.dependencies.dialogue_editor,
                        "_model_name",
                        lambda mode: None,
                    )(request.mode),
                    error_message=str(exc),
                    notes="Dialogue polish exceeded budget and used deterministic tightening.",
                    input_summary={"turns": len(polished.turns)},
                )
            self._record_stage_diagnostic(
                request.job_id,
                paths,
                diagnostic.model_copy(
                    update={
                        "attempt": attempt,
                        "elapsed_seconds": timer.elapsed(),
                        "budget_seconds": self.dependencies.settings.dialogue_stage_budget_seconds,
                    }
                ),
            )
            evaluation = self.dependencies.evaluator.evaluate_dialogue(polished)
            quality_snapshot = script_quality_snapshot(polished)
            self._record_quality_diagnostic(
                paths,
                QualityStageDiagnostic(
                    stage="dialogue_polish",
                    attempt=attempt,
                    quality={key: value for key, value in quality_snapshot.items()},
                    evaluation=evaluation,
                ),
            )
            repository.add_evaluation(request.job_id, "dialogue", attempt, evaluation)
            logger.write(
                "info",
                "Dialogue attempt completed",
                attempt=attempt,
                elapsed_seconds=timer.elapsed(),
                passed=evaluation.pass_,
                estimated_minutes=polished.estimated_minutes_total,
                generation_source=diagnostic.source,
                script_quality=quality_snapshot,
            )
            if evaluation.pass_:
                break
            polished = self.dependencies.dialogue_editor.tighten_to_cap(
                request,
                polished,
                self.dependencies.settings.max_target_length_min,
            )
        if evaluation is None or not evaluation.pass_:
            raise RuntimeError("Dialogue polish failed after retries.")
        write_json(paths.script_json_path, polished)
        write_text(paths.script_md_path, render_script_markdown(polished))
        repository.update_job(request.job_id, stage=JobStage.DIALOGUE_EVALUATION)
        minimum_minutes = float(self.dependencies.settings.min_target_length_min)
        if polished.estimated_minutes_total < minimum_minutes:
            raise InsufficientSourcesError(
                "Verified evidence could only support "
                f"{polished.estimated_minutes_total:.2f} minutes, below the "
                f"{self.dependencies.settings.min_target_length_min}-minute minimum."
            )
        return polished

    def _run_tts_and_finalize(
        self,
        request: PodcastRequest,
        script: ScriptDocument,
        paths: JobPaths,
        logger: JobLogger,
    ) -> ScriptDocument:
        self.dependencies.repository.update_job(request.job_id, stage=JobStage.TTS_RENDER)
        self._release_text_runtime()
        try:
            current_script = script
            max_minutes = float(self.dependencies.settings.max_target_length_min)
            cap_seconds = max_minutes * 60.0
            for attempt in range(1, 4):
                render = self._render_audio(request, current_script, paths, logger)
                if render.duration_seconds <= cap_seconds:
                    return current_script
                logger.write(
                    "warning",
                    "Audio exceeded hard cap",
                    attempt=attempt,
                    duration_seconds=render.duration_seconds,
                    cap_seconds=cap_seconds,
                    provider=render.provider_name,
                )
                if attempt == 3:
                    raise RuntimeError(
                        "Audio exceeded the hard 10-minute cap after tightening attempts."
                    )
                tightened = self.dependencies.dialogue_editor.tighten_to_actual_duration(
                    request,
                    current_script,
                    render.segments,
                    max_minutes=max_minutes,
                )
                if tightened.model_dump(mode="json") == current_script.model_dump(mode="json"):
                    tightened = self.dependencies.dialogue_editor.tighten_to_cap(
                        request,
                        current_script,
                        max_minutes,
                    )
                write_json(paths.script_json_path, tightened)
                write_text(paths.script_md_path, render_script_markdown(tightened))
                current_script = tightened
            return current_script
        finally:
            self._release_tts_runtime()

    def _render_audio(
        self,
        request: PodcastRequest,
        script: ScriptDocument,
        paths: JobPaths,
        logger: JobLogger,
    ) -> AudioRenderResult:
        provider = self._select_tts_provider(request.mode)
        host_a_voice = self.dependencies.voice_library.resolve_for_provider(
            request.host_a_persona_id,
            provider.provider_name,
        )
        host_b_voice = self.dependencies.voice_library.resolve_for_provider(
            request.host_b_persona_id,
            provider.provider_name,
        )
        voice_map = {
            "host_a": host_a_voice.provider_voice_id,
            "host_b": host_b_voice.provider_voice_id,
        }
        self.dependencies.repository.merge_job_metadata(
            request.job_id,
            {
                "host_a_persona_id": request.host_a_persona_id,
                "host_b_persona_id": request.host_b_persona_id,
                "voice_personas": {
                    "host_a": host_a_voice.persona.model_dump(mode="json"),
                    "host_b": host_b_voice.persona.model_dump(mode="json"),
                },
                "voice_assignments": {
                    "host_a": voice_map["host_a"],
                    "host_b": voice_map["host_b"],
                },
                "voice_render_engine": provider.provider_name,
                "voice_profile_versions": {
                    "host_a": host_a_voice.persona.certified_profile_version,
                    "host_b": host_b_voice.persona.certified_profile_version,
                },
            },
        )
        previous_segments = {
            segment.cache_key: segment
            for segment in self.dependencies.repository.get_audio_segments(request.job_id)
        }
        segments_dir = paths.audio_dir / "segments"
        segments_dir.mkdir(parents=True, exist_ok=True)
        rendered_segments: list[AudioSegment] = []
        cache_keys: list[str] = []
        for turn in script.turns:
            voice_id = voice_map["host_a" if turn.speaker == "host_a" else "host_b"]
            persona_id = (
                request.host_a_persona_id if turn.speaker == "host_a" else request.host_b_persona_id
            )
            cache_key = build_turn_cache_key(
                provider.provider_name,
                provider.model_name,
                voice_id,
                turn,
                persona_id=persona_id,
                certified_profile_version=(
                    host_a_voice.persona.certified_profile_version
                    if turn.speaker == "host_a"
                    else host_b_voice.persona.certified_profile_version
                ),
            )
            cache_keys.append(cache_key)
            cached = previous_segments.get(cache_key)
            if cached is not None and Path(cached.wav_path).exists():
                logger.write(
                    "info",
                    "Audio segment cache hit",
                    turn_id=turn.turn_id,
                    speaker=turn.speaker,
                    voice_id=voice_id,
                    duration_seconds=cached.duration_seconds,
                )
                rendered_segments.append(cached)
                continue
            segment_path = segments_dir / f"{turn.turn_id:03d}_{cache_key[:12]}.wav"
            logger.write(
                "info",
                "Audio segment synthesis started",
                turn_id=turn.turn_id,
                speaker=turn.speaker,
                voice_id=voice_id,
                word_count=len(turn.text.split()),
                provider=provider.provider_name,
            )
            started = perf_counter()
            voice_prompt = self.dependencies.voice_library.build_turn_prompt(
                persona_id,
                turn.speaker,
                turn,
            )
            segment = provider.synthesize_turn(
                turn,
                voice_id,
                segment_path,
                voice_prompt=voice_prompt,
                persona_id=persona_id,
                certified_profile_version=(
                    host_a_voice.persona.certified_profile_version
                    if turn.speaker == "host_a"
                    else host_b_voice.persona.certified_profile_version
                ),
            )
            logger.write(
                "info",
                "Audio segment synthesis completed",
                turn_id=turn.turn_id,
                speaker=turn.speaker,
                voice_id=voice_id,
                duration_seconds=segment.duration_seconds,
                elapsed_seconds=round(perf_counter() - started, 3),
            )
            rendered_segments.append(segment)
        self.dependencies.repository.replace_script_turns(request.job_id, script.turns, cache_keys)
        self.dependencies.repository.replace_audio_segments(request.job_id, rendered_segments)
        total_duration = self.dependencies.stitcher.stitch(
            script.turns,
            rendered_segments,
            final_wav_path=paths.final_wav_path,
            final_mp3_path=paths.final_mp3_path,
        )
        write_text(paths.srt_path, build_srt(script.turns, rendered_segments))
        logger.write(
            "info",
            "Audio rendered",
            provider=provider.provider_name,
            duration_seconds=total_duration,
            segment_count=len(rendered_segments),
        )
        self.dependencies.repository.merge_job_metadata(
            request.job_id,
            {
                "final_audio_duration_seconds": total_duration,
                "final_wav_available": False,
            },
        )
        return AudioRenderResult(
            duration_seconds=total_duration,
            segments=rendered_segments,
            provider_name=provider.provider_name,
        )

    def _select_tts_provider(self, mode: str) -> TTSProvider:
        if mode == "fast":
            if (
                self.dependencies.fallback_tts is not None
                and self.dependencies.fallback_tts.healthcheck().available
            ):
                return self.dependencies.fallback_tts
            primary_health = self.dependencies.primary_tts.healthcheck()
            if primary_health.available:
                return self.dependencies.primary_tts
            raise RuntimeError(f"No usable fast TTS provider available: {primary_health.detail}")
        primary_health = self.dependencies.primary_tts.healthcheck()
        if primary_health.available:
            return self.dependencies.primary_tts
        raise RuntimeError(f"Quality TTS is unavailable: {primary_health.detail}")

    def _annotate_runtime_contract(self, verified: VerifiedResearch) -> None:
        reports = []
        if verified.coverage_report is not None:
            reports.append(verified.coverage_report)
        if verified.dossier is not None:
            reports.append(verified.dossier.coverage_report)
        for report in reports:
            report.app_build_id = self.dependencies.runtime_fingerprint.get("app_build_id")
            report.topic_understanding_contract_version = self.dependencies.runtime_fingerprint.get(
                "topic_understanding_contract_version"
            )
            report.stage_contract_version = self.dependencies.runtime_fingerprint.get(
                "stage_contract_version"
            )
            report.runtime_contract_current = True

    def _finalize_manifest(self, job_id: str, paths: JobPaths) -> ArtifactsManifest:
        summary = self.dependencies.repository.get_job_summary(job_id)
        metadata = summary.metadata if summary is not None else {}
        duration_seconds = metadata.get("final_audio_duration_seconds")
        manifest = build_manifest(
            job_id,
            paths,
            metadata=metadata,
            final_audio_duration_seconds=(
                float(duration_seconds) if isinstance(duration_seconds, (float, int)) else None
            ),
        )
        write_json(paths.manifest_path, manifest)
        return manifest

    def _record_stage_diagnostic(
        self,
        job_id: str,
        paths: JobPaths,
        diagnostic: StageGenerationDiagnostic,
    ) -> None:
        if paths.stage_diagnostics_path.exists():
            document = StageDiagnosticsDocument.model_validate_json(
                paths.stage_diagnostics_path.read_text(encoding="utf-8")
            )
        else:
            document = StageDiagnosticsDocument()
        document.stages.append(diagnostic)
        write_json(paths.stage_diagnostics_path, document)
        latest = {item.stage: item.model_dump(mode="json") for item in document.stages}
        self.dependencies.repository.merge_job_metadata(
            job_id,
            {"stage_diagnostics": latest},
        )

    def _record_quality_diagnostic(
        self,
        paths: JobPaths,
        diagnostic: QualityStageDiagnostic,
    ) -> None:
        if paths.quality_report_path.exists():
            document = QualityDiagnosticsDocument.model_validate_json(
                paths.quality_report_path.read_text(encoding="utf-8")
            )
        else:
            document = QualityDiagnosticsDocument()
        document.stages.append(diagnostic)
        write_json(paths.quality_report_path, document)

    @contextmanager
    def _stage_timeout(self, seconds: float | int | None):
        if not seconds or seconds <= 0:
            yield
            return
        if current_thread() is not main_thread() or not hasattr(signal, "SIGALRM"):
            yield
            return

        def _handle_timeout(signum, frame):  # noqa: ARG001
            raise TimeoutError(f"Stage timed out after {seconds} seconds.")

        previous_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, _handle_timeout)
        signal.setitimer(signal.ITIMER_REAL, float(seconds))
        try:
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)

    def _release_text_runtime(self) -> None:
        providers = {
            id(provider): provider
            for provider in (
                getattr(self.dependencies.planner, "text_provider", None),
                getattr(self.dependencies.verifier, "text_provider", None),
                getattr(self.dependencies.script_writer, "text_provider", None),
                getattr(self.dependencies.dialogue_editor, "text_provider", None),
            )
            if provider is not None
        }
        for provider in providers.values():
            release = getattr(provider, "release", None)
            if callable(release):
                release()

    def _release_tts_runtime(self) -> None:
        for provider in (
            self.dependencies.primary_tts,
            self.dependencies.fallback_tts,
        ):
            if provider is None:
                continue
            release = getattr(provider, "release", None)
            if callable(release):
                release()

    @staticmethod
    def _load_script(paths: JobPaths) -> ScriptDocument:
        return ScriptDocument.model_validate_json(
            paths.script_json_path.read_text(encoding="utf-8")
        )


def load_request_from_job_record(record: Any) -> PodcastRequest:
    metadata = dict(getattr(record, "metadata_json", {}) or {})
    voice_personas = metadata.get("voice_personas", {})
    fallback_host_a = (
        str(voice_personas.get("host_a", {}).get("persona_id"))
        if isinstance(voice_personas, dict)
        and isinstance(voice_personas.get("host_a"), dict)
        and voice_personas.get("host_a", {}).get("persona_id")
        else "fixture_host_a"
    )
    fallback_host_b = (
        str(voice_personas.get("host_b", {}).get("persona_id"))
        if isinstance(voice_personas, dict)
        and isinstance(voice_personas.get("host_b"), dict)
        and voice_personas.get("host_b", {}).get("persona_id")
        else "fixture_host_b"
    )
    return PodcastRequest(
        job_id=record.id,
        topic=record.topic,
        target_length_min=record.target_length_min,
        audience=record.audience,
        angle=record.angle,
        host_a_persona_id=str(metadata.get("host_a_persona_id", fallback_host_a)),
        host_b_persona_id=str(metadata.get("host_b_persona_id", fallback_host_b)),
        mode=record.mode,
        language=record.language,
        created_at=record.created_at,
    )
