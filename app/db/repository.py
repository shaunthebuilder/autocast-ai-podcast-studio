from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.naming import contextual_artifact_basename
from app.db.models import (
    AudioSegmentRecord,
    ClaimRecord,
    EvaluationRecord,
    JobRecord,
    ScriptTurnRecord,
    SourceRecord,
)
from app.db.session import session_scope
from app.schemas.audio import AudioSegment
from app.schemas.evals import StageEvaluation
from app.schemas.job import JobStage, JobStatus, JobSummary
from app.schemas.request import PodcastRequest
from app.schemas.research import EvidenceClaim, SourceDocument
from app.schemas.script import ScriptTurn


class JobRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def create_job(self, request: PodcastRequest, fixture_mode: bool) -> None:
        with session_scope(self.session_factory) as session:
            record = JobRecord(
                id=request.job_id,
                topic=request.topic,
                audience=request.audience,
                angle=request.angle,
                target_length_min=request.target_length_min,
                mode=request.mode,
                language=request.language,
                status=JobStatus.QUEUED.value,
                current_stage=JobStage.REQUEST_INTAKE.value,
                fixture_mode=fixture_mode,
                metadata_json={
                    "artifact_basename": contextual_artifact_basename(
                        request.topic,
                        request.job_id,
                    ),
                    "host_a_persona_id": request.host_a_persona_id,
                    "host_b_persona_id": request.host_b_persona_id,
                },
            )
            session.add(record)

    def update_job(
        self,
        job_id: str,
        *,
        status: JobStatus | None = None,
        stage: JobStage | None = None,
        warnings: list[str] | None = None,
        error_message: str | None = None,
        metadata: dict[str, Any] | None = None,
        finished: bool = False,
    ) -> None:
        with session_scope(self.session_factory) as session:
            record = session.get(JobRecord, job_id)
            if record is None:
                raise KeyError(f"Unknown job: {job_id}")
            if status is not None:
                record.status = status.value
            if stage is not None:
                record.current_stage = stage.value
            if warnings is not None:
                record.warnings = warnings
            if error_message is not None:
                record.error_message = error_message
            if metadata is not None:
                record.metadata_json = metadata
            if finished:
                record.finished_at = datetime.now(UTC)

    def append_warning(self, job_id: str, warning: str) -> None:
        with session_scope(self.session_factory) as session:
            record = session.get(JobRecord, job_id)
            if record is None:
                raise KeyError(f"Unknown job: {job_id}")
            warnings = list(record.warnings or [])
            warnings.append(warning)
            record.warnings = warnings

    def get_job_record(self, job_id: str) -> JobRecord | None:
        with session_scope(self.session_factory) as session:
            record = session.get(JobRecord, job_id)
            if record is None:
                return None
            session.expunge(record)
            return record

    def get_job_summary(self, job_id: str) -> JobSummary | None:
        record = self.get_job_record(job_id)
        if record is None:
            return None
        return JobSummary(
            job_id=record.id,
            topic=record.topic,
            status=JobStatus(record.status),
            current_stage=JobStage(record.current_stage),
            warnings=list(record.warnings or []),
            error_message=record.error_message,
            metadata=dict(record.metadata_json or {}),
            created_at=record.created_at,
            updated_at=record.updated_at,
            finished_at=record.finished_at,
        )

    def list_jobs(self) -> list[JobSummary]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(select(JobRecord).order_by(JobRecord.created_at.desc())).all()
            return [
                JobSummary(
                    job_id=record.id,
                    topic=record.topic,
                    status=JobStatus(record.status),
                    current_stage=JobStage(record.current_stage),
                    warnings=list(record.warnings or []),
                    error_message=record.error_message,
                    metadata=dict(record.metadata_json or {}),
                    created_at=record.created_at,
                    updated_at=record.updated_at,
                    finished_at=record.finished_at,
                )
                for record in records
            ]

    def delete_job(self, job_id: str) -> bool:
        with session_scope(self.session_factory) as session:
            record = session.get(JobRecord, job_id)
            if record is None:
                return False
            session.execute(
                text("DELETE FROM source_fts WHERE job_id = :job_id"),
                {"job_id": job_id},
            )
            session.execute(delete(SourceRecord).where(SourceRecord.job_id == job_id))
            session.execute(delete(ClaimRecord).where(ClaimRecord.job_id == job_id))
            session.execute(delete(ScriptTurnRecord).where(ScriptTurnRecord.job_id == job_id))
            session.execute(delete(AudioSegmentRecord).where(AudioSegmentRecord.job_id == job_id))
            session.execute(delete(EvaluationRecord).where(EvaluationRecord.job_id == job_id))
            session.delete(record)
            return True

    def delete_all_jobs(self) -> int:
        with session_scope(self.session_factory) as session:
            job_ids = session.scalars(select(JobRecord.id)).all()
            if not job_ids:
                return 0
            session.execute(text("DELETE FROM source_fts"))
            session.execute(delete(SourceRecord))
            session.execute(delete(ClaimRecord))
            session.execute(delete(ScriptTurnRecord))
            session.execute(delete(AudioSegmentRecord))
            session.execute(delete(EvaluationRecord))
            session.execute(delete(JobRecord))
            return len(job_ids)

    def merge_job_metadata(self, job_id: str, metadata: dict[str, Any]) -> None:
        with session_scope(self.session_factory) as session:
            record = session.get(JobRecord, job_id)
            if record is None:
                raise KeyError(f"Unknown job: {job_id}")
            merged = dict(record.metadata_json or {})
            merged.update(metadata)
            record.metadata_json = merged

    def mark_running_jobs_failed(self, reason: str) -> int:
        updated = 0
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(JobRecord).where(JobRecord.status == JobStatus.RUNNING.value)
            ).all()
            for record in records:
                record.status = JobStatus.FAILED.value
                record.current_stage = JobStage.FINALIZATION.value
                record.error_message = reason
                record.finished_at = datetime.now(UTC)
                updated += 1
        return updated

    def replace_sources(self, job_id: str, sources: list[SourceDocument]) -> None:
        with session_scope(self.session_factory) as session:
            session.execute(delete(SourceRecord).where(SourceRecord.job_id == job_id))
            session.execute(
                text("DELETE FROM source_fts WHERE job_id = :job_id"), {"job_id": job_id}
            )
            for source in sources:
                record = SourceRecord(
                    source_id=source.source_id,
                    job_id=job_id,
                    platform=source.platform,
                    title=source.title,
                    url=source.url,
                    source_kind=source.source_kind,
                    text_path=source.text_path,
                    summary=source.summary,
                    cleaned_text=source.cleaned_text,
                    quality_score=source.quality_score,
                    language=source.language,
                    content_hash=source.content_hash,
                    last_updated_at=source.last_updated_at,
                    retrieved_at=source.retrieved_at,
                    metadata_json=source.model_dump(
                        mode="json",
                        exclude={
                            "source_id",
                            "platform",
                            "title",
                            "url",
                            "source_kind",
                            "text_path",
                            "summary",
                            "cleaned_text",
                            "quality_score",
                            "language",
                            "content_hash",
                            "last_updated_at",
                            "retrieved_at",
                        },
                    ),
                )
                session.add(record)
                session.execute(
                    text(
                        "INSERT INTO source_fts (source_id, job_id, title, cleaned_text, summary) "
                        "VALUES (:source_id, :job_id, :title, :cleaned_text, :summary)"
                    ),
                    {
                        "source_id": source.source_id,
                        "job_id": job_id,
                        "title": source.title,
                        "cleaned_text": source.cleaned_text,
                        "summary": source.summary,
                    },
                )

    def get_sources(self, job_id: str) -> list[SourceDocument]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(SourceRecord)
                .where(SourceRecord.job_id == job_id)
                .order_by(SourceRecord.source_id)
            ).all()
            return [self._source_from_record(record) for record in records]

    def search_sources(self, job_id: str, query: str, limit: int = 8) -> list[dict[str, Any]]:
        with session_scope(self.session_factory) as session:
            rows = session.execute(
                text(
                    "SELECT source_id, title, summary FROM source_fts "
                    "WHERE job_id = :job_id AND source_fts MATCH :query LIMIT :limit"
                ),
                {"job_id": job_id, "query": query, "limit": limit},
            )
            return [dict(row._mapping) for row in rows]

    def replace_claims(self, job_id: str, claims: list[EvidenceClaim]) -> None:
        with session_scope(self.session_factory) as session:
            session.execute(delete(ClaimRecord).where(ClaimRecord.job_id == job_id))
            for claim in claims:
                session.add(
                    ClaimRecord(
                        claim_id=claim.claim_id,
                        job_id=job_id,
                        claim_text=claim.claim_text,
                        subtopic=claim.subtopic,
                        supporting_source_ids=claim.supporting_source_ids,
                        confidence=claim.confidence,
                        contradictions=claim.contradictions,
                        status=claim.status,
                        support_reason=claim.support_reason,
                    )
                )

    def get_claims(self, job_id: str) -> list[EvidenceClaim]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(ClaimRecord)
                .where(ClaimRecord.job_id == job_id)
                .order_by(ClaimRecord.claim_id)
            ).all()
            return [
                EvidenceClaim(
                    claim_id=record.claim_id,
                    claim_text=record.claim_text,
                    subtopic=record.subtopic,
                    supporting_source_ids=list(record.supporting_source_ids),
                    confidence=record.confidence,
                    contradictions=list(record.contradictions),
                    status=record.status,
                    support_reason=record.support_reason,
                )
                for record in records
            ]

    def replace_script_turns(
        self, job_id: str, turns: list[ScriptTurn], cache_keys: list[str]
    ) -> None:
        with session_scope(self.session_factory) as session:
            session.execute(delete(ScriptTurnRecord).where(ScriptTurnRecord.job_id == job_id))
            for turn, cache_key in zip(turns, cache_keys, strict=True):
                session.add(
                    ScriptTurnRecord(
                        job_id=job_id,
                        turn_id=turn.turn_id,
                        speaker=turn.speaker,
                        role=turn.role,
                        emotion=turn.emotion,
                        pause_before_ms=turn.pause_before_ms,
                        pause_after_ms=turn.pause_after_ms,
                        speaking_rate=turn.speaking_rate,
                        text=turn.text,
                        estimated_seconds=turn.estimated_seconds,
                        source_refs=turn.source_refs,
                        cache_key=cache_key,
                    )
                )

    def get_script_turns(self, job_id: str) -> list[ScriptTurn]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(ScriptTurnRecord)
                .where(ScriptTurnRecord.job_id == job_id)
                .order_by(ScriptTurnRecord.turn_id)
            ).all()
            return [
                ScriptTurn(
                    turn_id=record.turn_id,
                    speaker=record.speaker,
                    role=record.role,
                    emotion=record.emotion,
                    pause_before_ms=record.pause_before_ms,
                    pause_after_ms=record.pause_after_ms,
                    speaking_rate=record.speaking_rate,
                    text=record.text,
                    estimated_seconds=record.estimated_seconds,
                    source_refs=list(record.source_refs),
                )
                for record in records
            ]

    def get_script_cache_keys(self, job_id: str) -> dict[int, str]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(ScriptTurnRecord)
                .where(ScriptTurnRecord.job_id == job_id)
                .order_by(ScriptTurnRecord.turn_id)
            ).all()
            return {record.turn_id: record.cache_key for record in records}

    def replace_audio_segments(self, job_id: str, segments: list[AudioSegment]) -> None:
        with session_scope(self.session_factory) as session:
            session.execute(delete(AudioSegmentRecord).where(AudioSegmentRecord.job_id == job_id))
            for segment in segments:
                session.add(
                    AudioSegmentRecord(
                        segment_id=segment.segment_id,
                        job_id=job_id,
                        turn_id=segment.turn_id,
                        speaker=segment.speaker,
                        voice_id=segment.voice_id,
                        wav_path=segment.wav_path,
                        duration_seconds=segment.duration_seconds,
                        cache_key=segment.cache_key,
                    )
                )

    def get_audio_segments(self, job_id: str) -> list[AudioSegment]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(AudioSegmentRecord)
                .where(AudioSegmentRecord.job_id == job_id)
                .order_by(AudioSegmentRecord.turn_id)
            ).all()
            return [
                AudioSegment(
                    segment_id=record.segment_id,
                    turn_id=record.turn_id,
                    speaker=record.speaker,
                    voice_id=record.voice_id,
                    wav_path=record.wav_path,
                    duration_seconds=record.duration_seconds,
                    cache_key=record.cache_key,
                )
                for record in records
            ]

    def add_evaluation(
        self, job_id: str, stage: str, attempt: int, evaluation: StageEvaluation
    ) -> None:
        with session_scope(self.session_factory) as session:
            session.add(
                EvaluationRecord(
                    job_id=job_id,
                    stage=stage,
                    attempt=attempt,
                    passed=evaluation.pass_,
                    score=evaluation.score,
                    payload_json=evaluation.model_dump(by_alias=True),
                )
            )

    def get_evaluations(self, job_id: str) -> list[dict[str, Any]]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(EvaluationRecord)
                .where(EvaluationRecord.job_id == job_id)
                .order_by(EvaluationRecord.id)
            ).all()
            return [
                {
                    "stage": record.stage,
                    "attempt": record.attempt,
                    "passed": record.passed,
                    "score": record.score,
                    "payload": record.payload_json,
                    "created_at": record.created_at.isoformat(),
                }
                for record in records
            ]

    @staticmethod
    def _source_from_record(record: SourceRecord) -> SourceDocument:
        metadata = dict(record.metadata_json or {})
        return SourceDocument(
            source_id=record.source_id,
            platform=record.platform,  # type: ignore[arg-type]
            url=record.url,
            title=record.title,
            source_kind=record.source_kind,
            retrieved_at=record.retrieved_at,
            content_hash=record.content_hash,
            text_path=record.text_path,
            summary=record.summary,
            quality_score=record.quality_score,
            language=record.language,
            last_updated_at=record.last_updated_at,
            cleaned_text=record.cleaned_text,
            **metadata,
        )
