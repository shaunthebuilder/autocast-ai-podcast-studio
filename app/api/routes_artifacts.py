from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.core.paths import ensure_job_paths
from app.core.runtime import Runtime

router = APIRouter()


@router.get("/audio/{job_id}/final.mp3")
def audio(job_id: str, request: Request) -> FileResponse:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    path = ensure_job_paths(
        runtime.settings.output_dir,
        job_id,
        topic=job.topic if job is not None else None,
    ).final_mp3_path
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio not found.")
    return FileResponse(path, media_type="audio/mpeg", filename=path.name)


@router.get("/audio/previews/{preview_name}")
def preview_audio(preview_name: str, request: Request) -> FileResponse:
    runtime: Runtime = request.app.state.runtime
    path = runtime.settings.preview_dir / preview_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Preview audio not found.")
    return FileResponse(path, media_type="audio/mpeg", filename=path.name)


@router.get("/artifacts/{job_id}/{artifact_name}")
def artifact(job_id: str, artifact_name: str, request: Request) -> FileResponse:
    runtime: Runtime = request.app.state.runtime
    job = runtime.repository.get_job_summary(job_id)
    paths = ensure_job_paths(
        runtime.settings.output_dir,
        job_id,
        topic=job.topic if job is not None else None,
    )
    allowed: dict[str, Path] = {
        "manifest.json": paths.manifest_path,
        "script.json": paths.script_json_path,
        "script.md": paths.script_md_path,
        "research.json": paths.research_report_path,
        "sources.json": paths.sources_json_path,
        "final.srt": paths.srt_path,
        "stage_diagnostics.json": paths.stage_diagnostics_path,
        "quality.json": paths.quality_report_path,
        "job.log": paths.log_path,
        paths.script_json_path.name: paths.script_json_path,
        paths.script_md_path.name: paths.script_md_path,
        paths.research_report_path.name: paths.research_report_path,
        paths.sources_json_path.name: paths.sources_json_path,
        paths.srt_path.name: paths.srt_path,
        paths.stage_diagnostics_path.name: paths.stage_diagnostics_path,
        paths.quality_report_path.name: paths.quality_report_path,
        paths.log_path.name: paths.log_path,
    }
    if paths.final_wav_path.exists():
        allowed["final.wav"] = paths.final_wav_path
        allowed[paths.final_wav_path.name] = paths.final_wav_path
    artifact_path = allowed.get(artifact_name)
    if artifact_path is None or not artifact_path.exists():
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return FileResponse(artifact_path, filename=artifact_path.name)
