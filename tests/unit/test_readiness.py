from __future__ import annotations

from pathlib import Path

from app.core.settings import Settings
from app.db.migrations import run_migrations
from app.db.persona_repository import PersonaRepository
from app.db.repository import JobRepository
from app.db.session import create_session_factory, create_sqlite_engine
from app.services.readiness import ReadinessService
from app.services.tts.persona_manager import PersonaManager
from app.services.tts.personas import VoicePersonaLibrary


def _persona_library(settings: Settings) -> VoicePersonaLibrary:
    repository = PersonaRepository(create_session_factory(settings.database_path))
    manager = PersonaManager(settings, repository)
    if settings.enable_fixture_mode:
        manager.ensure_fixture_personas()
    return VoicePersonaLibrary(repository, settings)


def test_fixture_readiness_short_circuits_live_probes(tmp_path: Path):
    database_path = tmp_path / "data" / "autocast.db"
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_sqlite_engine(database_path)
    run_migrations(engine)
    repository = JobRepository(create_session_factory(database_path))
    settings = Settings(
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=database_path,
        preview_dir=tmp_path / "data" / "previews",
        enable_fixture_mode=True,
    )
    report = ReadinessService(settings, repository, _persona_library(settings)).report(force=True)
    assert report.fixture_mode is True
    assert report.quality_generation_ready is True
    assert report.fast_generation_ready is True
    assert report.live_ready is False
    assert report.voice_library_ready is True
    assert report.persona_library_ready is True
    assert report.certified_persona_count >= 2


def test_live_failure_detail_names_missing_checks(tmp_path: Path, monkeypatch):
    database_path = tmp_path / "data" / "autocast.db"
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_sqlite_engine(database_path)
    run_migrations(engine)
    repository = JobRepository(create_session_factory(database_path))
    settings = Settings(
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=database_path,
        preview_dir=tmp_path / "data" / "previews",
        readiness_cache_ttl_seconds=0,
    )
    service = ReadinessService(settings, repository, _persona_library(settings))

    monkeypatch.setattr(service, "_check_database", lambda: (0, True, "db ok"))
    monkeypatch.setattr(service, "_check_binary", lambda name: (name == "ffmpeg", f"{name} check"))
    monkeypatch.setattr(service, "_check_module", lambda module_name, detail: (True, detail))
    monkeypatch.setattr(service, "_check_wikipedia", lambda: (True, "wiki ok"))
    monkeypatch.setattr(service, "_check_youtube", lambda: (True, "youtube ok"))
    monkeypatch.setattr(service, "_check_text_model", lambda model_name: (True, f"{model_name} ok"))
    monkeypatch.setattr(service, "_check_persona_library", lambda: (True, "personas ok", 2))
    monkeypatch.setattr(
        service,
        "_check_preview_resolution",
        lambda mode: (True, f"{mode} preview ok"),
    )
    monkeypatch.setattr(
        service,
        "_check_tts_model",
        lambda model_name: (True, f"{model_name} ok"),
    )

    report = service.report(force=True)
    assert report.live_ready is False
    assert "node: node check" in report.quality_failure_detail
    assert "node: node check" in report.live_failure_detail
    assert report.voice_library_ready is True
    assert report.persona_library_ready is True
    assert report.quality_preview_ready is True
    assert report.fallback_preview_ready is True
