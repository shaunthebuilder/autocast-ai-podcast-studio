from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.paths import ensure_job_paths
from app.main import create_app
from app.schemas.diagnostics import StageDiagnosticsDocument, StageGenerationDiagnostic
from app.schemas.job import JobStage, JobStatus
from app.schemas.request import CreatePodcastJob
from app.schemas.research import (
    CURRENT_RESEARCH_CONTRACT_VERSION,
    CURRENT_STAGE_CONTRACT_VERSION,
    CURRENT_TOPIC_UNDERSTANDING_VERSION,
    ResearchCoverageReport,
)
from app.services.artifacts.exporter import write_json
from app.services.artifacts.manifest import build_manifest


def _client_for_runtime(runtime, monkeypatch) -> TestClient:
    monkeypatch.setattr("app.main.build_runtime", lambda recover_running_jobs=True: runtime)
    return TestClient(create_app())


def _wait_for_persona_job_completion(client: TestClient, job_id: int) -> dict[str, object]:
    for _ in range(80):
        response = client.get(f"/api/persona-jobs/{job_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in {"completed", "failed"}:
            return payload
        time.sleep(0.05)
    raise AssertionError(f"Persona job {job_id} did not finish in time.")


def test_dashboard_renders_liquid_glass_sections(runtime, monkeypatch):
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.get("/")

    assert response.status_code == 200
    assert "System Readiness" in response.text
    assert "Configure New Episode" in response.text
    assert "Persona Studio" in response.text
    assert "Recent Jobs" in response.text
    assert "Live Stack" in response.text
    assert "Host Persona A" in response.text
    assert "Host Persona B" in response.text
    assert "Curated web + news + social (social for corroboration)" in response.text
    assert "Deploy to Spotify" not in response.text
    assert "JSTOR" not in response.text


def test_job_page_and_view_endpoint_adapt_reference_to_product(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )
    runtime.run_job_sync(request)
    client = _client_for_runtime(runtime, monkeypatch)

    page = client.get(f"/jobs/{request.job_id}")
    view = client.get(f"/api/jobs/{request.job_id}/view")

    assert page.status_code == 200
    assert "Safety Scrub and Viewpoints" in page.text
    assert "Raw Source Library" in page.text
    assert "Audio Master" in page.text
    assert "Deploy to Spotify" not in page.text
    assert view.status_code == 200
    payload = view.json()
    assert (
        payload["source_policy_label"] == "Curated web + news + social (social for corroboration)"
    )
    assert payload["audio_summary"]["segment_count"] >= 1
    assert payload["audio_summary"]["playable_audio_url"] == f"/audio/{request.job_id}/final.mp3"
    assert payload["selected_voices"]["host_a_display_name"]
    assert payload["selected_voices"]["host_b_display_name"]
    assert payload["artifact_links"]
    assert {item["platform"] for item in payload["source_cards"]}.issubset(
        {"youtube", "wikipedia", "web", "official", "reddit", "bluesky", "mastodon"}
    )


def test_persona_catalog_and_preview_routes_work(runtime, monkeypatch):
    client = _client_for_runtime(runtime, monkeypatch)

    catalog_response = client.get("/api/personas")
    assert catalog_response.status_code == 200
    catalog = catalog_response.json()
    assert len(catalog["personas"]) >= 2
    assert catalog["certified_persona_count"] >= 2
    assert catalog["default_host_a_persona_id"] == "fixture_host_a"
    assert catalog["default_host_b_persona_id"] == "fixture_host_b"

    preview_response = client.post(
        f"/api/personas/{catalog['default_host_a_persona_id']}/preview",
        json={"mode": "quality"},
    )
    assert preview_response.status_code == 200
    preview_payload = preview_response.json()
    assert preview_payload["audio_url"].startswith("/audio/previews/")

    preview_audio = client.get(preview_payload["audio_url"])
    assert preview_audio.status_code == 200
    assert preview_audio.headers["content-type"].startswith("audio/mpeg")

    preview_response_again = client.post(
        f"/api/personas/{catalog['default_host_a_persona_id']}/preview",
        json={"mode": "quality"},
    )
    assert preview_response_again.status_code == 200
    assert preview_response_again.json()["cached"] is True


def test_selected_personas_flow_into_job_metadata(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic="How container shipping changed global trade",
            target_length_min=8,
            host_a_persona_id="fixture_host_a",
            host_b_persona_id="fixture_host_b",
        )
    )
    runtime.run_job_sync(request)
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.get(f"/api/jobs/{request.job_id}/view")

    assert response.status_code == 200
    payload = response.json()
    manifest = runtime.load_manifest(request.job_id)
    assert payload["selected_voices"]["host_a_persona_id"] == "fixture_host_a"
    assert payload["selected_voices"]["host_b_persona_id"] == "fixture_host_b"
    assert payload["audio_summary"]["persona_pair_label"] == "Fixture Host A · Fixture Host B"
    assert manifest.host_a_persona_id == "fixture_host_a"
    assert manifest.host_b_persona_id == "fixture_host_b"
    assert manifest.voice_render_engine == "fixture_tts"
    assert manifest.voice_profile_versions["host_a"] >= 1
    assert manifest.voice_profile_versions["host_b"] >= 1


def test_persona_create_rename_recertify_and_delete_routes(runtime, monkeypatch):
    client = _client_for_runtime(runtime, monkeypatch)

    create_response = client.post(
        "/api/personas",
        data={
            "display_name": "Test Persona",
            "source_type": "youtube",
            "youtube_url": "https://www.youtube.com/watch?v=testpersona",
        },
    )
    assert create_response.status_code == 200
    create_payload = create_response.json()
    persona_id = create_payload["persona"]["persona_id"]
    job_payload = _wait_for_persona_job_completion(client, create_payload["job_id"])
    assert job_payload["status"] == "completed"

    preview_response = client.post(
        f"/api/personas/{persona_id}/preview",
        json={"mode": "quality"},
    )
    assert preview_response.status_code == 200

    rename_response = client.patch(
        f"/api/personas/{persona_id}",
        json={"display_name": "Renamed Persona"},
    )
    assert rename_response.status_code == 200
    assert rename_response.json()["display_name"] == "Renamed Persona"

    recertify_response = client.post(f"/api/personas/{persona_id}/recertify", json={})
    assert recertify_response.status_code == 200
    recertify_job = _wait_for_persona_job_completion(client, recertify_response.json()["job_id"])
    assert recertify_job["status"] == "completed"

    delete_response = client.delete(f"/api/personas/{persona_id}")
    assert delete_response.status_code == 200
    assert delete_response.json()["deleted"] is True


def test_delete_job_endpoint_removes_db_rows_and_outputs(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How GPS changed navigation and logistics", target_length_min=8)
    )
    runtime.run_job_sync(request)
    output_root = runtime.settings.output_dir / request.job_id
    assert output_root.exists()
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.delete(f"/api/jobs/{request.job_id}")

    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert runtime.repository.get_job_summary(request.job_id) is None
    assert not output_root.exists()
    assert client.get(f"/api/jobs/{request.job_id}").status_code == 404


def test_delete_all_jobs_endpoint_removes_all_outputs_and_scratch(runtime, monkeypatch):
    first = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )
    second = runtime.create_job_request(
        CreatePodcastJob(
            topic="How the Haber-Bosch process changed agriculture",
            target_length_min=8,
        )
    )
    runtime.run_job_sync(first)
    runtime.run_job_sync(second)
    scratch = runtime.settings.output_dir / "_scratch_probe.wav"
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_bytes(b"probe")
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.post("/api/jobs/delete-all", json={})

    assert response.status_code == 200
    assert response.json()["deleted_job_count"] == 2
    assert runtime.repository.list_jobs() == []
    assert not any(Path(runtime.settings.output_dir).iterdir())


def test_job_view_marks_failed_stage_with_failed_progress_step(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="Is Pluto a planet or not?", target_length_min=8)
    )
    runtime.register_job(request)
    runtime.repository.update_job(
        request.job_id,
        status=JobStatus.FAILED,
        stage=JobStage.SOURCE_RETRIEVAL,
        error_message="Transcript retrieval timed out.",
    )
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.get(f"/api/jobs/{request.job_id}/view")

    assert response.status_code == 200
    stage_steps = response.json()["stage_steps"]
    failed_steps = [step for step in stage_steps if step["state"] == "failed"]
    assert len(stage_steps) == 15
    assert len(failed_steps) == 1
    assert failed_steps[0]["key"] == JobStage.SOURCE_RETRIEVAL.value
    assert failed_steps[0]["progress_percent"] == 0


def test_job_view_renders_advisory_grounding_as_warning(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )
    runtime.register_job(request)
    paths = ensure_job_paths(runtime.settings.output_dir, request.job_id, topic=request.topic)
    write_json(
        paths.topic_understanding_path,
        {"contract_version": CURRENT_TOPIC_UNDERSTANDING_VERSION, "query_bundle": []},
    )
    write_json(
        paths.stage_diagnostics_path,
        StageDiagnosticsDocument(
            stages=[
                StageGenerationDiagnostic(
                    stage=JobStage.TOPIC_UNDERSTANDING.value,
                    source="fallback",
                    provider="topic_understanding_service",
                    input_summary={},
                    notes="test fixture",
                )
            ]
        ),
    )
    write_json(
        paths.coverage_report_path,
        ResearchCoverageReport(
            contract_version=CURRENT_RESEARCH_CONTRACT_VERSION,
            app_build_id=runtime.runtime_fingerprint["app_build_id"],
            topic_understanding_contract_version=CURRENT_TOPIC_UNDERSTANDING_VERSION,
            stage_contract_version=CURRENT_STAGE_CONTRACT_VERSION,
            runtime_contract_current=True,
            coverage_passed=True,
            proceed_with_warnings=True,
            advisory_shortfalls=["source_families"],
            advisory_summary=(
                "Proceeding with warnings: diversity is below the ideal target, but fact "
                "safety and topic relevance passed."
            ),
        ),
    )
    runtime.repository.update_job(
        request.job_id,
        status=JobStatus.SUCCEEDED,
        stage=JobStage.FINALIZATION,
        warnings=[],
        finished=True,
    )
    write_json(
        paths.manifest_path,
        build_manifest(
            request.job_id,
            paths,
            metadata={"runtime_fingerprint": runtime.runtime_fingerprint},
        ),
    )
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.get(f"/api/jobs/{request.job_id}/view")

    assert response.status_code == 200
    payload = response.json()
    assert payload["grounding_stage_state"] == "warning"
    assert payload["research_contract_current"] is True
    assert any(
        step["key"] == JobStage.EVIDENCE_VERIFICATION.value and step["state"] == "warning"
        for step in payload["stage_steps"]
    )


def test_job_view_flags_missing_topic_understanding_stage_as_stale_build(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic="Is BMW iX3 the most sophisticated BMW ever made?",
            target_length_min=8,
        )
    )
    runtime.register_job(request)
    paths = ensure_job_paths(runtime.settings.output_dir, request.job_id, topic=request.topic)
    write_json(
        paths.coverage_report_path,
        ResearchCoverageReport(
            contract_version=CURRENT_RESEARCH_CONTRACT_VERSION,
            app_build_id=runtime.runtime_fingerprint["app_build_id"],
            topic_understanding_contract_version=CURRENT_TOPIC_UNDERSTANDING_VERSION,
            stage_contract_version=CURRENT_STAGE_CONTRACT_VERSION,
            runtime_contract_current=True,
            coverage_passed=False,
            failure_category="named_side_coverage_missing",
            insufficiency_reason="The named topic sides did not receive enough direct evidence.",
        ),
    )
    write_json(
        paths.manifest_path,
        build_manifest(
            request.job_id,
            paths,
            metadata={"runtime_fingerprint": runtime.runtime_fingerprint},
        ),
    )
    runtime.repository.update_job(
        request.job_id,
        status=JobStatus.INSUFFICIENT_SOURCES,
        stage=JobStage.EVIDENCE_VERIFICATION,
        warnings=[],
        error_message="The named topic sides did not receive enough direct evidence.",
        finished=True,
    )
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.get(f"/api/jobs/{request.job_id}/view")

    assert response.status_code == 200
    payload = response.json()
    assert payload["grounding_stage_state"] == "warning"
    assert payload["research_contract_current"] is False
    assert "stale server build" in payload["grounding_stage_detail"].lower()


def test_job_view_flags_legacy_coverage_artifact_as_stale(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic="Is BMW iX3 the most sophisticated BMW ever made?",
            target_length_min=8,
        )
    )
    runtime.register_job(request)
    paths = ensure_job_paths(runtime.settings.output_dir, request.job_id, topic=request.topic)
    write_json(
        paths.coverage_report_path,
        {
            "coverage_passed": False,
            "insufficiency_reason": (
                "Coverage is still too thin for a rich debate dossier: "
                "Source-family diversity is below target (3/4)."
            ),
        },
    )
    runtime.repository.update_job(
        request.job_id,
        status=JobStatus.INSUFFICIENT_SOURCES,
        stage=JobStage.EVIDENCE_VERIFICATION,
        warnings=[],
        error_message="Coverage is still too thin for a rich debate dossier.",
        finished=True,
    )
    client = _client_for_runtime(runtime, monkeypatch)

    response = client.get(f"/api/jobs/{request.job_id}/view")

    assert response.status_code == 200
    payload = response.json()
    assert payload["grounding_stage_state"] == "warning"
    assert payload["research_contract_current"] is False
    assert "predates the current evidence contract" in payload["grounding_stage_detail"]
    assert any(
        step["key"] == JobStage.EVIDENCE_VERIFICATION.value and step["state"] == "warning"
        for step in payload["stage_steps"]
    )
