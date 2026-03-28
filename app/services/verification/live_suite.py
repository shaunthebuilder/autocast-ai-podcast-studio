from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from app.core.logging import JobLogger
from app.core.naming import contextual_artifact_basename, slugify_topic
from app.core.paths import ensure_job_paths
from app.core.runtime import Runtime, cleanup_running_jobs
from app.core.settings import Settings
from app.schemas.diagnostics import QualityDiagnosticsDocument, StageDiagnosticsDocument
from app.schemas.job import JobStage, JobStatus
from app.schemas.request import CreatePodcastJob
from app.schemas.research import ResearchCoverageReport
from app.schemas.script import ScriptDocument
from app.schemas.verification import (
    LiveResearchRunReport,
    LiveResearchSuiteReport,
    LiveRunReport,
    LiveSuiteReport,
    SubprocessAttemptReport,
)
from app.services.artifacts.exporter import write_json
from app.services.script.analysis import script_quality_snapshot
from app.services.verification.subprocess_runner import SubprocessSpec, run_subprocess_with_retry

DEFAULT_ACCEPTANCE_TOPICS = [
    "How container shipping changed global trade",
    "How the Haber-Bosch process changed agriculture",
    "How GPS changed navigation and logistics",
]
DEFAULT_AUDIENCE = "Curious general listeners who enjoy strong explanatory storytelling."
DEFAULT_ANGLE = "Focus on the mechanism, why it mattered, and one surprising consequence."
DEFAULT_RESEARCH_ACCEPTANCE_TOPICS = [
    "How container shipping changed global trade",
    "OpenAI GPT-5.4 release in March 2026",
    "The Atlantic ceasefire talks in March 2026",
]


def build_live_payload(topic: str, *, target_length_min: int) -> CreatePodcastJob:
    return CreatePodcastJob(
        topic=topic,
        audience=DEFAULT_AUDIENCE,
        angle=DEFAULT_ANGLE,
        target_length_min=target_length_min,
        mode="quality",
    )


def run_live_once(runtime: Runtime, topic: str, *, launch: str, port: int) -> LiveRunReport:
    runtime.ensure_mode_ready("quality")
    if launch == "cli":
        payload = build_live_payload(
            topic,
            target_length_min=runtime.settings.default_target_length_min,
        )
        request = runtime.create_job_request(payload)
        runtime.run_job_sync(request)
        return evaluate_completed_job(runtime, request.job_id, topic=topic, launch=launch)
    if launch == "ui":
        job_id = _run_live_via_ui(runtime.settings, topic, port=port)
        return evaluate_completed_job(runtime, job_id, topic=topic, launch=launch)
    raise ValueError(f"Unsupported live launch mode: {launch}")


def evaluate_completed_job(
    runtime: Runtime, job_id: str, *, topic: str, launch: str
) -> LiveRunReport:
    summary = runtime.repository.get_job_summary(job_id)
    if summary is None:
        return LiveRunReport(
            topic=topic,
            launch=launch,  # type: ignore[arg-type]
            clean_success=False,
            failure_reason="Job record was not found after run completion.",
        )
    try:
        manifest = runtime.load_manifest(job_id)
    except Exception as exc:  # noqa: BLE001
        return LiveRunReport(
            topic=topic,
            launch=launch,  # type: ignore[arg-type]
            clean_success=False,
            job_id=job_id,
            status=summary.status.value,
            current_stage=summary.current_stage.value,
            failure_reason=f"Manifest load failed: {exc}",
            warnings=list(summary.warnings),
        )

    script_path = Path(manifest.script_json_path)
    if not script_path.exists():
        return LiveRunReport(
            topic=topic,
            launch=launch,  # type: ignore[arg-type]
            clean_success=False,
            job_id=job_id,
            status=summary.status.value,
            current_stage=summary.current_stage.value,
            failure_reason="Script artifact was not written.",
            artifact_basename=manifest.artifact_basename,
            warnings=list(summary.warnings),
        )
    script = ScriptDocument.model_validate_json(script_path.read_text(encoding="utf-8"))
    segments = runtime.repository.get_audio_segments(job_id)
    voice_ids = sorted({segment.voice_id for segment in segments})
    metadata = summary.metadata if isinstance(summary.metadata, dict) else {}
    raw_assignments = metadata.get("voice_assignments", {})
    voice_assignments = (
        {str(key): str(value) for key, value in raw_assignments.items()}
        if isinstance(raw_assignments, dict)
        else {}
    )
    raw_personas = metadata.get("voice_personas", {})
    voice_personas = (
        {
            str(key): str(value.get("display_name", value.get("persona_id", "")))
            for key, value in raw_personas.items()
            if isinstance(value, dict)
        }
        if isinstance(raw_personas, dict)
        else {}
    )
    selected_persona_ids = {
        "host_a": (
            str(manifest.host_a_persona_id)
            if manifest.host_a_persona_id
            else str(metadata.get("host_a_persona_id"))
            if metadata.get("host_a_persona_id")
            else str(raw_personas.get("host_a", {}).get("persona_id"))
            if isinstance(raw_personas, dict)
            and isinstance(raw_personas.get("host_a"), dict)
            and raw_personas.get("host_a", {}).get("persona_id")
            else ""
        ),
        "host_b": (
            str(manifest.host_b_persona_id)
            if manifest.host_b_persona_id
            else str(metadata.get("host_b_persona_id"))
            if metadata.get("host_b_persona_id")
            else str(raw_personas.get("host_b", {}).get("persona_id"))
            if isinstance(raw_personas, dict)
            and isinstance(raw_personas.get("host_b"), dict)
            and raw_personas.get("host_b", {}).get("persona_id")
            else ""
        ),
    }
    selected_persona_ids = {
        slot: persona_id for slot, persona_id in selected_persona_ids.items() if persona_id
    }
    raw_profile_versions = (
        manifest.voice_profile_versions
        if isinstance(manifest.voice_profile_versions, dict) and manifest.voice_profile_versions
        else metadata.get("voice_profile_versions", {})
    )
    voice_profile_versions = (
        {
            str(key): int(value)
            for key, value in raw_profile_versions.items()
            if isinstance(value, (int, float))
        }
        if isinstance(raw_profile_versions, dict)
        else {}
    )
    metadata_voice_render_engine = metadata.get("voice_render_engine")
    voice_render_engine = manifest.voice_render_engine or (
        str(metadata_voice_render_engine) if metadata_voice_render_engine else None
    )
    expected_voice_ids = sorted(selected_persona_ids.values())
    expected_render_engine = (
        "fixture_tts" if runtime.settings.enable_fixture_mode else "chatterbox_mlx_final"
    )
    voice_contract_ok = len(expected_voice_ids) == 2 and sorted(voice_ids) == expected_voice_ids
    profile_version_contract_ok = all(
        isinstance(voice_profile_versions.get(slot), int)
        and voice_profile_versions.get(slot, 0) >= 1
        for slot in ("host_a", "host_b")
    )
    render_engine_ok = voice_render_engine == expected_render_engine
    final_mp3_path = Path(manifest.final_mp3_path)
    duration_seconds = manifest.final_audio_duration_seconds
    if duration_seconds is None and final_mp3_path.exists():
        duration_seconds = runtime.pipeline.dependencies.stitcher.probe_duration(final_mp3_path)
    diagnostics = (
        StageDiagnosticsDocument.model_validate_json(
            Path(manifest.stage_diagnostics_path).read_text(encoding="utf-8")
        )
        if Path(manifest.stage_diagnostics_path).exists()
        else StageDiagnosticsDocument()
    )
    stage_sources = {item.stage: item.source for item in diagnostics.stages}
    fallback_stages = [item.stage for item in diagnostics.stages if item.source != "model"]
    quality = script_quality_snapshot(script)
    expected_basename = contextual_artifact_basename(topic, job_id)
    named_paths = {
        "research_plan": manifest.research_plan_path,
        "research_report": manifest.research_report_path,
        "argument_map_json": manifest.argument_map_json_path,
        "argument_map_md": manifest.argument_map_md_path,
        "sources": manifest.sources_json_path,
        "script_json": manifest.script_json_path,
        "script_md": manifest.script_md_path,
        "final_wav": manifest.final_wav_path,
        "final_mp3": manifest.final_mp3_path,
        "srt": manifest.srt_path,
        "stage_diagnostics": manifest.stage_diagnostics_path,
        "quality_report": manifest.quality_report_path,
        "logs": manifest.logs_path,
    }
    contextual_filenames_ok = all(
        Path(path).name.startswith(expected_basename) for path in named_paths.values()
    )
    critical_model_ok = all(
        stage_sources.get(stage) == "model" for stage in ("script_draft", "dialogue_polish")
    )
    clean_success = (
        summary.status == JobStatus.SUCCEEDED
        and duration_seconds is not None
        and duration_seconds <= 600
        and voice_contract_ok
        and profile_version_contract_ok
        and render_engine_ok
        and contextual_filenames_ok
        and quality.get("repeated_turn_count", 1) == 0
        and float(quality.get("unique_turn_ratio", 0.0)) >= 0.95
        and int(quality.get("generic_filler_turns", 1)) == 0
        and int(quality.get("generic_analogy_turns", 1)) == 0
        and int(quality.get("artifact_turn_count", 1)) == 0
        and bool(quality.get("opening_hook_present", False))
        and bool(quality.get("closing_payoff_present", False))
        and bool(quality.get("closing_aftertaste_present", False))
        and bool(quality.get("counterargument_present", False))
        and bool(quality.get("early_counterpressure_present", False))
        and bool(quality.get("stakes_present", False))
        and bool(quality.get("reversal_present", False))
        and bool(quality.get("host_role_alignment_ok", False))
        and int(quality.get("challenge_rebuttal_pairs", 0)) >= 1
        and float(quality.get("host_a_challenge_ratio", 0.0)) >= 0.4
        and float(quality.get("host_b_rebuttal_ratio", 0.0)) >= 0.4
        and int(quality.get("debate_turn_count", 0)) >= 3
        and float(quality.get("argument_beat_coverage", 0.0)) >= 0.5
        and float(quality.get("reasoning_chain_score", 0.0)) >= 0.75
        and float(quality.get("source_group_diversity", 0.0)) >= 0.3
        and critical_model_ok
    )
    failure_reason = None
    if not clean_success:
        reasons: list[str] = []
        if summary.status != JobStatus.SUCCEEDED:
            reasons.append(f"job_status={summary.status.value}")
        if duration_seconds is None:
            reasons.append("missing_final_audio")
        elif duration_seconds > 600:
            reasons.append(f"duration_seconds={duration_seconds}")
        if not voice_contract_ok:
            reasons.append(f"selected_persona_ids={selected_persona_ids}; voice_ids={voice_ids}")
        if not profile_version_contract_ok:
            reasons.append(f"voice_profile_versions={voice_profile_versions}")
        if not render_engine_ok:
            reasons.append(f"voice_render_engine={voice_render_engine}")
        if not contextual_filenames_ok:
            reasons.append("contextual_filenames=false")
        if not critical_model_ok:
            reasons.append(f"critical_stage_sources={stage_sources}")
        if quality.get("repeated_turn_count", 1) != 0:
            reasons.append("repeated_turns")
        if float(quality.get("unique_turn_ratio", 0.0)) < 0.95:
            reasons.append(f"unique_turn_ratio={quality.get('unique_turn_ratio')}")
        if int(quality.get("generic_filler_turns", 1)) != 0:
            reasons.append("generic_filler")
        if int(quality.get("generic_analogy_turns", 1)) != 0:
            reasons.append("generic_analogy")
        if int(quality.get("artifact_turn_count", 1)) != 0:
            reasons.append("artifact_turns")
        if not bool(quality.get("opening_hook_present", False)):
            reasons.append("opening_hook_missing")
        if not bool(quality.get("closing_payoff_present", False)):
            reasons.append("closing_payoff_missing")
        if not bool(quality.get("closing_aftertaste_present", False)):
            reasons.append("closing_aftertaste_missing")
        if not bool(quality.get("counterargument_present", False)):
            reasons.append("counterargument_missing")
        if not bool(quality.get("early_counterpressure_present", False)):
            reasons.append("counterpressure_missing")
        if not bool(quality.get("stakes_present", False)):
            reasons.append("stakes_missing")
        if not bool(quality.get("reversal_present", False)):
            reasons.append("reversal_missing")
        if not bool(quality.get("host_role_alignment_ok", False)):
            reasons.append("host_role_alignment_weak")
        if int(quality.get("challenge_rebuttal_pairs", 0)) < 1:
            reasons.append("challenge_rebuttal_missing")
        if float(quality.get("host_a_challenge_ratio", 0.0)) < 0.4:
            reasons.append("host_a_not_pressing")
        if float(quality.get("host_b_rebuttal_ratio", 0.0)) < 0.4:
            reasons.append("host_b_not_rebutting")
        if int(quality.get("debate_turn_count", 0)) < 3:
            reasons.append("debate_too_soft")
        if float(quality.get("argument_beat_coverage", 0.0)) < 0.5:
            reasons.append("argument_beat_coverage_weak")
        if float(quality.get("reasoning_chain_score", 0.0)) < 0.75:
            reasons.append("reasoning_chain_weak")
        if float(quality.get("source_group_diversity", 0.0)) < 0.3:
            reasons.append(f"source_group_diversity={quality.get('source_group_diversity')}")
        failure_reason = "; ".join(reasons) or summary.error_message

    return LiveRunReport(
        topic=topic,
        launch=launch,  # type: ignore[arg-type]
        clean_success=clean_success,
        job_id=job_id,
        status=summary.status.value,
        current_stage=summary.current_stage.value,
        failure_reason=failure_reason,
        duration_seconds=duration_seconds,
        voice_ids=voice_ids,
        selected_persona_ids=selected_persona_ids,
        voice_assignments=voice_assignments,
        voice_personas=voice_personas,
        voice_profile_versions=voice_profile_versions,
        voice_render_engine=voice_render_engine,
        script_quality={key: value for key, value in quality.items()},
        stage_sources=stage_sources,
        fallback_stages=fallback_stages,
        contextual_filenames_ok=contextual_filenames_ok,
        artifact_basename=manifest.artifact_basename,
        artifact_paths=named_paths,
        opening_excerpt="\n".join(turn.text for turn in script.turns[:2]),
        closing_excerpt="\n".join(turn.text for turn in script.turns[-2:]),
        warnings=list(summary.warnings),
    )


def verify_live_run(
    settings: Settings,
    topic: str,
    *,
    launch: str,
    report_path: Path,
    port: int,
) -> LiveRunReport:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    if report_path.exists():
        report_path.unlink()
    command = [
        sys.executable,
        "-m",
        "app.main",
        "run-live-once",
        topic,
        "--launch",
        launch,
        "--report-path",
        str(report_path),
        "--port",
        str(port),
    ]
    spec = SubprocessSpec(
        command=command,
        cwd=Path.cwd(),
        env=os.environ.copy(),
        timeout_seconds=settings.live_run_timeout_seconds,
    )
    attempts = run_subprocess_with_retry(
        spec,
        retry_count=settings.verification_retry_count,
        on_retry=lambda attempt: cleanup_running_jobs(
            settings,
            (
                "Verification retry after "
                f"{attempt.status} (returncode={attempt.returncode}) on attempt {attempt.attempt}."
            ),
        ),
    )
    report = _load_or_synthesize_report(report_path, topic=topic, launch=launch, attempts=attempts)
    report.process_attempts = attempts
    write_json(report_path, report)
    return report


def verify_live_suite(settings: Settings, runtime: Runtime) -> LiveSuiteReport:
    readiness = runtime.readiness_report(force=True)
    report_path = settings.output_dir / "acceptance" / "live_suite_report.json"
    reports: list[LiveRunReport] = []
    for index, topic in enumerate(DEFAULT_ACCEPTANCE_TOPICS):
        launch = "ui" if index == 0 else "cli"
        single_path = settings.output_dir / "acceptance" / f"{slugify_topic(topic)}__{launch}.json"
        port = settings.live_ui_port + index
        reports.append(
            verify_live_run(settings, topic, launch=launch, report_path=single_path, port=port)
        )
    suite = LiveSuiteReport(
        live_ready=readiness.live_ready,
        all_clean_success=all(report.clean_success for report in reports),
        report_path=str(report_path),
        run_reports=reports,
        checks=[
            "healthcheck",
            "three_live_quality_runs",
            "one_ui_run",
            "contextual_artifact_names",
            "selected_persona_contract",
            "voice_profile_versions",
            "voice_render_engine",
            "model_only_critical_writing_stages",
        ],
    )
    write_json(report_path, suite)
    return suite


def run_live_research_once(runtime: Runtime, topic: str) -> LiveResearchRunReport:
    try:
        runtime.ensure_research_ready()
    except Exception as exc:  # noqa: BLE001
        return LiveResearchRunReport(
            topic=topic,
            clean_success=False,
            status=JobStatus.FAILED.value,
            failure_reason=str(exc),
            diagnostics=["endpoint_unavailable"],
        )
    payload = build_live_payload(
        topic,
        target_length_min=runtime.settings.default_target_length_min,
    )
    request = runtime.create_job_request(payload)
    runtime.register_job(request)
    paths = ensure_job_paths(runtime.settings.output_dir, request.job_id, topic=request.topic)
    logger = JobLogger(paths.log_path)
    write_json(paths.request_path, request)
    write_json(paths.stage_diagnostics_path, StageDiagnosticsDocument())
    write_json(paths.quality_report_path, QualityDiagnosticsDocument())
    runtime.repository.update_job(
        request.job_id,
        status=JobStatus.RUNNING,
        stage=JobStage.REQUEST_INTAKE,
    )
    try:
        plan = runtime.pipeline._run_plan_stage(request, paths, logger)  # noqa: SLF001
        executor = runtime.pipeline.dependencies.research_executor
        original_transcript_setting = executor.settings.research_youtube_transcripts_enabled
        executor.settings.research_youtube_transcripts_enabled = False
        try:
            sources, coherence_report = runtime.pipeline._run_research_stage(  # noqa: SLF001
                request,
                plan,
                paths,
                logger,
            )
        finally:
            executor.settings.research_youtube_transcripts_enabled = original_transcript_setting
        verifier = runtime.pipeline.dependencies.verifier
        original_model_generation = verifier.enable_model_generation
        verifier.enable_model_generation = False
        try:
            verified = runtime.pipeline._run_verification_stage(  # noqa: SLF001
                request,
                plan,
                sources,
                coherence_report,
                paths,
                logger,
            )
        finally:
            verifier.enable_model_generation = original_model_generation
        coverage_report = verified.coverage_report or (
            verified.dossier.coverage_report if verified.dossier is not None else None
        )
        coverage_passed = bool(coverage_report and coverage_report.coverage_passed)
        status = JobStatus.SUCCEEDED if coverage_passed else JobStatus.INSUFFICIENT_SOURCES
        runtime.repository.update_job(
            request.job_id,
            status=status,
            stage=JobStage.FINALIZATION,
            warnings=verified.warnings,
            error_message=(
                coverage_report.insufficiency_reason
                if coverage_report is not None
                else verified.insufficiency_reason
            ),
            finished=True,
        )
    except Exception as exc:  # noqa: BLE001
        runtime.repository.update_job(
            request.job_id,
            status=JobStatus.FAILED,
            stage=JobStage.EVIDENCE_VERIFICATION,
            error_message=str(exc),
            finished=True,
        )
        return LiveResearchRunReport(
            topic=topic,
            clean_success=False,
            job_id=request.job_id,
            status=JobStatus.FAILED.value,
            failure_reason=str(exc),
            diagnostics=["endpoint_unavailable"],
        )
    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    dossier_path = paths.research_dossier_path
    coverage_path = paths.coverage_report_path
    coverage = _load_coverage_report(coverage_path)
    diagnostics = _build_live_research_diagnostics(
        paths.source_fetch_log_path,
        coverage,
        summary.error_message,
    )
    clean_success = (
        summary.status == JobStatus.SUCCEEDED and coverage is not None and coverage.coverage_passed
    )
    failure_reason = (
        None
        if clean_success
        else summary.error_message
        or (coverage.insufficiency_reason if coverage is not None else None)
    )
    return LiveResearchRunReport(
        topic=topic,
        clean_success=clean_success,
        job_id=request.job_id,
        status=summary.status.value,
        failure_reason=str(failure_reason) if failure_reason else None,
        coverage_passed=bool(coverage and coverage.coverage_passed),
        proceed_with_warnings=bool(coverage and coverage.proceed_with_warnings),
        advisory_summary=coverage.advisory_summary if coverage is not None else None,
        accepted_source_count=coverage.accepted_source_count if coverage is not None else 0,
        source_family_count=len(coverage.source_family_counts) if coverage is not None else 0,
        domain_diversity=coverage.domain_diversity if coverage is not None else 0,
        recent_source_count=coverage.recent_source_count if coverage is not None else 0,
        non_social_tier_ab_count=coverage.non_social_tier_ab_count if coverage is not None else 0,
        contradiction_count=coverage.contradiction_count if coverage is not None else 0,
        claim_card_count=coverage.claim_card_count if coverage is not None else 0,
        viewpoint_source_count=(
            coverage.viewpoint_coverage.source_count if coverage is not None else 0
        ),
        viewpoint_card_count=(
            coverage.viewpoint_coverage.card_count if coverage is not None else 0
        ),
        viewpoint_coverage_passed=(
            coverage.viewpoint_coverage.coverage_passed if coverage is not None else False
        ),
        source_retrieval_elapsed_seconds=(
            coverage.source_retrieval_elapsed_seconds if coverage is not None else None
        ),
        coverage_evaluation_elapsed_seconds=(
            coverage.coverage_evaluation_elapsed_seconds if coverage is not None else None
        ),
        web_fetch_count=coverage.web_fetch_count if coverage is not None else 0,
        web_fallback_count=coverage.web_fallback_count if coverage is not None else 0,
        youtube_transcript_attempt_count=(
            coverage.youtube_transcript_attempt_count if coverage is not None else 0
        ),
        youtube_metadata_only_count=(
            coverage.youtube_metadata_only_count if coverage is not None else 0
        ),
        thresholds=(
            coverage.thresholds if coverage is not None else ResearchCoverageReport().thresholds
        ),
        artifact_paths={
            "research_plan": str(paths.research_plan_path),
            "sources": str(paths.sources_json_path),
            "research_report": str(paths.research_report_path),
            "research_dossier": str(dossier_path),
            "coverage_report": str(coverage_path),
            "evidence_graph": str(paths.evidence_graph_path),
        },
        warnings=list(summary.warnings),
        diagnostics=diagnostics,
    )


def verify_live_research_run(
    runtime: Runtime,
    topic: str,
    *,
    report_path: Path,
) -> LiveResearchRunReport:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    if report_path.exists():
        report_path.unlink()
    command = [
        sys.executable,
        "-m",
        "app.main",
        "run-live-research-once",
        topic,
        "--report-path",
        str(report_path),
    ]
    spec = SubprocessSpec(
        command=command,
        cwd=Path.cwd(),
        env=os.environ.copy(),
        timeout_seconds=runtime.settings.live_run_timeout_seconds,
    )
    attempts = run_subprocess_with_retry(
        spec,
        retry_count=runtime.settings.verification_retry_count,
        on_retry=lambda attempt: cleanup_running_jobs(
            runtime.settings,
            (
                "Research verification retry after "
                f"{attempt.status} (returncode={attempt.returncode}) on attempt {attempt.attempt}."
            ),
        ),
    )
    report = _load_or_synthesize_research_report(report_path, topic=topic, attempts=attempts)
    report.process_attempts = attempts
    report.artifact_paths["acceptance_report"] = str(report_path)
    write_json(report_path, report)
    return report


def verify_live_research_suite(settings: Settings, runtime: Runtime) -> LiveResearchSuiteReport:
    research_ready, readiness_detail = _research_ready(runtime)
    report_path = settings.output_dir / "acceptance" / "live_research_suite_report.json"
    reports: list[LiveResearchRunReport] = []
    for topic in DEFAULT_RESEARCH_ACCEPTANCE_TOPICS:
        single_path = settings.output_dir / "acceptance" / f"{slugify_topic(topic)}__research.json"
        reports.append(verify_live_research_run(runtime, topic, report_path=single_path))
    suite = LiveResearchSuiteReport(
        live_ready=research_ready,
        all_clean_success=all(report.clean_success for report in reports),
        report_path=str(report_path),
        run_reports=reports,
        checks=[
            "research_planning",
            "multi_source_retrieval",
            "dossier_generation",
            "coverage_thresholds",
            readiness_detail,
        ],
    )
    write_json(report_path, suite)
    return suite


def _load_or_synthesize_report(
    report_path: Path,
    *,
    topic: str,
    launch: str,
    attempts: list[SubprocessAttemptReport],
) -> LiveRunReport:
    if report_path.exists():
        return LiveRunReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    last = attempts[-1]
    return LiveRunReport(
        topic=topic,
        launch=launch,  # type: ignore[arg-type]
        clean_success=False,
        failure_reason=(
            f"Live run did not produce a report. status={last.status}, returncode={last.returncode}"
        ),
        process_attempts=attempts,
    )


def _load_or_synthesize_research_report(
    report_path: Path,
    *,
    topic: str,
    attempts: list[SubprocessAttemptReport],
) -> LiveResearchRunReport:
    if report_path.exists():
        return LiveResearchRunReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    last = attempts[-1]
    return LiveResearchRunReport(
        topic=topic,
        clean_success=False,
        failure_reason=(
            "Live research run did not produce a report. "
            f"status={last.status}, returncode={last.returncode}"
        ),
        diagnostics=["endpoint_unavailable"],
        process_attempts=attempts,
    )


def _load_coverage_report(path: Path) -> ResearchCoverageReport | None:
    if not path.exists():
        return None
    return ResearchCoverageReport.model_validate_json(path.read_text(encoding="utf-8"))


def _build_live_research_diagnostics(
    fetch_log_path: Path,
    coverage: ResearchCoverageReport | None,
    error_message: str | None,
) -> list[str]:
    diagnostics: list[str] = []
    if error_message and any(
        marker in error_message.lower()
        for marker in ("timeout", "connection", "unavailable", "not ready", "http")
    ):
        diagnostics.append("endpoint_unavailable")
    if fetch_log_path.exists():
        fetch_log = json.loads(fetch_log_path.read_text(encoding="utf-8"))
        statuses = {str(item.get("status")) for item in fetch_log if isinstance(item, dict)}
        if "error" in statuses:
            diagnostics.append("endpoint_unavailable")
        if statuses & {"rejected_extraction", "rejected_short"}:
            diagnostics.append("extractor_failure")
    if coverage is not None:
        for shortfall in coverage.blocking_shortfalls:
            if shortfall in {
                "accepted_sources",
                "tier_ab_non_social",
            }:
                diagnostics.append("coverage_shortfall")
            elif shortfall == "recent_sources":
                diagnostics.append("recency_shortfall")
            elif shortfall == "contradictions":
                diagnostics.append("contradiction_shortfall")
            elif shortfall == "primary_sources":
                diagnostics.append("primary_source_shortfall")
            elif shortfall in {"critical_viewpoints", "agreement_points", "disagreement_points"}:
                diagnostics.append("coverage_shortfall")
            elif shortfall in {"claim_cards", "accepted_claims", "social_only_supported_claims"}:
                diagnostics.append("claim_support_shortfall")
            elif shortfall == "recent_non_social_sources":
                diagnostics.append("recency_shortfall")
            elif shortfall in {"comparison_balance", "off_topic_corpus"}:
                diagnostics.append("coverage_shortfall")
        for shortfall in coverage.viewpoint_shortfalls:
            if shortfall in {"viewpoint_sources", "viewpoint_cards", "viewpoint_attribution"}:
                diagnostics.append("viewpoint_coverage_shortfall")
        if coverage.proceed_with_warnings:
            diagnostics.append("advisory_warning")
    return list(dict.fromkeys(diagnostics))


def _research_ready(runtime: Runtime) -> tuple[bool, str]:
    try:
        runtime.ensure_research_ready()
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    return True, "research_readiness"


def _run_live_via_ui(settings: Settings, topic: str, *, port: int) -> str:
    env = os.environ.copy()
    env.update({"APP_PORT": str(port)})
    server = subprocess.Popen(
        [sys.executable, "-m", "app.main", "serve"],
        cwd=Path.cwd(),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_for_server(base_url, timeout_seconds=120)
        return _submit_ui_job(base_url, topic)
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=15)


def _wait_for_server(base_url: str, *, timeout_seconds: int) -> None:
    import httpx

    started = time.monotonic()
    while time.monotonic() - started < timeout_seconds:
        try:
            response = httpx.get(base_url, timeout=2.0)
        except Exception:  # noqa: BLE001
            time.sleep(1.0)
            continue
        if response.status_code == 200:
            return
        time.sleep(1.0)
    raise RuntimeError(f"Server did not become ready at {base_url} in time.")


def _submit_ui_job(base_url: str, topic: str) -> str:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_function(
            """
            () => {
              const target = document.querySelector('#health-status');
              if (!target) return false;
              const text = (target.textContent || '').trim();
              return text.length > 0 && !text.includes('Checking live readiness');
            }
            """,
            timeout=180000,
        )
        page.fill('input[name="topic"]', topic)
        page.fill('input[name="audience"]', DEFAULT_AUDIENCE)
        page.fill('input[name="angle"]', DEFAULT_ANGLE)
        page.select_option('select[name="mode"]', "quality")
        page.click('button[type="submit"]')
        page.wait_for_url("**/jobs/*", timeout=120000)
        job_url = page.url
        page.wait_for_function(
            "() => document.querySelector('#job-status')?.textContent?.includes('succeeded')",
            timeout=1500000,
        )
        page.wait_for_selector("#audio-player", timeout=20000)
        page.wait_for_selector("#artifact-links a", timeout=20000)
        browser.close()
    parsed = urlparse(job_url)
    job_id = parsed.path.rstrip("/").split("/")[-1]
    if not job_id:
        raise RuntimeError("UI run completed but job id could not be parsed from the URL.")
    return job_id
