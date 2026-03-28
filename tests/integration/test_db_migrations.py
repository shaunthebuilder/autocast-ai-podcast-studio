from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from app.db.migrations import run_migrations
from app.db.repository import JobRepository
from app.db.session import create_session_factory, create_sqlite_engine
from app.schemas.audio import AudioSegment
from app.schemas.request import PodcastRequest
from app.schemas.research import EvidenceClaim, SourceDocument


def _job_request(job_id: str, topic: str) -> PodcastRequest:
    return PodcastRequest(
        job_id=job_id,
        topic=topic,
        target_length_min=8,
        audience="general",
        angle="",
        host_a_persona_id="fixture_host_a",
        host_b_persona_id="fixture_host_b",
        mode="quality",
        language="en",
    )


def test_migrations_allow_repeated_per_job_ids(tmp_path: Path) -> None:
    database_path = tmp_path / "data" / "autocast.db"
    engine = create_sqlite_engine(database_path)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE jobs (
                    id VARCHAR(64) PRIMARY KEY,
                    topic TEXT NOT NULL,
                    audience TEXT,
                    angle TEXT,
                    target_length_min INTEGER NOT NULL,
                    mode VARCHAR(16) NOT NULL,
                    language VARCHAR(16) NOT NULL DEFAULT 'en',
                    status VARCHAR(32) NOT NULL DEFAULT 'queued',
                    current_stage VARCHAR(64) NOT NULL DEFAULT 'request_intake',
                    fixture_mode BOOLEAN NOT NULL DEFAULT 0,
                    warnings JSON NOT NULL DEFAULT '[]',
                    error_message TEXT,
                    metadata_json JSON NOT NULL DEFAULT '{}',
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    finished_at DATETIME
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE sources (
                    source_id VARCHAR(64) PRIMARY KEY,
                    job_id VARCHAR(64) NOT NULL,
                    platform VARCHAR(16) NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source_kind VARCHAR(32) NOT NULL,
                    text_path TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    cleaned_text TEXT NOT NULL DEFAULT '',
                    quality_score FLOAT NOT NULL DEFAULT 0.0,
                    language VARCHAR(16) NOT NULL DEFAULT 'en',
                    content_hash VARCHAR(128) NOT NULL,
                    last_updated_at DATETIME,
                    retrieved_at DATETIME NOT NULL,
                    metadata_json JSON NOT NULL DEFAULT '{}'
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE claims (
                    claim_id VARCHAR(64) PRIMARY KEY,
                    job_id VARCHAR(64) NOT NULL,
                    claim_text TEXT NOT NULL,
                    subtopic TEXT NOT NULL,
                    supporting_source_ids JSON NOT NULL DEFAULT '[]',
                    confidence FLOAT NOT NULL DEFAULT 0.0,
                    contradictions JSON NOT NULL DEFAULT '[]',
                    status VARCHAR(16) NOT NULL,
                    support_reason TEXT NOT NULL DEFAULT ''
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE audio_segments (
                    segment_id VARCHAR(64) PRIMARY KEY,
                    job_id VARCHAR(64) NOT NULL,
                    turn_id INTEGER NOT NULL,
                    speaker VARCHAR(32) NOT NULL,
                    voice_id VARCHAR(64) NOT NULL,
                    wav_path TEXT NOT NULL,
                    duration_seconds FLOAT NOT NULL DEFAULT 0.0,
                    cache_key VARCHAR(128) NOT NULL DEFAULT ''
                )
                """
            )
        )
        now = datetime.now(UTC).isoformat()
        conn.execute(
            text(
                """
                INSERT INTO jobs (
                    id, topic, audience, angle, target_length_min, mode, language, status,
                    current_stage, fixture_mode, warnings, error_message, metadata_json,
                    created_at, updated_at, finished_at
                ) VALUES (
                    :id, :topic, :audience, :angle, :target_length_min, :mode, :language, :status,
                    :current_stage, :fixture_mode, :warnings, :error_message, :metadata_json,
                    :created_at, :updated_at, :finished_at
                )
                """
            ),
            {
                "id": "job_legacy",
                "topic": "Legacy containerization",
                "audience": "general",
                "angle": "",
                "target_length_min": 8,
                "mode": "quality",
                "language": "en",
                "status": "queued",
                "current_stage": "request_intake",
                "fixture_mode": 0,
                "warnings": "[]",
                "error_message": None,
                "metadata_json": "{}",
                "created_at": now,
                "updated_at": now,
                "finished_at": None,
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO sources (
                    source_id, job_id, platform, title, url, source_kind, text_path, summary,
                    cleaned_text, quality_score, language, content_hash, last_updated_at,
                    retrieved_at, metadata_json
                ) VALUES (
                    :source_id, :job_id, :platform, :title, :url, :source_kind, :text_path,
                    :summary,
                    :cleaned_text, :quality_score, :language, :content_hash, :last_updated_at,
                    :retrieved_at, :metadata_json
                )
                """
            ),
            {
                "source_id": "src_wiki_01",
                "job_id": "job_legacy",
                "platform": "wikipedia",
                "title": "Shipping container",
                "url": "https://en.wikipedia.org/wiki/Shipping_container",
                "source_kind": "article",
                "text_path": "legacy/wiki.txt",
                "summary": "Legacy summary",
                "cleaned_text": "Legacy text",
                "quality_score": 0.8,
                "language": "en",
                "content_hash": "legacy-source",
                "last_updated_at": None,
                "retrieved_at": now,
                "metadata_json": "{}",
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO claims (
                    claim_id, job_id, claim_text, subtopic, supporting_source_ids,
                    confidence, contradictions, status, support_reason
                ) VALUES (
                    :claim_id, :job_id, :claim_text, :subtopic, :supporting_source_ids,
                    :confidence, :contradictions, :status, :support_reason
                )
                """
            ),
            {
                "claim_id": "claim_01",
                "job_id": "job_legacy",
                "claim_text": "Containers changed trade.",
                "subtopic": "Definition",
                "supporting_source_ids": '["src_wiki_01"]',
                "confidence": 0.7,
                "contradictions": "[]",
                "status": "supported",
                "support_reason": "Legacy support",
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO audio_segments (
                    segment_id, job_id, turn_id, speaker, voice_id, wav_path,
                    duration_seconds, cache_key
                ) VALUES (
                    :segment_id, :job_id, :turn_id, :speaker, :voice_id, :wav_path,
                    :duration_seconds, :cache_key
                )
                """
            ),
            {
                "segment_id": "seg_001",
                "job_id": "job_legacy",
                "turn_id": 1,
                "speaker": "Host A",
                "voice_id": "host_a_qwen",
                "wav_path": "legacy/seg_001.wav",
                "duration_seconds": 1.2,
                "cache_key": "legacy-cache",
            },
        )

    run_migrations(engine)
    session_factory = create_session_factory(database_path)
    repository = JobRepository(session_factory)

    repository.create_job(_job_request("job_repeat_a", "Containerization A"), fixture_mode=False)
    repository.create_job(_job_request("job_repeat_b", "Containerization B"), fixture_mode=False)

    repeated_source = SourceDocument(
        source_id="src_wiki_01",
        platform="wikipedia",
        url="https://en.wikipedia.org/wiki/Containerization",
        title="Containerization",
        source_kind="article",
        content_hash="repeat-source",
        text_path="outputs/job_repeat/source.txt",
        summary="Repeat summary",
        quality_score=0.9,
        cleaned_text="Repeat cleaned text",
    )
    repeated_claim = EvidenceClaim(
        claim_id="claim_01",
        claim_text="Containerization accelerated trade.",
        subtopic="Impact",
        supporting_source_ids=["src_wiki_01"],
        confidence=0.9,
        contradictions=[],
        status="supported",
        support_reason="Repeat support",
    )
    repeated_segment = AudioSegment(
        segment_id="seg_001",
        turn_id=1,
        speaker="Host A",
        voice_id="host_a_qwen",
        wav_path="outputs/job_repeat/audio/seg_001.wav",
        duration_seconds=1.5,
        cache_key="repeat-cache",
    )

    repository.replace_sources("job_repeat_a", [repeated_source])
    repository.replace_sources("job_repeat_b", [repeated_source])
    repository.replace_claims("job_repeat_a", [repeated_claim])
    repository.replace_claims("job_repeat_b", [repeated_claim])
    repository.replace_audio_segments("job_repeat_a", [repeated_segment])
    repository.replace_audio_segments("job_repeat_b", [repeated_segment])

    assert [source.source_id for source in repository.get_sources("job_legacy")] == ["src_wiki_01"]
    assert [source.source_id for source in repository.get_sources("job_repeat_a")] == [
        "src_wiki_01"
    ]
    assert [source.source_id for source in repository.get_sources("job_repeat_b")] == [
        "src_wiki_01"
    ]
    assert [claim.claim_id for claim in repository.get_claims("job_repeat_a")] == ["claim_01"]
    assert [claim.claim_id for claim in repository.get_claims("job_repeat_b")] == ["claim_01"]
    assert [segment.segment_id for segment in repository.get_audio_segments("job_repeat_a")] == [
        "seg_001"
    ]
    assert [segment.segment_id for segment in repository.get_audio_segments("job_repeat_b")] == [
        "seg_001"
    ]
