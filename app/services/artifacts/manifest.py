from __future__ import annotations

from app.core.paths import JobPaths
from app.schemas.job import ArtifactsManifest


def build_manifest(
    job_id: str,
    paths: JobPaths,
    *,
    metadata: dict[str, object] | None = None,
    final_audio_duration_seconds: float | None = None,
) -> ArtifactsManifest:
    metadata = metadata or {}
    runtime_fingerprint = (
        metadata.get("runtime_fingerprint")
        if isinstance(metadata.get("runtime_fingerprint"), dict)
        else {}
    )
    voice_personas = metadata.get("voice_personas")
    host_a_persona = voice_personas.get("host_a") if isinstance(voice_personas, dict) else None
    host_b_persona = voice_personas.get("host_b") if isinstance(voice_personas, dict) else None
    return ArtifactsManifest(
        job_id=job_id,
        artifact_basename=paths.artifact_basename,
        app_build_id=(
            str(runtime_fingerprint.get("app_build_id"))
            if runtime_fingerprint.get("app_build_id")
            else None
        ),
        research_contract_version=(
            str(runtime_fingerprint.get("research_contract_version"))
            if runtime_fingerprint.get("research_contract_version")
            else None
        ),
        topic_understanding_contract_version=(
            str(runtime_fingerprint.get("topic_understanding_contract_version"))
            if runtime_fingerprint.get("topic_understanding_contract_version")
            else None
        ),
        stage_contract_version=(
            str(runtime_fingerprint.get("stage_contract_version"))
            if runtime_fingerprint.get("stage_contract_version")
            else None
        ),
        request_path=str(paths.request_path),
        topic_understanding_path=str(paths.topic_understanding_path),
        topic_classification_path=str(paths.topic_classification_path),
        research_plan_path=str(paths.research_plan_path),
        research_report_path=str(paths.research_report_path),
        research_dossier_path=str(paths.research_dossier_path),
        coverage_report_path=str(paths.coverage_report_path),
        evidence_graph_path=str(paths.evidence_graph_path),
        source_clusters_path=str(paths.source_clusters_path),
        source_fetch_log_path=str(paths.source_fetch_log_path),
        argument_map_json_path=str(paths.argument_map_json_path),
        argument_map_md_path=str(paths.argument_map_md_path),
        sources_json_path=str(paths.sources_json_path),
        research_quality_path=str(paths.research_quality_path),
        script_md_path=str(paths.script_md_path),
        script_json_path=str(paths.script_json_path),
        final_wav_path=str(paths.final_wav_path),
        final_mp3_path=str(paths.final_mp3_path),
        srt_path=str(paths.srt_path),
        stage_diagnostics_path=str(paths.stage_diagnostics_path),
        quality_report_path=str(paths.quality_report_path),
        logs_path=str(paths.log_path),
        host_a_persona_id=(
            str(host_a_persona.get("persona_id")) if isinstance(host_a_persona, dict) else None
        ),
        host_b_persona_id=(
            str(host_b_persona.get("persona_id")) if isinstance(host_b_persona, dict) else None
        ),
        host_a_persona_name=(
            str(host_a_persona.get("display_name")) if isinstance(host_a_persona, dict) else None
        ),
        host_b_persona_name=(
            str(host_b_persona.get("display_name")) if isinstance(host_b_persona, dict) else None
        ),
        voice_assignments=(
            {str(key): str(value) for key, value in metadata.get("voice_assignments", {}).items()}
            if isinstance(metadata.get("voice_assignments"), dict)
            else {}
        ),
        voice_profile_versions=(
            {
                str(key): int(value)
                for key, value in metadata.get("voice_profile_versions", {}).items()
                if isinstance(value, (int, float))
            }
            if isinstance(metadata.get("voice_profile_versions"), dict)
            else {}
        ),
        voice_render_engine=(
            str(metadata.get("voice_render_engine"))
            if metadata.get("voice_render_engine")
            else None
        ),
        final_wav_available=paths.final_wav_path.exists(),
        final_audio_duration_seconds=final_audio_duration_seconds,
    )
