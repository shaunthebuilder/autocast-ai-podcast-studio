from __future__ import annotations

from pathlib import Path

from app.core.naming import contextual_artifact_basename
from app.core.runtime import cleanup_running_jobs
from app.schemas.job import JobStage, JobStatus
from app.schemas.request import CreatePodcastJob


def test_pipeline_uses_contextual_artifact_names(runtime):
    topic = "How container shipping changed global trade"
    request = runtime.create_job_request(CreatePodcastJob(topic=topic, target_length_min=8))

    manifest = runtime.run_job_sync(request)
    expected = contextual_artifact_basename(topic, request.job_id)

    assert manifest.artifact_basename == expected
    assert Path(manifest.final_mp3_path).name.startswith(expected)
    assert Path(manifest.script_json_path).name.startswith(expected)
    assert Path(manifest.topic_understanding_path).name.startswith(expected)
    assert Path(manifest.stage_diagnostics_path).name.startswith(expected)
    assert Path(manifest.quality_report_path).name.startswith(expected)


def test_cleanup_running_jobs_marks_stale_jobs_failed(runtime):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How GPS changed navigation and logistics", target_length_min=8)
    )
    runtime.register_job(request)
    runtime.repository.update_job(
        request.job_id,
        status=JobStatus.RUNNING,
        stage=JobStage.SCRIPT_DRAFT,
    )

    updated = cleanup_running_jobs(runtime.settings, "verification interrupted")
    summary = runtime.repository.get_job_summary(request.job_id)

    assert updated >= 1
    assert summary is not None
    assert summary.status == JobStatus.FAILED
    assert summary.error_message == "verification interrupted"
