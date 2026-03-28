from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from shutil import which
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Mode = Literal["quality", "fast"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_port: int = Field(default=47173, alias="APP_PORT")

    text_runtime: str = Field(default="mlx", alias="TEXT_RUNTIME")
    text_model_quality: str = Field(
        default="mlx-community/Qwen3.5-27B-4bit", alias="TEXT_MODEL_QUALITY"
    )
    text_model_fast: str = Field(default="mlx-community/Qwen3.5-9B-4bit", alias="TEXT_MODEL_FAST")
    enable_model_planner: bool = Field(default=False, alias="ENABLE_MODEL_PLANNER")
    enable_model_verifier: bool = Field(default=False, alias="ENABLE_MODEL_VERIFIER")
    enable_model_framer: bool = Field(default=False, alias="ENABLE_MODEL_FRAMER")
    default_mode: Mode = Field(default="quality", alias="DEFAULT_MODE")

    default_target_length_min: int = Field(default=8, alias="DEFAULT_TARGET_LENGTH_MIN")
    min_target_length_min: int = Field(default=5, alias="MIN_TARGET_LENGTH_MIN")
    max_target_length_min: int = Field(default=10, alias="MAX_TARGET_LENGTH_MIN")

    wikipedia_action_api: str = Field(
        default="https://en.wikipedia.org/w/api.php", alias="WIKIPEDIA_ACTION_API"
    )
    wikipedia_rest_api: str = Field(
        default="https://en.wikipedia.org/w/rest.php/v1", alias="WIKIPEDIA_REST_API"
    )
    searxng_base_url: str | None = Field(default=None, alias="SEARXNG_BASE_URL")
    gdelt_doc_api: str = Field(
        default="https://api.gdeltproject.org/api/v2/doc/doc", alias="GDELT_DOC_API"
    )
    reddit_base_url: str = Field(default="https://www.reddit.com", alias="REDDIT_BASE_URL")
    bluesky_public_api: str = Field(
        default="https://public.api.bsky.app", alias="BLUESKY_PUBLIC_API"
    )
    mastodon_base_url: str = Field(default="https://mastodon.social", alias="MASTODON_BASE_URL")
    web_user_agent: str = Field(
        default="AutoCastPodcastStudio/0.2 (local-first research stack)",
        alias="WEB_USER_AGENT",
    )

    youtube_max_results_per_query: int = Field(default=12, alias="YOUTUBE_MAX_RESULTS_PER_QUERY")
    research_web_max_results_per_query: int = Field(
        default=8, alias="RESEARCH_WEB_MAX_RESULTS_PER_QUERY"
    )
    research_social_max_results_per_query: int = Field(
        default=6, alias="RESEARCH_SOCIAL_MAX_RESULTS_PER_QUERY"
    )
    research_max_loops: int = Field(default=2, alias="RESEARCH_MAX_LOOPS")
    research_youtube_transcripts_enabled: bool = Field(
        default=True,
        alias="RESEARCH_YOUTUBE_TRANSCRIPTS_ENABLED",
    )
    research_recent_window_days: int = Field(default=7, alias="RESEARCH_RECENT_WINDOW_DAYS")
    research_target_accepted_sources: int = Field(
        default=14, alias="RESEARCH_TARGET_ACCEPTED_SOURCES"
    )
    research_target_source_families: int = Field(default=4, alias="RESEARCH_TARGET_SOURCE_FAMILIES")
    research_target_recent_sources: int = Field(default=4, alias="RESEARCH_TARGET_RECENT_SOURCES")
    research_target_tier_ab_sources: int = Field(default=4, alias="RESEARCH_TARGET_TIER_AB_SOURCES")
    research_target_claim_cards: int = Field(default=10, alias="RESEARCH_TARGET_CLAIM_CARDS")
    research_target_contradictions: int = Field(default=2, alias="RESEARCH_TARGET_CONTRADICTIONS")
    research_target_domains: int = Field(default=6, alias="RESEARCH_TARGET_DOMAINS")
    ytdlp_js_runtime: str = Field(default="node", alias="YTDLP_JS_RUNTIME")
    ytdlp_js_runtime_path: str | None = Field(default=None, alias="YTDLP_JS_RUNTIME_PATH")
    ytdlp_remote_components: str = Field(default="ejs:github", alias="YTDLP_REMOTE_COMPONENTS")

    tts_provider: str = Field(default="chatterbox_mlx", alias="TTS_PROVIDER")
    chatterbox_preview_model: str = Field(
        default="mlx-community/chatterbox-turbo-fp16",
        alias="CHATTERBOX_PREVIEW_MODEL",
    )
    chatterbox_final_model: str = Field(
        default="mlx-community/chatterbox-fp16",
        alias="CHATTERBOX_FINAL_MODEL",
    )
    persona_min_train_seconds: int = Field(default=10, alias="PERSONA_MIN_TRAIN_SECONDS")
    persona_max_train_seconds: int = Field(default=300, alias="PERSONA_MAX_TRAIN_SECONDS")
    persona_audio_sample_rate: int = Field(default=24_000, alias="PERSONA_AUDIO_SAMPLE_RATE")
    persona_condition_target_seconds: float = Field(
        default=45.0,
        alias="PERSONA_CONDITION_TARGET_SECONDS",
    )
    persona_condition_min_seconds: float = Field(
        default=20.0,
        alias="PERSONA_CONDITION_MIN_SECONDS",
    )
    persona_condition_max_seconds: float = Field(
        default=60.0,
        alias="PERSONA_CONDITION_MAX_SECONDS",
    )
    persona_anchor_min_seconds: float = Field(default=8.0, alias="PERSONA_ANCHOR_MIN_SECONDS")
    persona_anchor_max_seconds: float = Field(default=15.0, alias="PERSONA_ANCHOR_MAX_SECONDS")
    persona_certification_max_anchors: int = Field(
        default=4,
        alias="PERSONA_CERTIFICATION_MAX_ANCHORS",
    )
    persona_certification_required_similarity: float = Field(
        default=0.58,
        alias="PERSONA_CERTIFICATION_REQUIRED_SIMILARITY",
    )
    persona_certification_min_operational_ratio: float = Field(
        default=0.75,
        alias="PERSONA_CERTIFICATION_MIN_OPERATIONAL_RATIO",
    )
    persona_synth_timeout_seconds: float = Field(
        default=90.0,
        alias="PERSONA_SYNTH_TIMEOUT_SECONDS",
    )
    persona_certification_synth_timeout_seconds: float = Field(
        default=45.0,
        alias="PERSONA_CERTIFICATION_SYNTH_TIMEOUT_SECONDS",
    )
    persona_segment_target_chars: int = Field(default=170, alias="PERSONA_SEGMENT_TARGET_CHARS")
    persona_segment_max_chars: int = Field(default=260, alias="PERSONA_SEGMENT_MAX_CHARS")
    persona_segment_crossfade_ms: int = Field(default=26, alias="PERSONA_SEGMENT_CROSSFADE_MS")
    persona_min_ready_count: int = Field(default=2, alias="PERSONA_MIN_READY_COUNT")
    podcast_dramatic_style_strength: float = Field(
        default=0.9,
        alias="PODCAST_DRAMATIC_STYLE_STRENGTH",
    )

    # Legacy fields retained so older configs or helper modules do not crash during migration.
    qwen_tts_model: str = Field(
        default="mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit",
        alias="QWEN_TTS_MODEL",
    )
    qwen_host_a_speaker: str = Field(default="vivian", alias="QWEN_HOST_A_SPEAKER")
    qwen_host_b_speaker: str = Field(default="ryan", alias="QWEN_HOST_B_SPEAKER")
    kokoro_model: str = Field(default="prince-canuma/Kokoro-82M", alias="KOKORO_MODEL")
    enable_kokoro_fallback: bool = Field(default=True, alias="ENABLE_KOKORO_FALLBACK")

    output_dir: Path = Field(default=Path("outputs"), alias="OUTPUT_DIR")
    data_dir: Path = Field(default=Path("data"), alias="DATA_DIR")
    database_path: Path = Field(default=Path("data/autocast.db"), alias="DATABASE_PATH")
    preview_dir: Path = Field(default=Path("data/previews"), alias="PREVIEW_DIR")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    readiness_cache_ttl_seconds: int = Field(default=60, alias="READINESS_CACHE_TTL_SECONDS")
    planner_stage_budget_seconds: int = Field(default=90, alias="PLANNER_STAGE_BUDGET_SECONDS")
    verifier_stage_budget_seconds: int = Field(default=150, alias="VERIFIER_STAGE_BUDGET_SECONDS")
    script_stage_budget_seconds: int = Field(default=240, alias="SCRIPT_STAGE_BUDGET_SECONDS")
    dialogue_stage_budget_seconds: int = Field(default=240, alias="DIALOGUE_STAGE_BUDGET_SECONDS")
    live_run_timeout_seconds: int = Field(default=1800, alias="LIVE_RUN_TIMEOUT_SECONDS")
    verification_retry_count: int = Field(default=1, alias="VERIFICATION_RETRY_COUNT")
    live_ui_port: int = Field(default=8124, alias="LIVE_UI_PORT")

    enable_fixture_mode: bool = Field(default=False, alias="ENABLE_FIXTURE_MODE")
    fixture_profile: str = Field(default="container_shipping", alias="FIXTURE_PROFILE")
    enable_audio_qa: bool = Field(default=False, alias="ENABLE_AUDIO_QA")
    model_preload: str = Field(default="none", alias="MODEL_PRELOAD")

    host_a_voice_desc: str = Field(
        default=(
            "High-intensity English female podcast host with incisive diction, prosecutorial "
            "energy, urgent curiosity, and controlled verbal pressure."
        ),
        alias="HOST_A_VOICE_DESC",
    )
    host_b_voice_desc: str = Field(
        default=(
            "Deep-voiced English male podcast co-host with calm authority, precise reasoning, "
            "surgical clarity, and a weighty explanatory cadence."
        ),
        alias="HOST_B_VOICE_DESC",
    )

    @field_validator("default_target_length_min")
    @classmethod
    def validate_default_target(cls, value: int) -> int:
        if not 6 <= value <= 10:
            raise ValueError("DEFAULT_TARGET_LENGTH_MIN must be between 6 and 10 minutes.")
        return value

    @field_validator("output_dir", "data_dir", "database_path", "preview_dir", mode="before")
    @classmethod
    def coerce_path(cls, value: str | Path) -> Path:
        return Path(value)

    @field_validator("persona_certification_required_similarity")
    @classmethod
    def validate_similarity_threshold(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("PERSONA_CERTIFICATION_REQUIRED_SIMILARITY must be between 0 and 1.")
        return value

    @field_validator("persona_certification_min_operational_ratio")
    @classmethod
    def validate_operational_ratio(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("PERSONA_CERTIFICATION_MIN_OPERATIONAL_RATIO must be between 0 and 1.")
        return value

    @property
    def default_text_model(self) -> str:
        return self.text_model_quality if self.default_mode == "quality" else self.text_model_fast

    @property
    def ytdlp_remote_components_list(self) -> list[str]:
        return [item.strip() for item in self.ytdlp_remote_components.split(",") if item.strip()]

    @property
    def resolved_ytdlp_js_runtime_path(self) -> str:
        configured = (self.ytdlp_js_runtime_path or "").strip()
        if configured:
            return configured
        return which(self.ytdlp_js_runtime) or self.ytdlp_js_runtime

    @property
    def ytdlp_js_runtimes(self) -> dict[str, dict[str, str]]:
        runtime_name = self.ytdlp_js_runtime.lower()
        runtime_config: dict[str, str] = {}
        runtime_path = self.resolved_ytdlp_js_runtime_path
        if runtime_path:
            runtime_config["path"] = runtime_path
        return {runtime_name: runtime_config}

    @property
    def persona_dir(self) -> Path:
        return self.data_dir / "personas"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
