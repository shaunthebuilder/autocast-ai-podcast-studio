from __future__ import annotations

import json
import shutil
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.core.build_info import runtime_fingerprint
from app.core.logging import configure_logging
from app.core.paths import ensure_job_paths
from app.core.settings import Settings, get_settings
from app.db.migrations import run_migrations
from app.db.persona_repository import PersonaRepository
from app.db.repository import JobRepository
from app.db.session import create_session_factory, create_sqlite_engine
from app.schemas.health import ReadinessReport
from app.schemas.job import ArtifactsManifest, JobStage, JobStatus
from app.schemas.request import CreatePodcastJob, PodcastRequest
from app.schemas.script import ScriptDocument, ScriptTurn
from app.schemas.voice import (
    PersonaCreateResponse,
    PersonaJobResponse,
    VoiceCatalogResponse,
    VoicePreviewResponse,
)
from app.services.llm.base import FixtureTextProvider
from app.services.llm.mlx_text_provider import MLXTextProvider
from app.services.orchestrator.evaluator import OrchestratorEvaluator
from app.services.orchestrator.pipeline import (
    PipelineDependencies,
    PodcastPipeline,
    load_request_from_job_record,
)
from app.services.readiness import ReadinessService
from app.services.research.classifier import TopicClassifier
from app.services.research.coherence import TopicCoherenceAnalyzer
from app.services.research.executor import ResearchExecutor
from app.services.research.planner import ResearchPlanner
from app.services.research.topic_understanding import TopicUnderstandingService
from app.services.research.verifier import EvidenceVerifier
from app.services.script.duration import estimate_turn_seconds
from app.services.script.editor import DialogueEditor
from app.services.script.framer import EditorialFramer
from app.services.script.outline import OutlineGenerator
from app.services.script.writer import ScriptWriter, render_script_markdown
from app.services.sources.social_search import BlueskyClient, MastodonClient, RedditClient
from app.services.sources.web_fetch import (
    PlaywrightExtractor,
    TrafilaturaExtractor,
    WebArticleFetcher,
)
from app.services.sources.web_search import GdeltDocClient, SearxngSearchClient
from app.services.sources.wikipedia_action_client import WikipediaActionClient
from app.services.sources.wikipedia_rest_client import WikipediaRestClient
from app.services.sources.youtube_search import YouTubeSearchClient
from app.services.sources.youtube_transcripts import YouTubeTranscriptClient
from app.services.tts.base import FixtureTTSProvider
from app.services.tts.chatterbox_mlx_provider import ChatterboxMLXProvider
from app.services.tts.persona_manager import PersonaManager
from app.services.tts.personas import VoicePersonaLibrary
from app.services.tts.stitcher import AudioStitcher


@dataclass
class JobRunner:
    pipeline: PodcastPipeline
    repository: JobRepository
    executor: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(max_workers=1))
    _futures: dict[str, Future[ArtifactsManifest]] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock)

    def submit(self, request: PodcastRequest) -> str:
        with self._lock:
            future = self.executor.submit(self.pipeline.run, request)
            self._futures[request.job_id] = future
        return request.job_id

    def submit_rerender(
        self, request: PodcastRequest, turns: list[ScriptTurn] | None = None
    ) -> str:
        with self._lock:
            future = self.executor.submit(self.pipeline.rerender, request, turns)
            self._futures[request.job_id] = future
        return request.job_id

    def future_state(self, job_id: str) -> str:
        future = self._futures.get(job_id)
        if future is None:
            return "unknown"
        if future.running():
            return "running"
        if future.done():
            return "done"
        return "pending"

    def forget(self, job_id: str) -> None:
        with self._lock:
            self._futures.pop(job_id, None)

    def forget_all(self) -> None:
        with self._lock:
            self._futures.clear()


@dataclass
class Runtime:
    settings: Settings
    session_factory: sessionmaker[Session]
    repository: JobRepository
    persona_repository: PersonaRepository
    persona_manager: PersonaManager
    readiness: ReadinessService
    pipeline: PodcastPipeline
    runner: JobRunner
    voice_library: VoicePersonaLibrary
    runtime_fingerprint: dict[str, str]

    def create_job_request(self, payload: CreatePodcastJob) -> PodcastRequest:
        job_id = uuid4().hex[:12]
        defaults = self.voice_library.default_pair()
        host_a_persona_id = payload.host_a_persona_id or defaults.host_a_persona_id
        host_b_persona_id = payload.host_b_persona_id or defaults.host_b_persona_id
        self.voice_library.validate_pair(host_a_persona_id, host_b_persona_id)
        return PodcastRequest(
            job_id=job_id,
            topic=payload.topic,
            target_length_min=payload.target_length_min,
            audience=payload.audience,
            angle=payload.angle,
            host_a_persona_id=host_a_persona_id,
            host_b_persona_id=host_b_persona_id,
            mode=payload.mode,
            language=payload.language,
        )

    def register_job(self, request: PodcastRequest) -> None:
        self.repository.create_job(request, fixture_mode=self.settings.enable_fixture_mode)
        self.repository.merge_job_metadata(
            request.job_id,
            {
                "runtime_fingerprint": dict(self.runtime_fingerprint),
                "voice_personas": {
                    "host_a": self.voice_library.get(request.host_a_persona_id).model_dump(
                        mode="json"
                    ),
                    "host_b": self.voice_library.get(request.host_b_persona_id).model_dump(
                        mode="json"
                    ),
                },
                "voice_profile_versions": {
                    "host_a": self.voice_library.get(
                        request.host_a_persona_id
                    ).certified_profile_version,
                    "host_b": self.voice_library.get(
                        request.host_b_persona_id
                    ).certified_profile_version,
                },
            },
        )

    def run_job_sync(self, request: PodcastRequest) -> ArtifactsManifest:
        self.register_job(request)
        return self.pipeline.run(request)

    def run_job_async(self, request: PodcastRequest) -> str:
        self.register_job(request)
        return self.runner.submit(request)

    def request_for_job(self, job_id: str) -> PodcastRequest:
        record = self.repository.get_job_record(job_id)
        if record is None:
            raise KeyError(f"Unknown job: {job_id}")
        return load_request_from_job_record(record)

    def update_script(self, job_id: str, turns: list[ScriptTurn]) -> ScriptDocument:
        record = self.repository.get_job_record(job_id)
        if record is None:
            raise KeyError(f"Unknown job: {job_id}")
        paths = ensure_job_paths(self.settings.output_dir, job_id, topic=record.topic)
        script = ScriptDocument.model_validate_json(
            paths.script_json_path.read_text(encoding="utf-8")
        )
        recalculated: list[ScriptTurn] = []
        for turn in turns:
            turn.estimated_seconds = estimate_turn_seconds(
                turn.text,
                speaking_rate=turn.speaking_rate,
                pause_before_ms=turn.pause_before_ms,
                pause_after_ms=turn.pause_after_ms,
            )
            recalculated.append(turn)
        script.turns = recalculated
        script.estimated_minutes_total = round(
            sum(turn.estimated_seconds for turn in recalculated) / 60.0,
            2,
        )
        paths.script_json_path.write_text(
            json.dumps(script.model_dump(mode="json"), indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )
        paths.script_md_path.write_text(render_script_markdown(script), encoding="utf-8")
        self.repository.replace_script_turns(job_id, script.turns, [""] * len(script.turns))
        return script

    def rerender_async(self, job_id: str, turns: list[ScriptTurn] | None = None) -> str:
        request = self.request_for_job(job_id)
        self.repository.update_job(
            job_id,
            status=JobStatus.RUNNING,
            stage=JobStage.TTS_RENDER,
        )
        return self.runner.submit_rerender(request, turns)

    def delete_job(self, job_id: str) -> dict[str, object]:
        summary = self.repository.get_job_summary(job_id)
        if summary is None:
            raise KeyError(f"Unknown job: {job_id}")
        if summary.status == JobStatus.RUNNING:
            raise RuntimeError("Running jobs cannot be deleted until the pipeline stops.")
        deleted_bytes = _remove_path_and_measure(self.settings.output_dir / job_id)
        deleted = self.repository.delete_job(job_id)
        self.runner.forget(job_id)
        return {"job_id": job_id, "deleted": deleted, "deleted_bytes": deleted_bytes}

    def delete_all_jobs(self) -> dict[str, object]:
        summaries = self.repository.list_jobs()
        if any(summary.status == JobStatus.RUNNING for summary in summaries):
            raise RuntimeError("Delete-all is blocked while a job is running.")
        deleted_job_count = self.repository.delete_all_jobs()
        deleted_bytes = 0
        self.settings.output_dir.mkdir(parents=True, exist_ok=True)
        for child in self.settings.output_dir.iterdir():
            deleted_bytes += _remove_path_and_measure(child)
        self.runner.forget_all()
        return {"deleted_job_count": deleted_job_count, "deleted_bytes": deleted_bytes}

    def load_manifest(self, job_id: str) -> ArtifactsManifest:
        record = self.repository.get_job_record(job_id)
        if record is None:
            raise KeyError(f"Unknown job: {job_id}")
        paths = ensure_job_paths(self.settings.output_dir, job_id, topic=record.topic)
        return ArtifactsManifest.model_validate_json(
            paths.manifest_path.read_text(encoding="utf-8")
        )

    def readiness_report(self, *, force: bool = False) -> ReadinessReport:
        return self.readiness.report(force=force)

    def voice_catalog(self) -> VoiceCatalogResponse:
        default_host_a_persona_id: str | None = None
        default_host_b_persona_id: str | None = None
        try:
            defaults = self.voice_library.default_pair()
            default_host_a_persona_id = defaults.host_a_persona_id
            default_host_b_persona_id = defaults.host_b_persona_id
        except RuntimeError:
            pass
        return VoiceCatalogResponse(
            personas=self.voice_library.list_personas(),
            default_host_a_persona_id=default_host_a_persona_id,
            default_host_b_persona_id=default_host_b_persona_id,
            certified_persona_count=self.voice_library.certified_persona_count(),
        )

    def preview_voice(self, persona_id: str, mode: str) -> VoicePreviewResponse:
        persona = self.voice_library.get(persona_id)
        if persona.certification_status != "certified":
            raise RuntimeError("Persona must be certified before previews are available.")
        provider = self._preview_tts_provider(mode)
        resolved = self.voice_library.resolve_for_provider(
            persona.persona_id,
            provider.provider_name,
        )
        preview_root = self.settings.preview_dir
        preview_root.mkdir(parents=True, exist_ok=True)
        mp3_path = self.voice_library.preview_path(
            preview_root,
            persona.persona_id,
            resolved.provider_name,
            resolved.provider_voice_id,
            certified_profile_version=persona.certified_profile_version,
        )
        cached = mp3_path.exists()
        if not cached:
            wav_path = mp3_path.with_suffix(".wav")
            turn = ScriptTurn(
                turn_id=0,
                speaker="host_a",
                role="preview",
                emotion="measured",
                pause_before_ms=0,
                pause_after_ms=0,
                speaking_rate=1.0,
                text=self.persona_manager.preview_text(),
                estimated_seconds=6.0,
                source_refs=[],
            )
            segment = provider.synthesize_turn(
                turn,
                resolved.provider_voice_id,
                wav_path,
                voice_prompt=self.voice_library.build_preview_prompt(persona.persona_id),
                persona_id=persona.persona_id,
                certified_profile_version=persona.certified_profile_version,
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    segment.wav_path,
                    "-codec:a",
                    "libmp3lame",
                    "-q:a",
                    "4",
                    str(mp3_path),
                ],
                check=True,
                capture_output=True,
            )
            Path(segment.wav_path).unlink(missing_ok=True)
        if provider.provider_name == "fixture_tts":
            provider_label = "Fixture preview render"
        else:
            provider_label = (
                "Chatterbox final render" if mode == "quality" else "Chatterbox preview render"
            )
        return VoicePreviewResponse(
            persona=self.voice_library.summary(persona.persona_id),
            mode=mode,  # type: ignore[arg-type]
            provider=resolved.provider_name,
            voice_id=resolved.provider_voice_id,
            audio_url=f"/audio/previews/{mp3_path.name}",
            cached=cached,
            approximate=resolved.approximate,
            preview_label=provider_label,
            certified_profile_version=persona.certified_profile_version,
        )

    def create_persona_from_upload(
        self,
        *,
        display_name: str,
        file_bytes: bytes,
        filename: str,
    ) -> PersonaCreateResponse:
        return self.persona_manager.create_from_upload(
            display_name=display_name,
            file_bytes=file_bytes,
            filename=filename,
        )

    def create_persona_from_youtube(
        self,
        *,
        display_name: str,
        youtube_url: str,
    ) -> PersonaCreateResponse:
        return self.persona_manager.create_from_youtube(
            display_name=display_name,
            youtube_url=youtube_url,
        )

    def retrain_persona_from_upload(
        self,
        persona_id: str,
        *,
        file_bytes: bytes,
        filename: str,
    ) -> PersonaCreateResponse:
        return self.persona_manager.retrain_from_upload(
            persona_id,
            file_bytes=file_bytes,
            filename=filename,
        )

    def retrain_persona_from_youtube(
        self,
        persona_id: str,
        *,
        youtube_url: str,
    ) -> PersonaCreateResponse:
        return self.persona_manager.retrain_from_youtube(persona_id, youtube_url=youtube_url)

    def recertify_persona(self, persona_id: str) -> PersonaCreateResponse:
        return self.persona_manager.recertify(persona_id)

    def rename_persona(self, persona_id: str, display_name: str):
        return self.persona_manager.rename(persona_id, display_name)

    def delete_persona(self, persona_id: str) -> dict[str, object]:
        return self.persona_manager.delete(persona_id)

    def persona_job(self, job_id: int) -> PersonaJobResponse:
        return self.persona_manager.get_job(job_id)

    def ensure_mode_ready(self, mode: str) -> None:
        if self.settings.enable_fixture_mode:
            return
        report = self.readiness_report()
        if mode == "quality" and not report.quality_generation_ready:
            raise RuntimeError(report.quality_failure_detail)
        if mode == "fast" and not report.fast_generation_ready:
            raise RuntimeError(report.fast_failure_detail)

    def ensure_research_ready(self) -> None:
        if self.settings.enable_fixture_mode:
            return
        report = self.readiness_report()
        required = {
            "database",
            "node",
            "yt_dlp",
            "yt_dlp_ejs",
            "wikipedia",
            "youtube",
        }
        if self.settings.enable_model_planner or self.settings.enable_model_verifier:
            required.add("quality_text")
        failed = [
            f"{check.name}: {check.detail}"
            for check in report.checks
            if check.name in required and not check.ready
        ]
        if failed:
            raise RuntimeError("Research mode is not ready: " + "; ".join(failed))

    def _preview_tts_provider(self, mode: str):
        if mode == "fast" and self.pipeline.dependencies.fallback_tts is not None:
            health = self.pipeline.dependencies.fallback_tts.healthcheck()
            if health.available:
                return self.pipeline.dependencies.fallback_tts
        health = self.pipeline.dependencies.primary_tts.healthcheck()
        if health.available:
            return self.pipeline.dependencies.primary_tts
        raise RuntimeError(health.detail)


def build_runtime(
    settings: Settings | None = None,
    *,
    recover_running_jobs: bool = False,
    research_only: bool = False,
) -> Runtime:
    settings = settings or get_settings()
    if research_only:
        settings = settings.model_copy(
            update={
                "research_youtube_transcripts_enabled": False,
                "youtube_max_results_per_query": 6,
                "research_web_max_results_per_query": 5,
                "research_social_max_results_per_query": 4,
                "research_max_loops": 1,
                "verification_retry_count": 0,
            }
        )
    configure_logging(settings.log_level)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.preview_dir.mkdir(parents=True, exist_ok=True)

    engine = create_sqlite_engine(settings.database_path)
    run_migrations(engine)
    session_factory = create_session_factory(settings.database_path)
    repository = JobRepository(session_factory)
    persona_repository = PersonaRepository(session_factory)
    if recover_running_jobs:
        repository.mark_running_jobs_failed("Process restarted before the job completed.")
    persona_manager = PersonaManager(settings, persona_repository)
    if settings.enable_fixture_mode:
        persona_manager.ensure_fixture_personas()

    text_provider = (
        FixtureTextProvider() if settings.enable_fixture_mode else MLXTextProvider(settings)
    )
    primary_tts = (
        FixtureTTSProvider()
        if settings.enable_fixture_mode or research_only
        else ChatterboxMLXProvider(settings, persona_repository, render_mode="quality")
    )
    fallback_tts = (
        FixtureTTSProvider()
        if settings.enable_fixture_mode or research_only
        else ChatterboxMLXProvider(settings, persona_repository, render_mode="fast")
    )
    voice_library = VoicePersonaLibrary(persona_repository, settings)

    planner = ResearchPlanner(
        text_provider,
        settings.enable_fixture_mode,
        enable_model_generation=settings.enable_model_planner,
    )
    web_search = SearxngSearchClient(settings)
    news_search = GdeltDocClient(settings)
    wikipedia_search = WikipediaActionClient(settings)
    youtube_search = YouTubeSearchClient(settings)
    executor = ResearchExecutor(
        settings,
        wikipedia_search,
        WikipediaRestClient(settings),
        youtube_search,
        YouTubeTranscriptClient(settings),
        web_search,
        news_search,
        RedditClient(settings),
        BlueskyClient(settings),
        MastodonClient(settings),
        WebArticleFetcher(settings),
        TrafilaturaExtractor(),
        PlaywrightExtractor(),
    )
    verifier = EvidenceVerifier(
        text_provider,
        settings.enable_fixture_mode,
        settings=settings,
        enable_model_generation=settings.enable_model_verifier,
    )
    framer = EditorialFramer(
        text_provider,
        settings.enable_fixture_mode,
        enable_model_generation=settings.enable_model_framer,
    )
    outline = OutlineGenerator()
    writer = ScriptWriter(text_provider, settings.enable_fixture_mode)
    editor = DialogueEditor(text_provider, settings.enable_fixture_mode)
    evaluator = OrchestratorEvaluator(settings)
    stitcher = AudioStitcher()

    pipeline = PodcastPipeline(
        PipelineDependencies(
            settings=settings,
            repository=repository,
            runtime_fingerprint=runtime_fingerprint(),
            topic_understanding=TopicUnderstandingService(
                settings,
                web_search,
                news_search,
                wikipedia_search,
                youtube_search,
            ),
            topic_classifier=TopicClassifier(),
            planner=planner,
            research_executor=executor,
            coherence_analyzer=TopicCoherenceAnalyzer(),
            verifier=verifier,
            framer=framer,
            outline_generator=outline,
            script_writer=writer,
            dialogue_editor=editor,
            evaluator=evaluator,
            primary_tts=primary_tts,
            fallback_tts=fallback_tts,
            stitcher=stitcher,
            voice_library=voice_library,
        )
    )
    worker_count = 2 if settings.enable_fixture_mode else 1
    runner = JobRunner(
        pipeline=pipeline,
        repository=repository,
        executor=ThreadPoolExecutor(max_workers=worker_count),
    )
    readiness = ReadinessService(settings, repository, voice_library)
    return Runtime(
        settings=settings,
        session_factory=session_factory,
        repository=repository,
        persona_repository=persona_repository,
        persona_manager=persona_manager,
        readiness=readiness,
        pipeline=pipeline,
        runner=runner,
        voice_library=voice_library,
        runtime_fingerprint=runtime_fingerprint(),
    )


def cleanup_running_jobs(settings: Settings, reason: str) -> int:
    session_factory = create_session_factory(settings.database_path)
    repository = JobRepository(session_factory)
    return repository.mark_running_jobs_failed(reason)


def _remove_path_and_measure(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file() or path.is_symlink():
        size = path.stat().st_size
        path.unlink(missing_ok=True)
        return size
    total = sum(item.stat().st_size for item in path.rglob("*") if item.is_file())
    shutil.rmtree(path, ignore_errors=True)
    return total
