from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import PersonaJobRecord, PersonaRecord
from app.db.session import session_scope
from app.schemas.voice import PersonaJobResponse, VoicePersona


class PersonaRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def list_personas(self) -> list[VoicePersona]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(PersonaRecord).order_by(
                    PersonaRecord.fixture_seed.desc(),
                    PersonaRecord.created_at.asc(),
                    PersonaRecord.display_name.asc(),
                )
            ).all()
            return [self._persona_from_record(record) for record in records]

    def get_persona(self, persona_id: str) -> VoicePersona | None:
        with session_scope(self.session_factory) as session:
            record = session.get(PersonaRecord, persona_id)
            if record is None:
                return None
            return self._persona_from_record(record)

    def get_persona_by_name(self, display_name: str) -> VoicePersona | None:
        with session_scope(self.session_factory) as session:
            record = session.scalar(
                select(PersonaRecord).where(PersonaRecord.display_name == display_name)
            )
            if record is None:
                return None
            return self._persona_from_record(record)

    def save_persona(self, persona: VoicePersona) -> VoicePersona:
        with session_scope(self.session_factory) as session:
            record = session.get(PersonaRecord, persona.persona_id)
            if record is None:
                record = PersonaRecord(id=persona.persona_id)
                session.add(record)
            record.display_name = persona.display_name
            record.source_type = persona.source_type
            record.source_ref = persona.source_ref
            record.ref_audio_path = persona.ref_audio_path
            record.anchor_audio_path = persona.anchor_audio_path
            record.conditioning_long_path = persona.conditioning_long_path
            record.speaker_embedding_path = persona.speaker_embedding_path
            record.duration_sec = persona.duration_sec
            record.training_status = persona.training_status
            record.training_progress = persona.training_progress
            record.training_job_id = persona.training_job_id
            record.training_error = persona.training_error
            record.training_audio_seconds = persona.training_audio_seconds
            record.training_source_duration_seconds = persona.training_source_duration_seconds
            record.certification_status = persona.certification_status
            record.certification_error = persona.certification_error
            record.certification_report_json = persona.certification_report
            record.render_profile_json = persona.render_profile
            record.anchor_candidates_json = list(persona.anchor_candidates)
            record.fixture_seed = persona.fixture_seed
            record.certified_profile_version = persona.certified_profile_version
            session.flush()
            session.refresh(record)
            return self._persona_from_record(record)

    def delete_persona(self, persona_id: str) -> bool:
        with session_scope(self.session_factory) as session:
            record = session.get(PersonaRecord, persona_id)
            if record is None:
                return False
            session.delete(record)
            return True

    def create_job(
        self,
        persona_id: str,
        job_type: str,
        payload: dict[str, object],
        *,
        progress: float = 0.05,
    ) -> PersonaJobResponse:
        with session_scope(self.session_factory) as session:
            record = PersonaJobRecord(
                persona_id=persona_id,
                job_type=job_type,
                status="queued",
                progress=progress,
                payload_json=payload,
            )
            session.add(record)
            session.flush()
            session.refresh(record)
            return self._job_from_record(record)

    def update_job(
        self,
        job_id: int,
        *,
        status: str | None = None,
        progress: float | None = None,
        result: dict[str, object] | None = None,
        error: str | None = None,
    ) -> PersonaJobResponse:
        with session_scope(self.session_factory) as session:
            record = session.get(PersonaJobRecord, job_id)
            if record is None:
                raise KeyError(f"Unknown persona job: {job_id}")
            if status is not None:
                record.status = status
            if progress is not None:
                record.progress = progress
            if result is not None:
                record.result_json = result
            if error is not None:
                record.error = error
            session.flush()
            session.refresh(record)
            return self._job_from_record(record)

    def get_job(self, job_id: int) -> PersonaJobResponse | None:
        with session_scope(self.session_factory) as session:
            record = session.get(PersonaJobRecord, job_id)
            if record is None:
                return None
            return self._job_from_record(record)

    def list_jobs_for_persona(self, persona_id: str) -> list[PersonaJobResponse]:
        with session_scope(self.session_factory) as session:
            records = session.scalars(
                select(PersonaJobRecord)
                .where(PersonaJobRecord.persona_id == persona_id)
                .order_by(PersonaJobRecord.created_at.desc())
            ).all()
            return [self._job_from_record(record) for record in records]

    @staticmethod
    def _persona_from_record(record: PersonaRecord) -> VoicePersona:
        return VoicePersona(
            persona_id=record.id,
            display_name=record.display_name,
            source_type=record.source_type,  # type: ignore[arg-type]
            source_ref=record.source_ref,
            ref_audio_path=record.ref_audio_path,
            anchor_audio_path=record.anchor_audio_path,
            conditioning_long_path=record.conditioning_long_path,
            speaker_embedding_path=record.speaker_embedding_path,
            duration_sec=record.duration_sec,
            training_status=record.training_status,  # type: ignore[arg-type]
            training_progress=record.training_progress,
            training_job_id=record.training_job_id,
            training_error=record.training_error,
            training_audio_seconds=record.training_audio_seconds,
            training_source_duration_seconds=record.training_source_duration_seconds,
            certification_status=record.certification_status,  # type: ignore[arg-type]
            certification_error=record.certification_error,
            certification_report=dict(record.certification_report_json or {})
            if record.certification_report_json
            else None,
            render_profile=dict(record.render_profile_json or {})
            if record.render_profile_json
            else None,
            anchor_candidates=[
                dict(item)
                for item in (record.anchor_candidates_json or [])
                if isinstance(item, dict)
            ],
            fixture_seed=record.fixture_seed,
            certified_profile_version=record.certified_profile_version,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _job_from_record(record: PersonaJobRecord) -> PersonaJobResponse:
        return PersonaJobResponse(
            id=record.id,
            persona_id=record.persona_id,
            job_type=record.job_type,  # type: ignore[arg-type]
            status=record.status,  # type: ignore[arg-type]
            progress=record.progress,
            result=dict(record.result_json or {}) if record.result_json else None,
            error=record.error,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
