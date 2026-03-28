from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.runtime import Runtime

router = APIRouter()


@router.get("/health")
def health(request: Request, refresh: bool = False) -> dict[str, object]:
    runtime: Runtime = request.app.state.runtime
    return runtime.readiness_report(force=refresh).model_dump(mode="json")
