from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app.core.runtime import Runtime
from app.schemas.voice import PersonaRenameRequest, VoicePreviewRequest, VoicePreviewResponse

router = APIRouter()
OPTIONAL_UPLOAD_FILE = File(default=None)


@router.get("/api/personas")
def list_personas(request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    return runtime.voice_catalog().model_dump(mode="json")


@router.post("/api/personas")
async def create_persona(
    request: Request,
    display_name: str = Form(...),
    source_type: str = Form(...),
    youtube_url: str | None = Form(default=None),
    file: UploadFile | None = OPTIONAL_UPLOAD_FILE,
) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        if source_type == "youtube":
            if not youtube_url or not youtube_url.strip():
                raise ValueError("youtube_url is required for source_type=youtube.")
            response = runtime.create_persona_from_youtube(
                display_name=display_name,
                youtube_url=youtube_url.strip(),
            )
        elif source_type == "upload":
            if file is None:
                raise ValueError("file is required for source_type=upload.")
            response = runtime.create_persona_from_upload(
                display_name=display_name,
                file_bytes=await file.read(),
                filename=file.filename or "upload.wav",
            )
        else:
            raise ValueError("source_type must be upload or youtube.")
        return response.model_dump(mode="json")
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/api/personas/{persona_id}")
def rename_persona(
    persona_id: str,
    payload: PersonaRenameRequest,
    request: Request,
) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        persona = runtime.rename_persona(persona_id, payload.display_name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return persona.model_dump(mode="json")


@router.post("/api/personas/{persona_id}/retrain")
async def retrain_persona(
    persona_id: str,
    request: Request,
    source_type: str = Form(...),
    youtube_url: str | None = Form(default=None),
    file: UploadFile | None = OPTIONAL_UPLOAD_FILE,
) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        if source_type == "youtube":
            if not youtube_url or not youtube_url.strip():
                raise ValueError("youtube_url is required for source_type=youtube.")
            response = runtime.retrain_persona_from_youtube(
                persona_id,
                youtube_url=youtube_url.strip(),
            )
        elif source_type == "upload":
            if file is None:
                raise ValueError("file is required for source_type=upload.")
            response = runtime.retrain_persona_from_upload(
                persona_id,
                file_bytes=await file.read(),
                filename=file.filename or "upload.wav",
            )
        else:
            raise ValueError("source_type must be upload or youtube.")
        return response.model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/api/personas/{persona_id}/recertify")
def recertify_persona(persona_id: str, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        response = runtime.recertify_persona(persona_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return response.model_dump(mode="json")


@router.delete("/api/personas/{persona_id}")
def delete_persona(persona_id: str, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        return runtime.delete_persona(persona_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/persona-jobs/{job_id}")
def get_persona_job(job_id: int, request: Request) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    try:
        return runtime.persona_job(job_id).model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/personas/{persona_id}/preview")
def preview_persona(
    persona_id: str,
    payload: VoicePreviewRequest,
    request: Request,
) -> VoicePreviewResponse:
    runtime: Runtime = request.app.state.runtime
    try:
        return runtime.preview_voice(persona_id, payload.mode)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
