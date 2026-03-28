from __future__ import annotations

import gc
import json
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from huggingface_hub import snapshot_download

from app.core.settings import Settings

_MLX_OPERATION_LOCK = RLock()


@contextmanager
def mlx_operation_lock():
    with _MLX_OPERATION_LOCK:
        yield


def release_mlx_resources() -> None:
    gc.collect()
    try:
        import mlx.core as mx
    except ImportError:
        return
    mx.clear_cache()


def resolve_model_backend(model_name: str) -> str:
    model_dir = _download_config(model_name)
    config_path = model_dir / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    model_type = str(config.get("model_type", ""))
    processor_config_path = model_dir / "processor_config.json"
    processor_class = (
        str(
            json.loads(processor_config_path.read_text(encoding="utf-8")).get(
                "processor_class",
                "",
            )
        )
        if processor_config_path.exists()
        else ""
    )
    if model_type.startswith("qwen3_5") or processor_class.startswith("Qwen3VL"):
        return "mlx_vlm"
    return "mlx_lm"


def _download_config(model_name: str) -> Path:
    return Path(
        snapshot_download(
            model_name,
            allow_patterns=["config.json", "processor_config.json"],
        )
    )


def probe_text_model_load(model_name: str) -> str:
    with mlx_operation_lock():
        backend = resolve_model_backend(model_name)
        if backend == "mlx_vlm":
            try:
                from mlx_vlm.tokenizer_utils import load_tokenizer
                from mlx_vlm.utils import get_model_path, load_model
            except ImportError as exc:
                raise RuntimeError("mlx-vlm is not installed.") from exc
            model = tokenizer = None
            try:
                model_path = get_model_path(model_name)
                model = load_model(model_path, lazy=True)
                tokenizer = load_tokenizer(model_path)
            finally:
                del model, tokenizer
                release_mlx_resources()
            return f"Loaded {model_name} with mlx_vlm"

        try:
            from mlx_lm import load
        except ImportError as exc:
            raise RuntimeError("mlx-lm is not installed.") from exc
        model = tokenizer = None
        try:
            model, tokenizer = load(model_name, lazy=True)
        finally:
            del model, tokenizer
            release_mlx_resources()
        return f"Loaded {model_name} with mlx_lm"


def probe_tts_model_load(model_name: str, *, voice: str | None = None) -> str:
    del voice
    from app.services.tts.chatterbox_engine import ChatterboxMLEngine

    with mlx_operation_lock():
        engine = ChatterboxMLEngine("preload_probe")
        try:
            engine.initialize_or_raise(model_name)
        finally:
            engine.release()
        return f"Loaded {model_name} for Chatterbox rendering"


def preload_live_models(settings: Settings) -> list[str]:
    loaded_models = [
        probe_text_model_load(settings.text_model_quality),
        probe_text_model_load(settings.text_model_fast),
        probe_tts_model_load(settings.chatterbox_final_model),
        probe_tts_model_load(settings.chatterbox_preview_model),
    ]
    return loaded_models
