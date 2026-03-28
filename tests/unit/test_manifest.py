from __future__ import annotations

from app.core.naming import contextual_artifact_basename
from app.core.paths import ensure_job_paths
from app.services.artifacts.manifest import build_manifest


def test_manifest_contains_expected_paths(tmp_path):
    topic = "How container shipping changed global trade"
    paths = ensure_job_paths(tmp_path, "job123", topic=topic)
    manifest = build_manifest("job123", paths, final_audio_duration_seconds=123.45)
    assert manifest.job_id == "job123"
    assert manifest.artifact_basename == contextual_artifact_basename(topic, "job123")
    assert manifest.final_mp3_path.endswith(".mp3")
    assert manifest.artifact_basename in manifest.final_mp3_path
    assert manifest.logs_path.endswith(".log")
    assert manifest.stage_diagnostics_path.endswith(".stage-diagnostics.json")
    assert manifest.quality_report_path.endswith(".quality.json")
    assert manifest.topic_classification_path.endswith(".topic-classification.json")
    assert manifest.research_quality_path.endswith(".research-quality.json")
    assert manifest.research_dossier_path.endswith(".research-dossier.json")
    assert manifest.coverage_report_path.endswith(".coverage-report.json")
    assert manifest.evidence_graph_path.endswith(".evidence-graph.json")
    assert manifest.source_clusters_path.endswith(".source-clusters.json")
    assert manifest.source_fetch_log_path.endswith(".source-fetch-log.json")
    assert manifest.final_wav_available is False
    assert manifest.final_audio_duration_seconds == 123.45
