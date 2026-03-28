from __future__ import annotations

import tempfile
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from threading import Lock
from uuid import uuid4

import librosa
import numpy as np
import soundfile as sf

from app.core.naming import slugify_topic
from app.core.settings import Settings
from app.db.persona_repository import PersonaRepository
from app.schemas.voice import PersonaCreateResponse, PersonaJobResponse, VoicePersona
from app.services.tts.base import save_audio_array
from app.services.tts.chatterbox_engine import ChatterboxMLEngine
from app.services.tts.persona_identity import identity_scorer
from app.services.tts.persona_ingest import (
    cleanup_tmp,
    download_youtube_audio,
    ensure_fixture_reference_audio,
    normalize_and_trim,
    probe_duration,
    save_upload_tmp,
)

CERTIFICATION_PROMPTS = [
    ("natural", "The weather is calm now. Stay with me and speak clearly."),
    ("news", "Tonight, we deliver a direct statement with confidence and control."),
    ("drama_movie", "No. Listen to me. This changes everything, and it changes now."),
]


class PersonaError(Exception):
    pass


class PersonaManager:
    def __init__(self, settings: Settings, repository: PersonaRepository) -> None:
        self.settings = settings
        self.repository = repository
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="persona-jobs")
        self._futures: dict[int, Future[None]] = {}
        self._lock = Lock()
        self._preview_text = (
            "The argument gets interesting when the evidence survives pressure, "
            "not when the headline gets louder."
        )

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)

    def ensure_fixture_personas(self) -> None:
        if not self.settings.enable_fixture_mode:
            return
        seeds = (
            ("fixture_host_a", "Fixture Host A", 180.0),
            ("fixture_host_b", "Fixture Host B", 260.0),
        )
        for persona_id, display_name, frequency in seeds:
            if self.repository.get_persona(persona_id) is not None:
                continue
            persona_dir = self.settings.persona_dir / persona_id
            reference_path = persona_dir / "reference_full.wav"
            anchor_path = persona_dir / "anchor_short.wav"
            conditioning_path = persona_dir / "conditioning_long.wav"
            ensure_fixture_reference_audio(
                reference_path,
                sample_rate=self.settings.persona_audio_sample_rate,
                seconds=14.0,
                frequency=frequency,
            )
            ensure_fixture_reference_audio(
                anchor_path,
                sample_rate=self.settings.persona_audio_sample_rate,
                seconds=10.0,
                frequency=frequency,
            )
            ensure_fixture_reference_audio(
                conditioning_path,
                sample_rate=self.settings.persona_audio_sample_rate,
                seconds=14.0,
                frequency=frequency,
            )
            embedding = identity_scorer.embedding_from_audio_path(anchor_path)
            embedding_path = persona_dir / "speaker_embedding.npy"
            identity_scorer.save_embedding(embedding, embedding_path)
            self.repository.save_persona(
                VoicePersona(
                    persona_id=persona_id,
                    display_name=display_name,
                    source_type="fixture",
                    source_ref="fixture://seed",
                    ref_audio_path=str(reference_path),
                    anchor_audio_path=str(anchor_path),
                    conditioning_long_path=str(conditioning_path),
                    speaker_embedding_path=str(embedding_path),
                    duration_sec=14.0,
                    training_status="completed",
                    training_progress=1.0,
                    training_audio_seconds=14.0,
                    training_source_duration_seconds=14.0,
                    certification_status="certified",
                    certification_report={
                        "quality": {"duration_sec": 14.0, "speech_ratio": 1.0},
                        "fixture_seed": True,
                    },
                    render_profile={
                        "profile_version": 1,
                        "conditioning_seconds": 14.0,
                        "preview_model": self.settings.chatterbox_preview_model,
                        "final_model": self.settings.chatterbox_final_model,
                    },
                    anchor_candidates=[
                        {"path": str(anchor_path), "duration_sec": 10.0, "score": 1.0}
                    ],
                    certified_profile_version=1,
                    fixture_seed=True,
                )
            )

    def list_personas(self) -> list[VoicePersona]:
        if self.settings.enable_fixture_mode:
            self.ensure_fixture_personas()
        return self.repository.list_personas()

    def get_persona(self, persona_id: str) -> VoicePersona:
        persona = self.repository.get_persona(persona_id)
        if persona is None:
            raise KeyError(f"Unknown persona: {persona_id}")
        return persona

    def get_job(self, job_id: int) -> PersonaJobResponse:
        job = self.repository.get_job(job_id)
        if job is None:
            raise KeyError(f"Unknown persona job: {job_id}")
        return job

    def create_from_upload(
        self,
        *,
        display_name: str,
        file_bytes: bytes,
        filename: str,
    ) -> PersonaCreateResponse:
        upload_path = save_upload_tmp(self.settings, file_bytes, Path(filename).suffix or ".wav")
        return self._create_persona_job(
            display_name=display_name,
            source_type="upload",
            source_ref=filename,
            upload_path=str(upload_path),
            existing_persona_id=None,
            job_type="ingest",
        )

    def create_from_youtube(self, *, display_name: str, youtube_url: str) -> PersonaCreateResponse:
        return self._create_persona_job(
            display_name=display_name,
            source_type="youtube",
            source_ref=youtube_url,
            upload_path=None,
            existing_persona_id=None,
            job_type="ingest",
        )

    def retrain_from_upload(
        self,
        persona_id: str,
        *,
        file_bytes: bytes,
        filename: str,
    ) -> PersonaCreateResponse:
        self.get_persona(persona_id)
        upload_path = save_upload_tmp(self.settings, file_bytes, Path(filename).suffix or ".wav")
        return self._create_persona_job(
            display_name=self.get_persona(persona_id).display_name,
            source_type="upload",
            source_ref=filename,
            upload_path=str(upload_path),
            existing_persona_id=persona_id,
            job_type="retrain",
        )

    def retrain_from_youtube(self, persona_id: str, *, youtube_url: str) -> PersonaCreateResponse:
        self.get_persona(persona_id)
        return self._create_persona_job(
            display_name=self.get_persona(persona_id).display_name,
            source_type="youtube",
            source_ref=youtube_url,
            upload_path=None,
            existing_persona_id=persona_id,
            job_type="retrain",
        )

    def recertify(self, persona_id: str) -> PersonaCreateResponse:
        persona = self.get_persona(persona_id)
        if not persona.ref_audio_path:
            raise PersonaError("Persona reference audio is missing.")
        updated = self.repository.save_persona(
            persona.model_copy(
                update={
                    "training_status": "queued",
                    "training_progress": 0.56,
                    "training_error": None,
                    "certification_status": "pending",
                    "certification_error": None,
                }
            )
        )
        job = self.repository.create_job(
            persona_id,
            "recertify",
            {"persona_id": persona_id},
            progress=0.56,
        )
        updated = self.repository.save_persona(
            updated.model_copy(update={"training_job_id": job.id})
        )
        self._submit(job.id, self._run_recertify_job)
        return PersonaCreateResponse(persona=updated, job_id=job.id)

    def rename(self, persona_id: str, display_name: str) -> VoicePersona:
        persona = self.get_persona(persona_id)
        resolved_name = self._resolve_unique_name(display_name, exclude_persona_id=persona_id)
        return self.repository.save_persona(
            persona.model_copy(update={"display_name": resolved_name})
        )

    def delete(self, persona_id: str) -> dict[str, object]:
        persona = self.get_persona(persona_id)
        deleted_assets = False
        persona_dir = self.settings.persona_dir / persona.persona_id
        if persona_dir.exists():
            try:
                for preview in self.settings.preview_dir.glob(f"{persona.persona_id}__*.mp3"):
                    preview.unlink(missing_ok=True)
                for preview_wav in self.settings.preview_dir.glob(f"{persona.persona_id}__*.wav"):
                    preview_wav.unlink(missing_ok=True)
                import shutil

                shutil.rmtree(persona_dir)
                deleted_assets = True
            except OSError:
                deleted_assets = False
        deleted = self.repository.delete_persona(persona_id)
        return {"deleted": deleted, "persona_assets_deleted": deleted_assets}

    def preview_text(self) -> str:
        return self._preview_text

    def _create_persona_job(
        self,
        *,
        display_name: str,
        source_type: str,
        source_ref: str,
        upload_path: str | None,
        existing_persona_id: str | None,
        job_type: str,
    ) -> PersonaCreateResponse:
        persona_id = existing_persona_id or self._generate_persona_id(display_name)
        resolved_name = self._resolve_unique_name(
            display_name, exclude_persona_id=existing_persona_id
        )
        current = self.repository.get_persona(persona_id)
        persona = VoicePersona(
            persona_id=persona_id,
            display_name=resolved_name,
            source_type=source_type,  # type: ignore[arg-type]
            source_ref=source_ref,
            ref_audio_path=current.ref_audio_path if current is not None else None,
            anchor_audio_path=current.anchor_audio_path if current is not None else None,
            conditioning_long_path=current.conditioning_long_path if current is not None else None,
            speaker_embedding_path=current.speaker_embedding_path if current is not None else None,
            duration_sec=current.duration_sec if current is not None else None,
            training_status="queued",
            training_progress=0.05,
            training_job_id=current.training_job_id if current is not None else None,
            training_error=None,
            training_audio_seconds=current.training_audio_seconds if current is not None else None,
            training_source_duration_seconds=(
                current.training_source_duration_seconds if current is not None else None
            ),
            certification_status="pending",
            certification_error=None,
            certification_report=current.certification_report if current is not None else None,
            render_profile=current.render_profile if current is not None else None,
            anchor_candidates=current.anchor_candidates if current is not None else [],
            certified_profile_version=current.certified_profile_version
            if current is not None
            else 0,
            fixture_seed=current.fixture_seed if current is not None else False,
            created_at=current.created_at if current is not None else datetime.now(UTC),
        )
        saved = self.repository.save_persona(persona)
        job = self.repository.create_job(
            persona_id,
            job_type,
            {
                "persona_id": persona_id,
                "source_type": source_type,
                "source_ref": source_ref,
                "upload_path": upload_path,
            },
        )
        saved = self.repository.save_persona(saved.model_copy(update={"training_job_id": job.id}))
        self._submit(job.id, self._run_ingest_job)
        return PersonaCreateResponse(persona=saved, job_id=job.id)

    def _submit(self, job_id: int, fn) -> None:
        with self._lock:
            future = self.executor.submit(fn, job_id)
            self._futures[job_id] = future
            future.add_done_callback(
                lambda _future, *, resolved_job_id=job_id: self._forget_future(resolved_job_id)
            )

    def _forget_future(self, job_id: int) -> None:
        with self._lock:
            self._futures.pop(job_id, None)

    def _run_ingest_job(self, job_id: int) -> None:
        job = self.get_job(job_id)
        persona = self.get_persona(job.persona_id)
        try:
            self.repository.update_job(job_id, status="running", progress=0.1, error=None)
            self._save_persona_state(
                persona.persona_id,
                training_status="running",
                training_progress=0.1,
                training_job_id=job_id,
                training_error=None,
                certification_status="certifying",
                certification_error=None,
            )
            payload = self._raw_job_payload(job_id)
            if self.settings.enable_fixture_mode:
                updated = self._fixture_ingest(
                    self.get_persona(persona.persona_id),
                    source_type=str(payload["source_type"]),
                    source_ref=str(payload["source_ref"]),
                    progress_base=0.1,
                )
            else:
                updated = self._live_ingest(
                    self.get_persona(persona.persona_id),
                    source_type=str(payload["source_type"]),
                    source_ref=str(payload["source_ref"]),
                    upload_path=(
                        str(payload["upload_path"]) if payload.get("upload_path") else None
                    ),
                )
            self.repository.update_job(
                job_id,
                status="completed",
                progress=1.0,
                result={
                    "persona_id": updated.persona_id,
                    "certification_status": updated.certification_status,
                    "certified_profile_version": updated.certified_profile_version,
                },
                error=None,
            )
            self._save_persona_state(
                updated.persona_id,
                training_status="completed",
                training_progress=1.0,
                training_job_id=job_id,
                training_error=None,
                certification_status="certified",
                certification_error=None,
            )
        except Exception as exc:  # noqa: BLE001
            self.repository.update_job(job_id, status="failed", error=str(exc))
            current_persona = self.get_persona(persona.persona_id)
            self._save_persona_state(
                persona.persona_id,
                training_status="failed",
                training_progress=max(current_persona.training_progress, 0.05),
                training_job_id=job_id,
                training_error=str(exc),
                certification_status="rejected",
                certification_error=str(exc),
            )

    def _run_recertify_job(self, job_id: int) -> None:
        job = self.get_job(job_id)
        persona = self.get_persona(job.persona_id)
        try:
            self.repository.update_job(job_id, status="running", progress=0.56, error=None)
            self._save_persona_state(
                persona.persona_id,
                training_status="running",
                training_progress=0.56,
                training_job_id=job_id,
                training_error=None,
                certification_status="certifying",
                certification_error=None,
            )
            if self.settings.enable_fixture_mode:
                updated = self._fixture_ingest(
                    persona,
                    source_type=persona.source_type,
                    source_ref=persona.source_ref or "fixture://seed",
                    progress_base=0.56,
                )
            else:
                updated = self._certify_persona(persona, Path(persona.ref_audio_path or ""))
            self.repository.update_job(
                job_id,
                status="completed",
                progress=1.0,
                result={
                    "persona_id": updated.persona_id,
                    "certification_status": updated.certification_status,
                    "certified_profile_version": updated.certified_profile_version,
                },
                error=None,
            )
            self._save_persona_state(
                updated.persona_id,
                training_status="completed",
                training_progress=1.0,
                training_job_id=job_id,
                training_error=None,
                certification_status="certified",
                certification_error=None,
            )
        except Exception as exc:  # noqa: BLE001
            self.repository.update_job(job_id, status="failed", error=str(exc))
            current_persona = self.get_persona(persona.persona_id)
            self._save_persona_state(
                persona.persona_id,
                training_status="failed",
                training_progress=max(current_persona.training_progress, 0.56),
                training_job_id=job_id,
                training_error=str(exc),
                certification_status="rejected",
                certification_error=str(exc),
            )

    def _raw_job_payload(self, job_id: int) -> dict[str, object]:
        with self.repository.session_factory() as session:
            from app.db.models import PersonaJobRecord

            record = session.get(PersonaJobRecord, job_id)
            if record is None:
                raise KeyError(f"Unknown persona job: {job_id}")
            return dict(record.payload_json or {})

    def _save_persona_state(self, persona_id: str, **updates: object) -> VoicePersona:
        persona = self.get_persona(persona_id)
        return self.repository.save_persona(persona.model_copy(update=updates))

    def _fixture_ingest(
        self,
        persona: VoicePersona,
        *,
        source_type: str,
        source_ref: str,
        progress_base: float,
    ) -> VoicePersona:
        frequency = 180.0 + (stable_hash_float(persona.persona_id) * 120.0)
        persona_dir = self.settings.persona_dir / persona.persona_id
        reference_path = persona_dir / "reference_full.wav"
        anchor_path = persona_dir / "anchor_short.wav"
        conditioning_path = persona_dir / "conditioning_long.wav"
        ensure_fixture_reference_audio(
            reference_path,
            sample_rate=self.settings.persona_audio_sample_rate,
            seconds=16.0,
            frequency=frequency,
        )
        ensure_fixture_reference_audio(
            anchor_path,
            sample_rate=self.settings.persona_audio_sample_rate,
            seconds=10.0,
            frequency=frequency,
        )
        ensure_fixture_reference_audio(
            conditioning_path,
            sample_rate=self.settings.persona_audio_sample_rate,
            seconds=16.0,
            frequency=frequency,
        )
        embedding = identity_scorer.embedding_from_audio_path(anchor_path)
        embedding_path = persona_dir / "speaker_embedding.npy"
        identity_scorer.save_embedding(embedding, embedding_path)
        return self.repository.save_persona(
            persona.model_copy(
                update={
                    "source_type": source_type,
                    "source_ref": source_ref,
                    "ref_audio_path": str(reference_path),
                    "anchor_audio_path": str(anchor_path),
                    "conditioning_long_path": str(conditioning_path),
                    "speaker_embedding_path": str(embedding_path),
                    "duration_sec": 16.0,
                    "training_status": "running",
                    "training_progress": max(progress_base, 0.88),
                    "training_audio_seconds": 16.0,
                    "training_source_duration_seconds": 16.0,
                    "certification_status": "certified",
                    "certification_error": None,
                    "certification_report": {
                        "quality": {"duration_sec": 16.0, "speech_ratio": 1.0},
                        "fixture_seed": self.settings.enable_fixture_mode,
                    },
                    "render_profile": {
                        "profile_version": persona.certified_profile_version + 1,
                        "conditioning_seconds": 16.0,
                        "preview_model": self.settings.chatterbox_preview_model,
                        "final_model": self.settings.chatterbox_final_model,
                        "style_defaults": {
                            "podcast_dramatic": {
                                "style_strength": self.settings.podcast_dramatic_style_strength
                            }
                        },
                    },
                    "anchor_candidates": [
                        {"path": str(anchor_path), "duration_sec": 10.0, "score": 1.0}
                    ],
                    "certified_profile_version": max(1, persona.certified_profile_version + 1),
                }
            )
        )

    def _live_ingest(
        self,
        persona: VoicePersona,
        *,
        source_type: str,
        source_ref: str,
        upload_path: str | None,
    ) -> VoicePersona:
        tmp_path: Path | None = None
        try:
            self._save_persona_state(persona.persona_id, training_progress=0.18)
            if source_type == "youtube":
                tmp_path = download_youtube_audio(self.settings, source_ref)
            elif source_type == "upload":
                if not upload_path:
                    raise PersonaError("Missing upload file path.")
                tmp_path = Path(upload_path)
            else:
                raise PersonaError(f"Unsupported source_type: {source_type}")

            source_duration = probe_duration(tmp_path)
            consumed_duration = min(source_duration, float(self.settings.persona_max_train_seconds))
            persona_dir = self.settings.persona_dir / persona.persona_id
            persona_dir.mkdir(parents=True, exist_ok=True)
            full_path = persona_dir / "reference_full.wav"
            self._save_persona_state(persona.persona_id, training_progress=0.42)
            duration = normalize_and_trim(self.settings, tmp_path, full_path)

            updated = self.repository.save_persona(
                self.get_persona(persona.persona_id).model_copy(
                    update={
                        "source_type": source_type,
                        "source_ref": source_ref,
                        "ref_audio_path": str(full_path),
                        "duration_sec": duration,
                        "training_audio_seconds": consumed_duration,
                        "training_source_duration_seconds": source_duration,
                    }
                )
            )
            certified = self._certify_persona(updated, full_path)
            return self.repository.save_persona(
                certified.model_copy(
                    update={
                        "duration_sec": duration,
                        "training_audio_seconds": consumed_duration,
                        "training_source_duration_seconds": source_duration,
                    }
                )
            )
        finally:
            if source_type == "youtube":
                cleanup_tmp(tmp_path)
            elif source_type == "upload" and tmp_path is not None and tmp_path.exists():
                cleanup_tmp(tmp_path)

    def _certify_persona(self, persona: VoicePersona, full_audio_path: Path) -> VoicePersona:
        if not full_audio_path.exists():
            raise PersonaError("Reference audio missing; cannot certify persona.")
        persona_dir = self.settings.persona_dir / persona.persona_id
        persona_dir.mkdir(parents=True, exist_ok=True)
        conditioning_path = persona_dir / "conditioning_long.wav"

        self._save_persona_state(persona.persona_id, training_progress=0.58)
        quality = _analyze_audio_quality(full_audio_path)
        conditioning_seconds = _build_conditioning_clip(
            self.settings, full_audio_path, conditioning_path
        )
        anchors = _extract_anchor_candidates(self.settings, full_audio_path, persona_dir)
        if not anchors:
            raise PersonaError("Could not extract a stable speech anchor from the training audio.")

        self._save_persona_state(persona.persona_id, training_progress=0.72)
        selected_anchor = anchors[0]
        selected_anchor_path = Path(str(selected_anchor["path"]))
        reference_embedding = identity_scorer.embedding_from_audio_path(selected_anchor_path)
        embedding_path = persona_dir / "speaker_embedding.npy"
        identity_scorer.save_embedding(reference_embedding, embedding_path)

        self._save_persona_state(persona.persona_id, training_progress=0.86)
        certification = _run_certification_suite(
            self.settings,
            conditioning_path=conditioning_path,
            reference_embedding=reference_embedding,
        )

        certification_error = None
        certification_status = "certified"
        if (
            certification["avg_similarity"]
            < self.settings.persona_certification_required_similarity
        ):
            certification_status = "rejected"
            certification_error = (
                f"Certification similarity {certification['avg_similarity']:.3f} below required "
                f"{self.settings.persona_certification_required_similarity:.2f}. "
                "Retrain with cleaner single-speaker audio."
            )
        elif (
            certification["operational_ratio"]
            < self.settings.persona_certification_min_operational_ratio
        ):
            certification_status = "rejected"
            certification_error = (
                "Certification render success ratio "
                f"{certification['operational_ratio']:.2f} below required "
                f"{self.settings.persona_certification_min_operational_ratio:.2f}. "
                "Retrain with cleaner reference audio."
            )

        quality.update({"conditioning_seconds": round(conditioning_seconds, 3)})
        next_profile_version = (
            max(1, persona.certified_profile_version + 1)
            if certification_status == "certified"
            else max(1, persona.certified_profile_version)
        )
        updated = self.repository.save_persona(
            self.get_persona(persona.persona_id).model_copy(
                update={
                    "anchor_audio_path": str(selected_anchor_path),
                    "conditioning_long_path": str(conditioning_path),
                    "speaker_embedding_path": str(embedding_path),
                    "certification_status": certification_status,
                    "certification_error": certification_error,
                    "certification_report": {
                        "quality": quality,
                        "conditioning_seconds": round(conditioning_seconds, 3),
                        "anchors_considered": anchors,
                        "selected_anchor": str(selected_anchor_path),
                        "certification": certification,
                    },
                    "render_profile": {
                        "profile_version": next_profile_version,
                        "conditioning_seconds": round(conditioning_seconds, 3),
                        "preview_model": self.settings.chatterbox_preview_model,
                        "final_model": self.settings.chatterbox_final_model,
                        "preferred_anchor": str(selected_anchor_path),
                        "style_defaults": {
                            "podcast_dramatic": {
                                "style_strength": self.settings.podcast_dramatic_style_strength
                            }
                        },
                    },
                    "anchor_candidates": anchors,
                    "certified_profile_version": next_profile_version,
                }
            )
        )
        if certification_status != "certified":
            raise PersonaError(certification_error or "Persona certification failed.")
        return updated

    def _generate_persona_id(self, display_name: str) -> str:
        base = slugify_topic(display_name).replace("-", "_") or "persona"
        return f"{base}__{uuid4().hex[:8]}"

    def _resolve_unique_name(
        self, requested_name: str, *, exclude_persona_id: str | None = None
    ) -> str:
        base = requested_name.strip()
        if not base:
            raise PersonaError("Persona name is required.")
        existing = self.repository.get_persona_by_name(base)
        if existing is None or existing.persona_id == exclude_persona_id:
            return base
        version = 2
        while True:
            candidate = f"{base} v{version}"
            existing = self.repository.get_persona_by_name(candidate)
            if existing is None or existing.persona_id == exclude_persona_id:
                return candidate
            version += 1


def _run_certification_suite(
    settings: Settings,
    *,
    conditioning_path: Path,
    reference_embedding: np.ndarray,
) -> dict[str, object]:
    results: list[dict[str, object]] = []
    similarities: list[float] = []
    operational_successes = 0
    total = 0
    preview_engine = ChatterboxMLEngine("cert_preview")
    final_engine = ChatterboxMLEngine("cert_final")
    try:
        preview_engine.initialize_or_raise(settings.chatterbox_preview_model)
        final_engine.initialize_or_raise(settings.chatterbox_final_model)
        with tempfile.TemporaryDirectory(prefix="autocast_cert_") as temp_dir:
            temp_root = Path(temp_dir)
            engine_specs = [
                (preview_engine, settings.chatterbox_preview_model, "preview"),
                (final_engine, settings.chatterbox_final_model, "quality"),
            ]
            for engine, model_id, render_mode in engine_specs:
                prompts = (
                    CERTIFICATION_PROMPTS if render_mode == "preview" else CERTIFICATION_PROMPTS[:2]
                )
                for style, prompt in prompts:
                    total += 1
                    out_path = temp_root / f"{Path(model_id).name}_{style}_{total}.wav"
                    try:
                        wav, sample_rate = engine.synthesize_raw(
                            text=prompt,
                            ref_audio_path=str(conditioning_path),
                            requested_model_id=model_id,
                            generation_options=_certification_generation_options(
                                style, render_mode
                            ),
                        )
                        save_audio_array(wav, out_path, sample_rate=sample_rate)
                        score = identity_scorer.similarity(reference_embedding, out_path).score
                        audio_quality = identity_scorer.speech_quality(out_path)
                        operational_successes += 1
                        similarities.append(score)
                        results.append(
                            {
                                "model_id": model_id,
                                "engine": engine.name,
                                "style": style,
                                "duration_sec": round(float(len(wav) / max(sample_rate, 1)), 3),
                                "similarity": round(score, 4),
                                "speech_ratio": audio_quality["speech_ratio"],
                                "clipping_ratio": audio_quality["clipping_ratio"],
                                "status": "ok",
                            }
                        )
                    except Exception as exc:  # noqa: BLE001
                        results.append(
                            {
                                "model_id": model_id,
                                "engine": engine.name,
                                "style": style,
                                "status": "error",
                                "error": str(exc),
                            }
                        )
    finally:
        preview_engine.release()
        final_engine.release()

    operational_ratio = operational_successes / max(total, 1)
    return {
        "results": results,
        "avg_similarity": round(mean(similarities), 4) if similarities else 0.0,
        "max_similarity": round(max(similarities), 4) if similarities else 0.0,
        "operational_ratio": round(operational_ratio, 4),
    }


def _certification_generation_options(style: str, render_mode: str) -> dict[str, float]:
    style_strength = {
        "natural": 0.82,
        "news": 0.88,
        "drama_movie": 1.02,
    }.get(style, 0.9)
    if render_mode == "preview":
        style_strength = min(style_strength, 0.92)
    return {
        "temperature": 0.52 if render_mode == "quality" else 0.48,
        "exaggeration": round(style_strength, 3),
        "cfg_weight": 0.5 if render_mode == "quality" else 0.35,
    }


def _build_conditioning_clip(settings: Settings, full_path: Path, out_path: Path) -> float:
    wav, sample_rate = sf.read(str(full_path), always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    wav = wav.astype(np.float32)
    if wav.size == 0:
        raise PersonaError("Training source audio is empty after normalization.")

    segments = _speech_segments(settings, wav, sample_rate, min_sec=2.5)
    if not segments:
        clip = _crop_center(wav, sample_rate, settings.persona_condition_target_seconds)
        sf.write(str(out_path), clip, sample_rate)
        return float(clip.shape[0] / sample_rate)

    target_samples = int(
        sample_rate
        * max(
            settings.persona_condition_min_seconds,
            min(
                settings.persona_condition_target_seconds,
                settings.persona_condition_max_seconds,
            ),
        )
    )
    chunks: list[np.ndarray] = []
    collected = 0
    for start_s, end_s, _score in segments:
        part = wav[int(start_s * sample_rate) : int(end_s * sample_rate)]
        remaining = target_samples - collected
        if remaining <= 0:
            break
        piece = part[:remaining]
        chunks.append(piece)
        collected += piece.shape[0]
    clip = (
        _crop_center(wav, sample_rate, settings.persona_condition_target_seconds)
        if not chunks
        else np.concatenate(chunks)
    )
    sf.write(str(out_path), clip.astype(np.float32), sample_rate)
    return float(clip.shape[0] / sample_rate)


def _extract_anchor_candidates(
    settings: Settings,
    full_path: Path,
    persona_dir: Path,
) -> list[dict[str, object]]:
    wav, sample_rate = sf.read(str(full_path), always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    wav = wav.astype(np.float32)
    segments = _speech_segments(
        settings, wav, sample_rate, min_sec=settings.persona_anchor_min_seconds
    )
    candidates: list[dict[str, object]] = []
    for index, (start_s, end_s, score) in enumerate(
        segments[: settings.persona_certification_max_anchors * 2]
    ):
        start = int(start_s * sample_rate)
        end = int(end_s * sample_rate)
        clip = wav[start:end]
        max_samples = int(sample_rate * settings.persona_anchor_max_seconds)
        if clip.shape[0] > max_samples:
            clip = clip[:max_samples]
        if clip.shape[0] < int(sample_rate * settings.persona_anchor_min_seconds):
            continue
        path = persona_dir / f"anchor_short_{index + 1}.wav"
        sf.write(str(path), clip.astype(np.float32), sample_rate)
        candidates.append(
            {
                "path": str(path),
                "duration_sec": round(float(clip.shape[0] / sample_rate), 3),
                "score": round(float(score), 4),
            }
        )
    candidates.sort(key=lambda item: float(item["score"]), reverse=True)
    trimmed = candidates[: settings.persona_certification_max_anchors]
    if trimmed:
        return trimmed

    fallback_duration = min(
        max(settings.persona_anchor_min_seconds, 10.0), settings.persona_anchor_max_seconds
    )
    fallback_clip = _crop_center(wav, sample_rate, fallback_duration)
    fallback_path = persona_dir / "anchor_short_fallback.wav"
    sf.write(str(fallback_path), fallback_clip.astype(np.float32), sample_rate)
    return [
        {
            "path": str(fallback_path),
            "duration_sec": round(float(fallback_clip.shape[0] / sample_rate), 3),
            "score": 0.0,
            "fallback": True,
        }
    ]


def _speech_segments(
    settings: Settings,
    wav: np.ndarray,
    sample_rate: int,
    *,
    min_sec: float,
) -> list[tuple[float, float, float]]:
    frame_len = int(sample_rate * 0.032)
    hop_len = int(sample_rate * 0.016)
    rms = librosa.feature.rms(y=wav, frame_length=frame_len, hop_length=hop_len)[0]
    max_rms = float(np.max(rms) + 1e-9)
    speech_mask = rms > (max_rms * 0.12)
    ranges: list[tuple[float, float, float]] = []
    start = None
    for index, flag in enumerate(speech_mask.tolist()):
        if flag and start is None:
            start = index
        if not flag and start is not None:
            ranges.extend(
                _segment_range(
                    settings,
                    wav,
                    sample_rate,
                    start,
                    index,
                    hop_len,
                    min_sec,
                )
            )
            start = None
    if start is not None:
        ranges.extend(
            _segment_range(
                settings,
                wav,
                sample_rate,
                start,
                len(speech_mask),
                hop_len,
                min_sec,
            )
        )
    ranges.sort(key=lambda item: item[2], reverse=True)
    return ranges


def _segment_range(
    settings: Settings,
    wav: np.ndarray,
    sample_rate: int,
    start_frame: int,
    end_frame: int,
    hop_len: int,
    min_sec: float,
) -> list[tuple[float, float, float]]:
    start_s = (start_frame * hop_len) / sample_rate
    end_s = (end_frame * hop_len) / sample_rate
    duration = end_s - start_s
    if duration < min_sec:
        return []
    clip = wav[int(start_s * sample_rate) : int(end_s * sample_rate)]
    clip_db = float(20 * np.log10(np.sqrt(np.mean(np.square(clip)) + 1e-9) + 1e-9))
    clipping_ratio = float(np.mean(np.abs(clip) > 0.98))
    score = (
        (clip_db + 35.0)
        - (clipping_ratio * 8.0)
        - (abs(duration - settings.persona_condition_target_seconds) * 0.05)
    )
    return [(start_s, end_s, score)]


def _crop_center(wav: np.ndarray, sample_rate: int, seconds: float) -> np.ndarray:
    length = int(sample_rate * seconds)
    if wav.shape[0] <= length:
        return wav
    start = max(0, (wav.shape[0] - length) // 2)
    return wav[start : start + length]


def _analyze_audio_quality(path: Path) -> dict[str, float | int]:
    wav, sample_rate = sf.read(str(path), always_2d=False)
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    wav = wav.astype(np.float32)
    duration = float(wav.shape[0] / max(sample_rate, 1))
    if wav.size == 0:
        return {
            "duration_sec": duration,
            "speech_ratio": 0.0,
            "clipping_ratio": 1.0,
            "rms_db": -120.0,
        }
    quality = identity_scorer.speech_quality(path)
    quality.update({"duration_sec": round(duration, 3), "sample_rate": int(sample_rate)})
    return quality


def stable_hash_float(value: str) -> float:
    total = sum(ord(char) for char in value)
    return (total % 1000) / 1000.0
