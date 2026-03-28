from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import cast

import typer
import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes_artifacts import router as artifacts_router
from app.api.routes_health import router as health_router
from app.api.routes_jobs import router as jobs_router
from app.api.routes_personas import router as personas_router
from app.core.naming import slugify_topic
from app.core.runtime import build_runtime, cleanup_running_jobs
from app.core.settings import get_settings
from app.schemas.request import CreatePodcastJob
from app.schemas.verification import LiveResearchRunReport, LiveRunReport
from app.services.artifacts.exporter import write_json
from app.services.model_preload import preload_live_models
from app.services.verification.live_suite import (
    run_live_once,
    run_live_research_once,
    verify_live_research_run,
    verify_live_research_suite,
    verify_live_run,
    verify_live_suite,
)

cli = typer.Typer(help="AutoCast podcast studio CLI.")


def create_app() -> FastAPI:
    runtime = build_runtime(recover_running_jobs=True)
    app = FastAPI(title="AutoCast Podcast Studio")
    app.state.runtime = runtime

    @app.on_event("shutdown")
    def _shutdown_runtime() -> None:
        runtime.persona_manager.shutdown()
        for provider in (
            runtime.pipeline.dependencies.primary_tts,
            runtime.pipeline.dependencies.fallback_tts,
        ):
            release = getattr(provider, "release", None)
            if callable(release):
                release()

    app.include_router(health_router)
    app.include_router(jobs_router)
    app.include_router(personas_router)
    app.include_router(artifacts_router)
    app.mount("/static", StaticFiles(directory="app/static"), name="static")
    return app


@cli.command()
def serve() -> None:
    settings = get_settings()
    uvicorn.run(
        "app.main:create_app", factory=True, host="127.0.0.1", port=settings.app_port, reload=False
    )


@cli.command()
def generate(
    topic: str,
    audience: str | None = None,
    angle: str | None = None,
    target_length_min: int | None = None,
    mode: str | None = None,
    host_a_persona_id: str | None = None,
    host_b_persona_id: str | None = None,
) -> None:
    runtime = build_runtime(recover_running_jobs=True)
    payload = CreatePodcastJob(
        topic=topic,
        audience=audience,
        angle=angle,
        host_a_persona_id=host_a_persona_id,
        host_b_persona_id=host_b_persona_id,
        target_length_min=target_length_min or runtime.settings.default_target_length_min,
        mode=(mode or runtime.settings.default_mode),  # type: ignore[arg-type]
    )
    runtime.ensure_mode_ready(payload.mode)
    request = runtime.create_job_request(payload)
    manifest = runtime.run_job_sync(request)
    typer.echo(f"Job: {request.job_id}")
    typer.echo(f"Manifest: {manifest.model_dump_json(indent=2)}")


@cli.command()
def rerender(job_id: str) -> None:
    runtime = build_runtime(recover_running_jobs=True)
    request = runtime.request_for_job(job_id)
    manifest = runtime.pipeline.rerender(request)
    typer.echo(manifest.model_dump_json(indent=2))


@cli.command()
def healthcheck() -> None:
    runtime = build_runtime()
    report = runtime.readiness_report(force=True)
    typer.echo(report.model_dump_json(indent=2))
    if not runtime.settings.enable_fixture_mode and not report.live_ready:
        raise typer.Exit(code=1)


@cli.command()
def purge_jobs() -> None:
    runtime = build_runtime()
    result = runtime.delete_all_jobs()
    typer.echo(json.dumps(result, indent=2))


@cli.command()
def preload_models() -> None:
    settings = get_settings()
    loaded_models = preload_live_models(settings)
    typer.echo("\n".join(loaded_models))


@cli.command(name="verify-live-run")
def verify_live_run_command(
    topic: str,
    launch: str = "cli",
    report_path: Path | None = None,
    port: int | None = None,
) -> None:
    runtime = build_runtime()
    settings = runtime.settings
    path = report_path or (
        settings.output_dir / "acceptance" / f"{slugify_topic(topic)}.smoke.json"
    )
    report = verify_live_run(
        settings,
        topic,
        launch=launch,
        report_path=path,
        port=port or settings.live_ui_port,
    )
    typer.echo(report.model_dump_json(indent=2))
    if not report.clean_success:
        raise typer.Exit(code=1)


@cli.command(name="verify-live-suite")
def verify_live_suite_command() -> None:
    runtime = build_runtime()
    suite = verify_live_suite(runtime.settings, runtime)
    typer.echo(suite.model_dump_json(indent=2))
    if not suite.all_clean_success:
        raise typer.Exit(code=1)


@cli.command(name="verify-live-research-run")
def verify_live_research_run_command(
    topic: str,
    report_path: Path | None = None,
) -> None:
    runtime = build_runtime(research_only=True)
    settings = runtime.settings
    path = report_path or (
        settings.output_dir / "acceptance" / f"{slugify_topic(topic)}.research.json"
    )
    report = verify_live_research_run(runtime, topic, report_path=path)
    typer.echo(report.model_dump_json(indent=2))
    if not report.clean_success:
        raise typer.Exit(code=1)


@cli.command(name="verify-live-research-suite")
def verify_live_research_suite_command() -> None:
    runtime = build_runtime(research_only=True)
    suite = verify_live_research_suite(runtime.settings, runtime)
    typer.echo(suite.model_dump_json(indent=2))
    if not suite.all_clean_success:
        raise typer.Exit(code=1)


@cli.command(name="run-live-once", hidden=True)
def run_live_once_command(
    topic: str,
    launch: str = "cli",
    report_path: Path | None = None,
    port: int = 8124,
) -> None:
    report: LiveRunReport
    if report_path is None:
        raise typer.BadParameter("--report-path is required.")
    runtime = None
    try:
        runtime = build_runtime(recover_running_jobs=True)
        report = run_live_once(runtime, topic, launch=launch, port=port)
    except BaseException as exc:  # noqa: BLE001
        if runtime is not None:
            cleanup_reason = _format_live_run_cleanup_reason(exc)
            cleanup_running_jobs(runtime.settings, cleanup_reason)
        report = LiveRunReport(
            topic=topic,
            launch=cast("str", launch),
            clean_success=False,
            failure_reason=_format_live_run_failure_reason(exc),
        )
        write_json(report_path, report)
        typer.echo(report.model_dump_json(indent=2))
        if isinstance(exc, (typer.Exit, KeyboardInterrupt, SystemExit)):
            raise typer.Exit(code=1) from exc
        raise typer.Exit(code=1) from exc
    write_json(report_path, report)
    typer.echo(report.model_dump_json(indent=2))
    if not report.clean_success:
        raise typer.Exit(code=1)


@cli.command(name="run-live-research-once", hidden=True)
def run_live_research_once_command(
    topic: str,
    report_path: Path | None = None,
) -> None:
    if report_path is None:
        raise typer.BadParameter("--report-path is required.")
    runtime = None
    try:
        runtime = build_runtime(recover_running_jobs=True, research_only=True)
        report = run_live_research_once(runtime, topic)
    except BaseException as exc:  # noqa: BLE001
        if runtime is not None:
            cleanup_reason = _format_live_run_cleanup_reason(exc)
            cleanup_running_jobs(runtime.settings, cleanup_reason)
        report = LiveResearchRunReport(
            topic=topic,
            clean_success=False,
            failure_reason=_format_live_run_failure_reason(exc),
            diagnostics=["endpoint_unavailable"],
        )
        write_json(report_path, report)
        typer.echo(report.model_dump_json(indent=2))
        if isinstance(exc, (typer.Exit, KeyboardInterrupt, SystemExit)):
            _hard_exit(1)
        _hard_exit(1)
    write_json(report_path, report)
    typer.echo(report.model_dump_json(indent=2))
    if not report.clean_success:
        _hard_exit(1)
    _hard_exit(0)


def _format_live_run_failure_reason(exc: BaseException) -> str:
    detail = str(exc).strip()
    if detail:
        return detail
    if isinstance(exc, KeyboardInterrupt):
        return "Live verification interrupted."
    return f"{type(exc).__name__} during live verification."


def _format_live_run_cleanup_reason(exc: BaseException) -> str:
    return f"{_format_live_run_failure_reason(exc)} Cleanup marked in-flight jobs failed."


def _hard_exit(code: int) -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    cli()
