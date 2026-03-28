from __future__ import annotations

import json
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.core.paths import ensure_job_paths
from app.core.runtime import Runtime
from app.schemas.audio import AudioSegment
from app.schemas.job import ArtifactsManifest, JobStage, JobStatus, JobSummary
from app.schemas.request import CreatePodcastJob
from app.schemas.research import (
    CURRENT_RESEARCH_CONTRACT_VERSION,
    CURRENT_STAGE_CONTRACT_VERSION,
    CURRENT_TOPIC_UNDERSTANDING_VERSION,
    EvidenceClaim,
    ResearchCoverageReport,
    SourceDocument,
    VerifiedResearch,
)
from app.schemas.script import ScriptDocument, ScriptUpdate
from app.schemas.ui import (
    ArtifactLinkView,
    AudioSummaryView,
    DashboardJobCardView,
    EvidenceCardView,
    JobPageView,
    SelectedVoiceView,
    SourceCardView,
    StageStepView,
)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
SOURCE_POLICY_LABEL = "Curated web + news + social (social for corroboration)"

STAGE_METADATA: list[tuple[JobStage, str, str]] = [
    (
        JobStage.REQUEST_INTAKE,
        "Request Intake",
        "Capture the topic, audience, and production mode.",
    ),
    (
        JobStage.TOPIC_UNDERSTANDING,
        "Topic Understanding",
        "Clarify the topic, entities, and likely debate frame before planning.",
    ),
    (
        JobStage.TOPIC_CLASSIFICATION,
        "Topic Classification",
        "Classify the topic domain, freshness, and debate shape before planning begins.",
    ),
    (
        JobStage.RESEARCH_PLANNING,
        "Topic Analysis",
        "Break the topic into subtopics and search intent clusters.",
    ),
    (
        JobStage.PLAN_EVALUATION,
        "Plan Review",
        "Check that the arc is viable before retrieval starts.",
    ),
    (
        JobStage.SOURCE_RETRIEVAL,
        "Source Retrieval",
        "Collect reference, news, official, video, analysis, and social corroboration sources.",
    ),
    (
        JobStage.RESEARCH_EVALUATION,
        "Coverage & Relevance Review",
        "Check whether the source corpus is relevant, rich enough, and safe enough to proceed.",
    ),
    (
        JobStage.EVIDENCE_VERIFICATION,
        "Safety Scrub",
        "Keep unsafe factual narration out, preserve labeled viewpoints, and pass research "
        "forward.",
    ),
    (
        JobStage.EDITORIAL_FRAMING,
        "Editorial Framing",
        "Turn the verified evidence into a thesis, counter-thesis, and debate spine.",
    ),
    (
        JobStage.EPISODE_OUTLINE,
        "Episode Outline",
        "Turn the argument spine into a structured episode arc.",
    ),
    (
        JobStage.SCRIPT_DRAFT,
        "Script Synthesis",
        "Draft the two-host episode in the target tone and runtime band.",
    ),
    (
        JobStage.SCRIPT_EVALUATION,
        "Draft Review",
        "Reject repetitive or weak scripts before dialogue polish.",
    ),
    (
        JobStage.DIALOGUE_POLISH,
        "Dialogue Polish",
        "Sharpen debate, timing, and delivery metadata.",
    ),
    (
        JobStage.DIALOGUE_EVALUATION,
        "Studio Check",
        "Validate runtime, source grounding, and final conversation quality.",
    ),
    (
        JobStage.TTS_RENDER,
        "Voice Rendering",
        "Synthesize the final two-host performance and subtitle tracks.",
    ),
    (
        JobStage.FINALIZATION,
        "Final Mix",
        "Write artifacts, audio masters, diagnostics, and manifest output.",
    ),
]
STAGE_INDEX = {stage: index for index, (stage, _, _) in enumerate(STAGE_METADATA)}
STAGE_LABELS = {stage: label for stage, label, _ in STAGE_METADATA}
STAGE_DETAILS = {stage: detail for stage, _, detail in STAGE_METADATA}
VISIBLE_STAGE_METADATA: list[tuple[JobStage, str, str]] = [
    item for item in STAGE_METADATA if item[0] != JobStage.EDITORIAL_FRAMING
]
VISIBLE_STAGE_INDEX = {stage: index for index, (stage, _, _) in enumerate(VISIBLE_STAGE_METADATA)}


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    runtime: Runtime = request.app.state.runtime
    jobs = runtime.repository.list_jobs()
    dashboard_jobs = [_dashboard_job_card(job, runtime.settings.output_dir) for job in jobs[:6]]
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "fixture_mode": runtime.settings.enable_fixture_mode,
            "jobs": jobs,
            "dashboard_jobs": dashboard_jobs,
            "default_target_length_min": runtime.settings.default_target_length_min,
            "max_target_length_min": runtime.settings.max_target_length_min,
            "default_mode": runtime.settings.default_mode,
            "source_policy_label": SOURCE_POLICY_LABEL,
        },
    )


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(job_id: str, request: Request) -> HTMLResponse:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return templates.TemplateResponse(
        request,
        "job.html",
        {
            "job_id": job_id,
            "job": job,
            "source_policy_label": SOURCE_POLICY_LABEL,
        },
    )


@router.post("/api/jobs")
def create_job(payload: CreatePodcastJob, request: Request) -> dict[str, str]:
    runtime: Runtime = request.app.state.runtime
    try:
        runtime.ensure_mode_ready(payload.mode)
        job_request = runtime.create_job_request(payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    runtime.run_job_async(job_request)
    return {"job_id": job_request.job_id}


@router.get("/api/voices")
def get_voice_catalog(request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    return runtime.voice_catalog().model_dump(mode="json")


@router.post("/api/voices/preview")
def preview_voice(payload: dict[str, object], request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    persona_id = str(payload.get("persona_id", "")).strip()
    mode = str(payload.get("mode", "quality")).strip() or "quality"
    if not persona_id:
        raise HTTPException(status_code=422, detail="persona_id is required.")
    try:
        return runtime.preview_voice(persona_id, mode).model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/api/jobs/delete-all")
def delete_all_jobs(request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        return runtime.delete_all_jobs()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str, request: Request) -> JobSummary:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.get("/api/jobs/{job_id}/research")
def get_research(job_id: str, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    path = ensure_job_paths(
        runtime.settings.output_dir,
        job_id,
        topic=job.topic if job is not None else None,
    ).research_report_path
    if not path.exists():
        raise HTTPException(status_code=404, detail="Research not found.")
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/api/jobs/{job_id}/sources")
def get_sources(job_id: str, request: Request) -> list[dict[str, object]]:
    runtime: Runtime = request.app.state.runtime
    return [source.model_dump(mode="json") for source in runtime.repository.get_sources(job_id)]


@router.get("/api/jobs/{job_id}/script")
def get_script(job_id: str, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    paths = ensure_job_paths(
        runtime.settings.output_dir,
        job_id,
        topic=job.topic if job is not None else None,
    )
    if not paths.script_json_path.exists():
        raise HTTPException(status_code=404, detail="Script not found.")
    script = ScriptDocument.model_validate_json(paths.script_json_path.read_text(encoding="utf-8"))
    markdown = (
        paths.script_md_path.read_text(encoding="utf-8") if paths.script_md_path.exists() else ""
    )
    return {"script": script.model_dump(mode="json"), "markdown": markdown}


@router.get("/api/jobs/{job_id}/view")
def get_job_view(job_id: str, request: Request) -> JobPageView:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return _build_job_view(runtime, job)


@router.delete("/api/jobs/{job_id}")
def delete_job(job_id: str, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        return runtime.delete_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/api/jobs/{job_id}/script")
def update_script(job_id: str, payload: ScriptUpdate, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        script = runtime.update_script(job_id, payload.turns)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"script": script.model_dump(mode="json")}


@router.post("/api/jobs/{job_id}/rerender")
def rerender(job_id: str, request: Request) -> dict[str, str]:
    runtime: Runtime = request.app.state.runtime
    try:
        runtime.rerender_async(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"job_id": job_id}


@router.get("/api/jobs/{job_id}/artifacts")
def get_artifacts(job_id: str, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    path = ensure_job_paths(
        runtime.settings.output_dir,
        job_id,
        topic=job.topic if job is not None else None,
    ).manifest_path
    if not path.exists():
        raise HTTPException(status_code=404, detail="Artifacts not found.")
    return json.loads(path.read_text(encoding="utf-8"))


def _load_coverage_report(path) -> ResearchCoverageReport | None:
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return None
    return ResearchCoverageReport.model_validate(payload)


def _coverage_contract_current(coverage_report: ResearchCoverageReport | None) -> bool:
    return (
        coverage_report is not None
        and coverage_report.contract_version == CURRENT_RESEARCH_CONTRACT_VERSION
    )


def _stale_contract_message() -> str:
    return (
        "This run predates the current evidence contract. Rerun it to evaluate the topic "
        "with the relevance-first gate."
    )


def _stale_runtime_message() -> str:
    return (
        "This run came from a stale server build: the current topic-understanding stage or "
        "runtime fingerprint is missing. Rerun it on the current build."
    )


def _is_contract_message(message: str) -> bool:
    lowered = message.lower()
    return "coverage is still too thin for a rich debate dossier" in lowered or lowered.startswith(
        "proceeding with warnings:"
    )


def _canonical_coverage_for_view(
    paths,
    verified: VerifiedResearch | None,
) -> ResearchCoverageReport | None:
    coverage_report = _load_coverage_report(paths.coverage_report_path)
    if coverage_report is not None:
        return coverage_report
    if verified is not None:
        if verified.coverage_report is not None:
            return verified.coverage_report
        if verified.dossier is not None:
            return verified.dossier.coverage_report
    return None


def _load_manifest(path) -> ArtifactsManifest | None:
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return None
    return ArtifactsManifest.model_validate(payload)


def _has_topic_understanding_diagnostic(path) -> bool:
    if not path.exists():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return False
    stages = payload.get("stages")
    if not isinstance(stages, list):
        return False
    return any(
        isinstance(stage, dict) and stage.get("stage") == JobStage.TOPIC_UNDERSTANDING.value
        for stage in stages
    )


def _runtime_contract_current(
    *,
    paths,
    coverage_report: ResearchCoverageReport | None,
    manifest: ArtifactsManifest | None,
    metadata: dict[str, object] | None = None,
) -> tuple[bool, str | None]:
    if coverage_report is None:
        return False, None
    if not _coverage_contract_current(coverage_report):
        return False, _stale_contract_message()
    manifest_current = (
        manifest is not None
        and manifest.research_contract_version == CURRENT_RESEARCH_CONTRACT_VERSION
        and manifest.topic_understanding_contract_version == CURRENT_TOPIC_UNDERSTANDING_VERSION
        and manifest.stage_contract_version == CURRENT_STAGE_CONTRACT_VERSION
    )
    metadata_runtime = (
        metadata.get("runtime_fingerprint")
        if isinstance(metadata, dict) and isinstance(metadata.get("runtime_fingerprint"), dict)
        else {}
    )
    metadata_current = (
        metadata_runtime.get("research_contract_version") == CURRENT_RESEARCH_CONTRACT_VERSION
        and metadata_runtime.get("topic_understanding_contract_version")
        == CURRENT_TOPIC_UNDERSTANDING_VERSION
        and metadata_runtime.get("stage_contract_version") == CURRENT_STAGE_CONTRACT_VERSION
    )
    topic_understanding_present = paths.topic_understanding_path.exists()
    diagnostics_current = _has_topic_understanding_diagnostic(paths.stage_diagnostics_path)
    if (
        coverage_report.runtime_contract_current
        and (manifest_current or metadata_current)
        and topic_understanding_present
        and diagnostics_current
    ):
        return True, None
    if not topic_understanding_present or not diagnostics_current or not manifest_current:
        return False, _stale_runtime_message()
    return False, _stale_contract_message()


def _grounding_stage_view(
    *,
    paths,
    coverage_report: ResearchCoverageReport | None,
    manifest: ArtifactsManifest | None,
    metadata: dict[str, object] | None = None,
) -> tuple[str, str | None, bool]:
    if coverage_report is None:
        return "pending", None, False
    runtime_current, stale_message = _runtime_contract_current(
        paths=paths,
        coverage_report=coverage_report,
        manifest=manifest,
        metadata=metadata,
    )
    if not runtime_current:
        return "warning", stale_message, False
    if coverage_report.coverage_passed and coverage_report.proceed_with_warnings:
        return "warning", coverage_report.advisory_summary, True
    if coverage_report.coverage_passed:
        return "passed", None, True
    return "failed", coverage_report.insufficiency_reason, True


def _dashboard_job_card(job: JobSummary, output_dir) -> DashboardJobCardView:
    current_stage_label = STAGE_LABELS.get(
        job.current_stage,
        job.current_stage.value.replace("_", " "),
    )
    paths = ensure_job_paths(output_dir, job.job_id, topic=job.topic)
    playable_audio_url = f"/audio/{job.job_id}/final.mp3" if paths.final_mp3_path.exists() else None
    delete_allowed = _job_delete_allowed(job)
    coverage_report = _load_coverage_report(paths.coverage_report_path)
    manifest = _load_manifest(paths.manifest_path)
    grounding_state, grounding_detail, _ = _grounding_stage_view(
        paths=paths,
        coverage_report=coverage_report,
        manifest=manifest,
        metadata=job.metadata,
    )
    warning_preview = job.warnings[0] if job.warnings else job.error_message
    if grounding_state == "warning" and grounding_detail:
        warning_preview = grounding_detail
    voice_personas = job.metadata.get("voice_personas", {})
    voice_pair_label = None
    if isinstance(voice_personas, dict):
        host_a = voice_personas.get("host_a")
        host_b = voice_personas.get("host_b")
        if isinstance(host_a, dict) and isinstance(host_b, dict):
            voice_pair_label = (
                f"{host_a.get('display_name', 'Host Persona A')} · "
                f"{host_b.get('display_name', 'Host Persona B')}"
            )
    return DashboardJobCardView(
        job_id=job.job_id,
        topic=job.topic,
        status=job.status.value,
        status_label=job.status.value.replace("_", " ").title(),
        status_tone=_status_tone(job.status),
        current_stage_label=current_stage_label,
        progress_percent=_job_progress_percent(job),
        warning_count=len(job.warnings),
        warning_preview=warning_preview,
        updated_label=_relative_time_label(job.updated_at),
        voice_pair_label=voice_pair_label,
        playable_audio_url=playable_audio_url,
        delete_allowed=delete_allowed,
        delete_reason=None if delete_allowed else "Running jobs cannot be deleted yet.",
    )


def _build_job_view(runtime: Runtime, job: JobSummary) -> JobPageView:
    paths = ensure_job_paths(runtime.settings.output_dir, job.job_id, topic=job.topic)
    sources = runtime.repository.get_sources(job.job_id)
    claims = runtime.repository.get_claims(job.job_id)
    turns = runtime.repository.get_script_turns(job.job_id)
    evaluations = runtime.repository.get_evaluations(job.job_id)
    segments = runtime.repository.get_audio_segments(job.job_id)

    research_brief = "Source gathering is still in progress."
    research_warnings = list(job.warnings)
    script_markdown = ""
    verified: VerifiedResearch | None = None

    if paths.research_report_path.exists():
        verified = _load_verified_research(paths.research_report_path)
        if verified is not None:
            research_brief = verified.research_brief
            if verified.dossier is not None:
                research_brief = verified.dossier.topic_brief
            research_warnings = list(verified.warnings or job.warnings)
            if not claims:
                claims = verified.claims
    coverage_report = _canonical_coverage_for_view(paths, verified)
    manifest = _load_manifest(paths.manifest_path)
    grounding_stage_state, grounding_stage_detail, contract_current = _grounding_stage_view(
        paths=paths,
        coverage_report=coverage_report,
        manifest=manifest,
        metadata=job.metadata,
    )
    research_quality = job.metadata.get("research_quality", {})
    if not contract_current:
        research_warnings = [
            warning
            for warning in research_warnings
            if isinstance(warning, str) and not _is_contract_message(warning)
        ]
        if grounding_stage_detail and grounding_stage_detail not in research_warnings:
            research_warnings.append(grounding_stage_detail)
    elif coverage_report is not None:
        if (
            not coverage_report.coverage_passed
            and isinstance(coverage_report.insufficiency_reason, str)
            and coverage_report.insufficiency_reason not in research_warnings
        ):
            research_warnings.append(coverage_report.insufficiency_reason)
        if (
            coverage_report.proceed_with_warnings
            and isinstance(coverage_report.advisory_summary, str)
            and coverage_report.advisory_summary not in research_warnings
        ):
            research_warnings.append(coverage_report.advisory_summary)
    if isinstance(research_quality, dict) and coverage_report is None:
        insufficiency_reason = research_quality.get("insufficiency_reason")
        if isinstance(insufficiency_reason, str) and insufficiency_reason not in research_warnings:
            research_warnings.append(insufficiency_reason)
        advisory_summary = research_quality.get("advisory_summary")
        if isinstance(advisory_summary, str) and advisory_summary not in research_warnings:
            research_warnings.append(advisory_summary)
        imbalance_warnings = research_quality.get("imbalance_warnings")
        if isinstance(imbalance_warnings, list):
            for warning in imbalance_warnings:
                if isinstance(warning, str) and warning not in research_warnings:
                    research_warnings.append(warning)
        if (
            research_quality.get("topic_safety_coherent") is False
            and research_quality.get("topic_kind") != "comparison"
        ):
            research_warnings.append(
                "The accepted research corpus stayed too generic or off-topic to narrate safely."
            )
        if (
            research_quality.get("topic_kind") == "comparison"
            and research_quality.get("comparison_balance_applied") is False
            and research_quality.get("comparison_mode") == "product_vs_class"
        ):
            research_warnings.append(
                "The prompt reads more like a product tradeoff debate than a strict "
                "side-by-side comparison; using tradeoff mode."
            )
    if paths.script_md_path.exists():
        script_markdown = paths.script_md_path.read_text(encoding="utf-8")
    if paths.script_json_path.exists():
        script = ScriptDocument.model_validate_json(
            paths.script_json_path.read_text(encoding="utf-8")
        )
        turns = script.turns

    stage_steps = _build_stage_steps(
        job,
        evaluations,
        grounding_stage_state=grounding_stage_state,
        grounding_stage_detail=grounding_stage_detail,
    )
    evidence_cards = _build_evidence_cards(claims, sources, verified)
    source_cards = _build_source_cards(sources)
    artifact_links = _build_artifact_links(job.job_id, paths)
    selected_voices = _build_selected_voices(job)
    audio_summary = _build_audio_summary(
        job.job_id,
        paths.final_mp3_path,
        segments,
        selected_voices,
    )
    console_lines = _read_console_lines(paths.log_path, job)
    delete_allowed = _job_delete_allowed(job)

    return JobPageView(
        job=job,
        stage_steps=stage_steps,
        overall_progress_percent=_job_progress_percent(job),
        grounding_stage_state=grounding_stage_state,
        grounding_stage_detail=grounding_stage_detail,
        app_build_id=(
            manifest.app_build_id
            if manifest is not None
            else coverage_report.app_build_id
            if coverage_report is not None
            else None
        ),
        research_contract_version=(
            manifest.research_contract_version
            if manifest is not None and manifest.research_contract_version
            else coverage_report.contract_version
            if coverage_report is not None
            else None
        ),
        topic_understanding_contract_version=(
            manifest.topic_understanding_contract_version if manifest is not None else None
        ),
        stage_contract_version=manifest.stage_contract_version if manifest is not None else None,
        research_contract_current=contract_current,
        research_brief=research_brief,
        research_warnings=research_warnings,
        evidence_cards=evidence_cards,
        source_cards=source_cards,
        script_turns=turns,
        script_markdown=script_markdown,
        audio_summary=audio_summary,
        artifact_links=artifact_links,
        console_lines=console_lines,
        delete_allowed=delete_allowed,
        delete_reason=None if delete_allowed else "Running jobs cannot be deleted yet.",
        selected_voices=selected_voices,
        source_policy_label=SOURCE_POLICY_LABEL,
    )


def _build_stage_steps(
    job: JobSummary,
    evaluations: list[dict[str, object]],
    *,
    grounding_stage_state: str,
    grounding_stage_detail: str | None,
) -> list[StageStepView]:
    evaluation_by_stage = {item["stage"]: item for item in evaluations}
    visible_current_stage = _visible_stage(job.current_stage)
    current_index = VISIBLE_STAGE_INDEX.get(visible_current_stage, 0)
    steps: list[StageStepView] = []
    for index, (stage, label, detail) in enumerate(VISIBLE_STAGE_METADATA):
        state = "pending"
        if stage in {JobStage.RESEARCH_EVALUATION, JobStage.EVIDENCE_VERIFICATION} and (
            grounding_stage_state == "warning"
        ):
            state = "warning"
        elif (
            job.status in {JobStatus.FAILED, JobStatus.INSUFFICIENT_SOURCES}
            and stage == visible_current_stage
        ):
            state = "failed"
        elif job.status == JobStatus.SUCCEEDED:
            state = "complete"
        elif index < current_index:
            state = "complete"
        elif stage == visible_current_stage and job.status in {JobStatus.QUEUED, JobStatus.RUNNING}:
            state = "active"
        note = _stage_note(
            job,
            stage,
            detail,
            evaluation_by_stage.get(stage.value),
            grounding_stage_state=grounding_stage_state,
            grounding_stage_detail=grounding_stage_detail,
        )
        steps.append(
            StageStepView(
                key=stage.value,
                label=label,
                detail=note,
                state=state,
                progress_percent=(
                    100 if state in {"complete", "warning"} else 82 if state == "active" else 0
                ),
            )
        )
    return steps


def _visible_stage(stage: JobStage) -> JobStage:
    if stage == JobStage.EDITORIAL_FRAMING:
        return JobStage.EPISODE_OUTLINE
    return stage


def _stage_note(
    job: JobSummary,
    stage: JobStage,
    default_detail: str,
    evaluation: dict[str, object] | None,
    *,
    grounding_stage_state: str,
    grounding_stage_detail: str | None,
) -> str:
    if (
        stage in {JobStage.RESEARCH_EVALUATION, JobStage.EVIDENCE_VERIFICATION}
        and grounding_stage_state == "warning"
        and grounding_stage_detail
    ):
        return grounding_stage_detail
    research_quality = job.metadata.get("research_quality", {})
    if (
        job.status in {JobStatus.FAILED, JobStatus.INSUFFICIENT_SOURCES}
        and stage == job.current_stage
    ):
        return job.error_message or "The run stopped at this stage."
    if isinstance(research_quality, dict) and research_quality.get("proceed_with_warnings"):
        advisory_summary = research_quality.get("advisory_summary")
        if (
            isinstance(advisory_summary, str)
            and advisory_summary.strip()
            and stage in {JobStage.RESEARCH_EVALUATION, JobStage.EVIDENCE_VERIFICATION}
        ):
            return advisory_summary.strip()
    if evaluation is not None:
        payload = evaluation.get("payload")
        if isinstance(payload, dict):
            notes = payload.get("notes")
            if isinstance(notes, str) and notes.strip():
                return notes.strip()
            weak_claims = payload.get("weak_claims")
            if isinstance(weak_claims, list) and weak_claims:
                return str(weak_claims[0])
    if stage == job.current_stage and job.status == JobStatus.RUNNING:
        return f"In progress. {default_detail}"
    return default_detail


def _build_evidence_cards(
    claims: list[EvidenceClaim],
    sources: list[SourceDocument],
    verified: VerifiedResearch | None,
) -> list[EvidenceCardView]:
    source_lookup = {source.source_id: source for source in sources}
    sorted_claims = sorted(
        claims,
        key=lambda claim: (
            0 if claim.status == "supported" else 1 if claim.status == "weak" else 2,
            -claim.confidence,
        ),
    )
    cards: list[EvidenceCardView] = []
    for claim in sorted_claims[:6]:
        source_labels = []
        for source_id in claim.supporting_source_ids[:3]:
            source = source_lookup.get(source_id)
            if source is None:
                source_labels.append(source_id.upper())
                continue
            source_labels.append(
                f"{source.platform.upper()} · {source.reliability_tier} · {source.title}"
            )
        cards.append(
            EvidenceCardView(
                claim_id=claim.claim_id,
                claim_text=claim.claim_text,
                card_type="fact",
                group_label="Facts",
                confidence_percent=max(0, min(100, round(claim.confidence * 100))),
                status=claim.status,
                subtopic=claim.subtopic,
                support_reason=claim.support_reason,
                source_labels=source_labels,
            )
        )
    if verified is not None:
        for item in verified.viewpoint_cards[:4]:
            source_labels = []
            for source_id in item.source_ids[:3]:
                source = source_lookup.get(source_id)
                if source is None:
                    source_labels.append(source_id.upper())
                    continue
                source_labels.append(
                    f"{source.platform.upper()} · {source.reliability_tier} · {source.title}"
                )
            cards.append(
                EvidenceCardView(
                    claim_id=item.viewpoint_id,
                    claim_text=item.viewpoint_text,
                    card_type="viewpoint",
                    group_label="Opinions",
                    attribution_text=item.attribution_text,
                    confidence_percent=max(0, min(100, round(item.opinion_confidence * 100))),
                    status=item.signal_strength,
                    subtopic=item.subtopic,
                    support_reason="Speaker opinion. Keep this attributed in the episode.",
                    source_labels=source_labels,
                )
            )
        if verified.dossier is not None:
            for contradiction in verified.dossier.contradictions[:2]:
                source_labels = []
                for source_id in contradiction.source_ids[:3]:
                    source = source_lookup.get(source_id)
                    if source is None:
                        source_labels.append(source_id.upper())
                        continue
                    source_labels.append(
                        f"{source.platform.upper()} · {source.reliability_tier} · {source.title}"
                    )
                cards.append(
                    EvidenceCardView(
                        claim_id=f"contradiction_{len(cards) + 1:02d}",
                        claim_text=contradiction.statement,
                        card_type="contested",
                        group_label="Contested Areas",
                        confidence_percent=60,
                        status="contested",
                        subtopic="Contradiction",
                        support_reason=contradiction.resolution or "Competing frames remain live.",
                        source_labels=source_labels,
                    )
                )
    return cards


def _build_source_cards(sources: list[SourceDocument]) -> list[SourceCardView]:
    sorted_sources = sorted(sources, key=lambda source: source.quality_score, reverse=True)
    cards: list[SourceCardView] = []
    for source in sorted_sources[:10]:
        meta = source.source_kind
        if source.platform == "youtube":
            duration = (
                f"{source.duration_seconds // 60}:{source.duration_seconds % 60:02d}"
                if source.duration_seconds
                else "Transcript"
            )
            channel = source.channel_name or "YouTube source"
            meta = f"{channel} • {duration}"
            if source.transcript_quality == "metadata_only":
                meta += " • metadata only"
        elif source.published_at is not None:
            meta = f"Published {source.published_at.date().isoformat()} • {source.source_kind}"
        elif source.last_updated_at is not None:
            meta = f"Updated {source.last_updated_at.date().isoformat()} • {source.source_kind}"
        if source.domain:
            meta += f" • {source.domain}"
        meta += f" • tier {source.reliability_tier}"
        if source.is_social:
            meta += " • corroboration only"
        if source.is_primary:
            meta += " • primary"
        if source.quality_score < 0.5:
            meta += " • narrow evidence"
        platform_label = {
            "youtube": "YouTube",
            "wikipedia": "Wikipedia",
            "web": "Web Article",
            "official": "Official Source",
            "reddit": "Reddit",
            "bluesky": "Bluesky",
            "mastodon": "Mastodon",
        }.get(source.platform, source.platform.title())
        cards.append(
            SourceCardView(
                source_id=source.source_id,
                title=source.title,
                platform=source.platform,
                platform_label=platform_label,
                source_kind=source.source_kind,
                url=source.url,
                summary=source.summary,
                meta=meta,
                quality_percent=max(0, min(100, round(source.quality_score * 100))),
                acceptance_reasons=list(source.acceptance_reasons),
            )
        )
    return cards


def _build_artifact_links(job_id: str, paths) -> list[ArtifactLinkView]:
    items: list[ArtifactLinkView] = []
    if paths.final_mp3_path.exists():
        items.append(
            ArtifactLinkView(
                label="Open Final Mix",
                href=f"/audio/{job_id}/final.mp3",
                filename=paths.final_mp3_path.name,
                emphasis=True,
            )
        )
    for label, path in [
        ("Topic Understanding", paths.topic_understanding_path),
        ("Topic Classification", paths.topic_classification_path),
        ("Script Markdown", paths.script_md_path),
        ("Research Report", paths.research_report_path),
        ("Research Dossier", paths.research_dossier_path),
        ("Coverage Report", paths.coverage_report_path),
        ("Evidence Graph", paths.evidence_graph_path),
        ("Source Map", paths.sources_json_path),
        ("Source Clusters", paths.source_clusters_path),
        ("Source Fetch Log", paths.source_fetch_log_path),
        ("Research Quality", paths.research_quality_path),
        ("Subtitles", paths.srt_path),
        ("Stage Diagnostics", paths.stage_diagnostics_path),
        ("Quality Report", paths.quality_report_path),
        ("Run Log", paths.log_path),
    ]:
        if path.exists():
            items.append(
                ArtifactLinkView(
                    label=label,
                    href=f"/artifacts/{job_id}/{path.name}",
                    filename=path.name,
                )
            )
    return items


def _build_audio_summary(
    job_id: str,
    final_mp3_path,
    segments: list[AudioSegment],
    selected_voices: SelectedVoiceView,
) -> AudioSummaryView:
    duration = round(sum(segment.duration_seconds for segment in segments), 2) if segments else None
    ready = final_mp3_path.exists()
    persona_pair_label = None
    if selected_voices.host_a_display_name and selected_voices.host_b_display_name:
        persona_pair_label = (
            f"{selected_voices.host_a_display_name} · {selected_voices.host_b_display_name}"
        )
    return AudioSummaryView(
        duration_seconds=duration,
        segment_count=len(segments),
        voice_ids=sorted({segment.voice_id for segment in segments}),
        ready=ready,
        playable_audio_url=f"/audio/{job_id}/final.mp3" if ready else None,
        final_mp3_filename=final_mp3_path.name if ready else None,
        persona_pair_label=persona_pair_label,
    )


def _build_selected_voices(job: JobSummary) -> SelectedVoiceView:
    voice_personas = job.metadata.get("voice_personas", {})
    if not isinstance(voice_personas, dict):
        return SelectedVoiceView()
    host_a = voice_personas.get("host_a")
    host_b = voice_personas.get("host_b")
    return SelectedVoiceView(
        host_a_persona_id=(str(host_a.get("persona_id")) if isinstance(host_a, dict) else None),
        host_a_display_name=(str(host_a.get("display_name")) if isinstance(host_a, dict) else None),
        host_b_persona_id=(str(host_b.get("persona_id")) if isinstance(host_b, dict) else None),
        host_b_display_name=(str(host_b.get("display_name")) if isinstance(host_b, dict) else None),
    )


def _load_verified_research(path) -> VerifiedResearch | None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    has_verified_shape = (
        isinstance(payload, dict)
        and {"claims", "research_brief", "subtopic_syntheses"} <= payload.keys()
    )
    if has_verified_shape:
        return VerifiedResearch.model_validate(payload)
    if isinstance(payload, dict) and "verified_research" in payload:
        return VerifiedResearch.model_validate(payload["verified_research"])
    return None


def _read_console_lines(log_path, job: JobSummary) -> list[str]:
    if log_path.exists():
        lines = [
            line.strip()
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if lines:
            return lines[-6:]
    status_line = f"[status] {job.status.value} @ {job.current_stage.value}"
    warning_lines = [f"[warning] {warning}" for warning in job.warnings[:4]]
    error_lines = [f"[error] {job.error_message}"] if job.error_message else []
    return [status_line, *warning_lines, *error_lines] or [status_line]


def _job_progress_percent(job: JobSummary) -> int:
    current_index = STAGE_INDEX.get(job.current_stage, 0)
    total = len(STAGE_METADATA)
    if job.status == JobStatus.SUCCEEDED:
        return 100
    if job.status in {JobStatus.FAILED, JobStatus.INSUFFICIENT_SOURCES}:
        return round(((current_index + 1) / total) * 100)
    if job.status == JobStatus.RUNNING:
        return round(((current_index + 0.6) / total) * 100)
    return round((current_index / total) * 100)


def _job_delete_allowed(job: JobSummary) -> bool:
    return job.status != JobStatus.RUNNING


def _status_tone(status: JobStatus) -> str:
    if status == JobStatus.SUCCEEDED:
        return "success"
    if status in {JobStatus.FAILED, JobStatus.INSUFFICIENT_SOURCES}:
        return "danger"
    if status == JobStatus.RUNNING:
        return "active"
    return "neutral"


def _relative_time_label(value: datetime) -> str:
    now = datetime.now(UTC)
    delta = now - value.astimezone(UTC)
    seconds = max(1, int(delta.total_seconds()))
    if seconds < 60:
        return "Updated just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"Updated {minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"Updated {hours}h ago"
    days = hours // 24
    return f"Updated {days}d ago"
