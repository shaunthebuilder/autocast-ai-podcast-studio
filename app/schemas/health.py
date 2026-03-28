from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ReadinessCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    ready: bool
    detail: str


class ReadinessReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    fixture_mode: bool
    live_ready: bool
    quality_generation_ready: bool
    fast_generation_ready: bool
    database_ready: bool
    ffmpeg_ready: bool
    node_ready: bool
    ytdlp_ready: bool
    ytdlp_ejs_ready: bool
    wikipedia_ready: bool
    youtube_ready: bool
    quality_text_ready: bool
    fast_text_ready: bool
    quality_tts_ready: bool
    fallback_tts_ready: bool
    voice_library_ready: bool
    persona_library_ready: bool
    certified_persona_count: int
    quality_preview_ready: bool
    fallback_preview_ready: bool
    text_runtime: str
    tts_provider: str
    job_count: int
    checks: list[ReadinessCheck]
    errors: list[str]
    quality_failure_detail: str
    fast_failure_detail: str
    live_failure_detail: str
