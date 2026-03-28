from __future__ import annotations

import pytest

from app.core.settings import Settings


def test_settings_defaults(tmp_path):
    settings = Settings(
        app_env="test",
        output_dir=tmp_path / "outputs",
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "autocast.db",
        preview_dir=tmp_path / "data" / "previews",
        enable_fixture_mode=True,
    )
    assert settings.text_model_quality == "mlx-community/Qwen3.5-27B-4bit"
    assert settings.text_model_fast == "mlx-community/Qwen3.5-9B-4bit"
    assert settings.tts_provider == "chatterbox_mlx"
    assert settings.chatterbox_final_model == "mlx-community/chatterbox-fp16"
    assert settings.chatterbox_preview_model == "mlx-community/chatterbox-turbo-fp16"
    assert settings.persona_min_ready_count == 2
    assert settings.qwen_tts_model == "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit"
    assert settings.qwen_host_a_speaker == "vivian"
    assert settings.qwen_host_b_speaker == "ryan"
    assert settings.kokoro_model == "prince-canuma/Kokoro-82M"
    assert settings.default_target_length_min == 8
    assert settings.ytdlp_js_runtime == "node"
    assert settings.ytdlp_remote_components_list == ["ejs:github"]


def test_invalid_default_target_raises(tmp_path):
    with pytest.raises(ValueError):
        Settings(
            app_env="test",
            output_dir=tmp_path / "outputs",
            data_dir=tmp_path / "data",
            database_path=tmp_path / "data" / "autocast.db",
            preview_dir=tmp_path / "data" / "previews",
            default_target_length_min=12,
        )
