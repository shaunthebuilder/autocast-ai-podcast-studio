from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.naming import contextual_artifact_basename, topic_from_request_path


@dataclass(frozen=True)
class JobPaths:
    root: Path
    request_dir: Path
    research_dir: Path
    script_dir: Path
    audio_dir: Path
    diagnostics_dir: Path
    logs_dir: Path
    artifact_basename: str

    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    @property
    def request_path(self) -> Path:
        return self.request_dir / "request.json"

    @property
    def research_plan_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.plan.json"

    @property
    def topic_understanding_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.topic-understanding.json"

    @property
    def topic_classification_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.topic-classification.json"

    @property
    def research_report_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.research.json"

    @property
    def research_dossier_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.research-dossier.json"

    @property
    def coverage_report_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.coverage-report.json"

    @property
    def evidence_graph_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.evidence-graph.json"

    @property
    def source_clusters_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.source-clusters.json"

    @property
    def source_fetch_log_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.source-fetch-log.json"

    @property
    def argument_map_json_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.argument-map.json"

    @property
    def argument_map_md_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.argument-map.md"

    @property
    def sources_json_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.sources.json"

    @property
    def research_quality_path(self) -> Path:
        return self.research_dir / f"{self.artifact_basename}.research-quality.json"

    @property
    def script_md_path(self) -> Path:
        return self.script_dir / f"{self.artifact_basename}.script.md"

    @property
    def script_json_path(self) -> Path:
        return self.script_dir / f"{self.artifact_basename}.script.json"

    @property
    def final_wav_path(self) -> Path:
        return self.audio_dir / f"{self.artifact_basename}.wav"

    @property
    def final_mp3_path(self) -> Path:
        return self.audio_dir / f"{self.artifact_basename}.mp3"

    @property
    def srt_path(self) -> Path:
        return self.audio_dir / f"{self.artifact_basename}.srt"

    @property
    def stage_diagnostics_path(self) -> Path:
        return self.diagnostics_dir / f"{self.artifact_basename}.stage-diagnostics.json"

    @property
    def quality_report_path(self) -> Path:
        return self.diagnostics_dir / f"{self.artifact_basename}.quality.json"

    @property
    def log_path(self) -> Path:
        return self.logs_dir / f"{self.artifact_basename}.log"


def ensure_job_paths(output_dir: Path, job_id: str, *, topic: str | None = None) -> JobPaths:
    root = output_dir / job_id
    resolved_topic = topic or topic_from_request_path(root / "request" / "request.json") or job_id
    paths = JobPaths(
        root=root,
        request_dir=root / "request",
        research_dir=root / "research",
        script_dir=root / "script",
        audio_dir=root / "audio",
        diagnostics_dir=root / "diagnostics",
        logs_dir=root / "logs",
        artifact_basename=contextual_artifact_basename(resolved_topic, job_id),
    )
    for path in [
        paths.root,
        paths.request_dir,
        paths.research_dir,
        paths.script_dir,
        paths.audio_dir,
        paths.diagnostics_dir,
        paths.logs_dir,
    ]:
        path.mkdir(parents=True, exist_ok=True)
    return paths
