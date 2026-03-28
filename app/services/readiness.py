from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from shutil import which
from threading import Lock
from time import monotonic

from app.core.settings import Settings
from app.db.repository import JobRepository
from app.schemas.health import ReadinessCheck, ReadinessReport
from app.services.model_preload import probe_text_model_load, probe_tts_model_load
from app.services.sources.wikipedia_action_client import WikipediaActionClient
from app.services.sources.wikipedia_rest_client import WikipediaRestClient
from app.services.sources.youtube_search import YouTubeSearchClient
from app.services.tts.personas import VoicePersonaLibrary


@dataclass
class _CachedReport:
    created_at: float
    report: ReadinessReport


class ReadinessService:
    def __init__(
        self,
        settings: Settings,
        repository: JobRepository,
        voice_library: VoicePersonaLibrary,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.voice_library = voice_library
        self._cache: _CachedReport | None = None
        self._lock = Lock()

    def report(self, *, force: bool = False) -> ReadinessReport:
        if self.settings.enable_fixture_mode:
            return self._fixture_report()
        with self._lock:
            if not force and self._cache is not None:
                age = monotonic() - self._cache.created_at
                if age <= self.settings.readiness_cache_ttl_seconds:
                    return self._cache.report
            report = self._live_report()
            self._cache = _CachedReport(created_at=monotonic(), report=report)
            return report

    def _fixture_report(self) -> ReadinessReport:
        job_count, db_ready, db_detail = self._check_database()
        persona_ready, persona_detail, certified_count = self._check_persona_library()
        checks = [
            ReadinessCheck(name="database", ready=db_ready, detail=db_detail),
            ReadinessCheck(name="persona_library", ready=persona_ready, detail=persona_detail),
            ReadinessCheck(
                name="fixture_mode",
                ready=True,
                detail="Fixture mode is enabled; live readiness checks are skipped.",
            ),
        ]
        return ReadinessReport(
            status="fixture",
            fixture_mode=True,
            live_ready=False,
            quality_generation_ready=True,
            fast_generation_ready=True,
            database_ready=db_ready,
            ffmpeg_ready=False,
            node_ready=False,
            ytdlp_ready=False,
            ytdlp_ejs_ready=False,
            wikipedia_ready=False,
            youtube_ready=False,
            quality_text_ready=False,
            fast_text_ready=False,
            quality_tts_ready=False,
            fallback_tts_ready=False,
            voice_library_ready=persona_ready,
            persona_library_ready=persona_ready,
            certified_persona_count=certified_count,
            quality_preview_ready=False,
            fallback_preview_ready=False,
            text_runtime=self.settings.text_runtime,
            tts_provider=self.settings.tts_provider,
            job_count=job_count,
            checks=checks,
            errors=[],
            quality_failure_detail="Fixture mode bypasses live quality readiness.",
            fast_failure_detail="Fixture mode bypasses live fast readiness.",
            live_failure_detail="Fixture mode is enabled; live readiness is not applicable.",
        )

    def _live_report(self) -> ReadinessReport:
        checks: list[ReadinessCheck] = []

        def add_check(name: str, ready: bool, detail: str) -> bool:
            checks.append(ReadinessCheck(name=name, ready=ready, detail=detail))
            return ready

        job_count, database_ready, database_detail = self._check_database()
        ffmpeg_ready, ffmpeg_detail = self._check_binary("ffmpeg")
        node_ready, node_detail = self._check_binary("node")
        ytdlp_ready, ytdlp_detail = self._check_module("yt_dlp", "yt-dlp import available.")
        ytdlp_ejs_ready, ytdlp_ejs_detail = self._check_module(
            "yt_dlp_ejs", "yt-dlp-ejs import available."
        )
        wikipedia_ready, wikipedia_detail = self._check_wikipedia()
        youtube_ready, youtube_detail = self._check_youtube()
        quality_text_ready, quality_text_detail = self._check_text_model(
            self.settings.text_model_quality
        )
        fast_text_ready, fast_text_detail = self._check_text_model(self.settings.text_model_fast)
        quality_tts_ready, quality_tts_detail = self._check_tts_model(
            self.settings.chatterbox_final_model
        )
        fallback_tts_ready, fallback_tts_detail = self._check_tts_model(
            self.settings.chatterbox_preview_model
        )
        persona_library_ready, persona_library_detail, certified_persona_count = (
            self._check_persona_library()
        )
        quality_preview_ready, quality_preview_detail = self._check_preview_resolution("quality")
        fallback_preview_ready, fallback_preview_detail = self._check_preview_resolution("fast")

        add_check("database", database_ready, database_detail)
        add_check("ffmpeg", ffmpeg_ready, ffmpeg_detail)
        add_check("node", node_ready, node_detail)
        add_check("yt_dlp", ytdlp_ready, ytdlp_detail)
        add_check("yt_dlp_ejs", ytdlp_ejs_ready, ytdlp_ejs_detail)
        add_check("wikipedia", wikipedia_ready, wikipedia_detail)
        add_check("youtube", youtube_ready, youtube_detail)
        add_check("quality_text", quality_text_ready, quality_text_detail)
        add_check("fast_text", fast_text_ready, fast_text_detail)
        add_check("quality_tts", quality_tts_ready, quality_tts_detail)
        add_check("fallback_tts", fallback_tts_ready, fallback_tts_detail)
        add_check("persona_library", persona_library_ready, persona_library_detail)
        add_check("quality_preview", quality_preview_ready, quality_preview_detail)
        add_check("fallback_preview", fallback_preview_ready, fallback_preview_detail)

        quality_generation_ready = all(
            [
                database_ready,
                ffmpeg_ready,
                node_ready,
                ytdlp_ready,
                ytdlp_ejs_ready,
                wikipedia_ready,
                youtube_ready,
                quality_text_ready,
                quality_tts_ready,
                persona_library_ready,
                quality_preview_ready,
            ]
        )
        fast_generation_ready = all(
            [
                database_ready,
                ffmpeg_ready,
                node_ready,
                ytdlp_ready,
                ytdlp_ejs_ready,
                wikipedia_ready,
                youtube_ready,
                fast_text_ready,
                fallback_tts_ready,
                persona_library_ready,
                fallback_preview_ready,
            ]
        )
        live_ready = quality_generation_ready and fast_generation_ready
        errors = [f"{check.name}: {check.detail}" for check in checks if not check.ready]

        return ReadinessReport(
            status="ok" if live_ready else "degraded",
            fixture_mode=False,
            live_ready=live_ready,
            quality_generation_ready=quality_generation_ready,
            fast_generation_ready=fast_generation_ready,
            database_ready=database_ready,
            ffmpeg_ready=ffmpeg_ready,
            node_ready=node_ready,
            ytdlp_ready=ytdlp_ready,
            ytdlp_ejs_ready=ytdlp_ejs_ready,
            wikipedia_ready=wikipedia_ready,
            youtube_ready=youtube_ready,
            quality_text_ready=quality_text_ready,
            fast_text_ready=fast_text_ready,
            quality_tts_ready=quality_tts_ready,
            fallback_tts_ready=fallback_tts_ready,
            voice_library_ready=persona_library_ready,
            persona_library_ready=persona_library_ready,
            certified_persona_count=certified_persona_count,
            quality_preview_ready=quality_preview_ready,
            fallback_preview_ready=fallback_preview_ready,
            text_runtime=self.settings.text_runtime,
            tts_provider=self.settings.tts_provider,
            job_count=job_count,
            checks=checks,
            errors=errors,
            quality_failure_detail=self._build_failure_detail(
                "quality",
                quality_generation_ready,
                checks,
                required_checks=[
                    "database",
                    "ffmpeg",
                    "node",
                    "yt_dlp",
                    "yt_dlp_ejs",
                    "wikipedia",
                    "youtube",
                    "quality_text",
                    "quality_tts",
                    "persona_library",
                    "quality_preview",
                ],
            ),
            fast_failure_detail=self._build_failure_detail(
                "fast",
                fast_generation_ready,
                checks,
                required_checks=[
                    "database",
                    "ffmpeg",
                    "node",
                    "yt_dlp",
                    "yt_dlp_ejs",
                    "wikipedia",
                    "youtube",
                    "fast_text",
                    "fallback_tts",
                    "persona_library",
                    "fallback_preview",
                ],
            ),
            live_failure_detail=self._build_failure_detail(
                "live",
                live_ready,
                checks,
                required_checks=[check.name for check in checks],
            ),
        )

    def _check_database(self) -> tuple[int, bool, str]:
        try:
            job_count = len(self.repository.list_jobs())
        except Exception as exc:  # noqa: BLE001
            return 0, False, str(exc)
        return job_count, True, f"SQLite reachable; {job_count} jobs recorded."

    @staticmethod
    def _check_binary(name: str) -> tuple[bool, str]:
        path = which(name)
        if path is None:
            return False, f"{name} is not on PATH."
        return True, f"Using {path}"

    @staticmethod
    def _check_module(module_name: str, success_detail: str) -> tuple[bool, str]:
        if importlib.util.find_spec(module_name) is None:
            return False, f"{module_name} is not installed."
        return True, success_detail

    def _check_wikipedia(self) -> tuple[bool, str]:
        try:
            action_client = WikipediaActionClient(self.settings)
            rest_client = WikipediaRestClient(self.settings)
            action_results = action_client.search("Containerization", limit=1)
            rest_results = rest_client.search_pages("Containerization", limit=1)
            if not action_results or not rest_results:
                return False, "Wikipedia search returned no results."
            page = rest_client.get_page(action_results[0]["title"])
            lead = page.get("lead", "")
            if not lead:
                return False, "Wikipedia page load succeeded but lead extraction was empty."
            return True, f"Wikipedia live query ok for {page['title']}."
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def _check_youtube(self) -> tuple[bool, str]:
        try:
            client = YouTubeSearchClient(self.settings)
            results = client.search("container shipping overview", max_results=1)
            if not results:
                return False, "YouTube live search returned no results."
            title = results[0].get("title") or results[0].get("id") or "unknown"
            return True, f"YouTube live search ok: {title}"
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def _check_persona_library(self) -> tuple[bool, str, int]:
        try:
            certified_count = self.voice_library.certified_persona_count()
            if certified_count < self.settings.persona_min_ready_count:
                return (
                    False,
                    (
                        f"{certified_count} certified personas available; "
                        f"{self.settings.persona_min_ready_count} required."
                    ),
                    certified_count,
                )
            return (
                True,
                f"{certified_count} certified personas ready for selection.",
                certified_count,
            )
        except Exception as exc:  # noqa: BLE001
            return False, str(exc), 0

    def _check_preview_resolution(self, mode: str) -> tuple[bool, str]:
        try:
            defaults = self.voice_library.default_pair()
            persona_id = (
                defaults.host_a_persona_id if mode == "quality" else defaults.host_b_persona_id
            )
            provider_name = (
                "chatterbox_mlx_final" if mode == "quality" else "chatterbox_mlx_preview"
            )
            resolved = self.voice_library.resolve_for_provider(persona_id, provider_name)
            return (
                True,
                (
                    f"{resolved.persona.display_name} -> {resolved.provider_voice_id} "
                    f"on {provider_name}"
                ),
            )
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    @staticmethod
    def _check_text_model(model_name: str) -> tuple[bool, str]:
        try:
            return True, probe_text_model_load(model_name)
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    @staticmethod
    def _check_tts_model(model_name: str) -> tuple[bool, str]:
        try:
            return True, probe_tts_model_load(model_name)
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    @staticmethod
    def _build_failure_detail(
        label: str,
        ready: bool,
        checks: list[ReadinessCheck],
        *,
        required_checks: list[str],
    ) -> str:
        if ready:
            return f"{label} mode is ready."
        lookup = {check.name: check for check in checks}
        failed = [
            f"{name}: {lookup[name].detail}" for name in required_checks if not lookup[name].ready
        ]
        return f"{label} mode is not ready. {'; '.join(failed)}"
