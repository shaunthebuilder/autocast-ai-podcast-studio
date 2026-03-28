from __future__ import annotations

import json
from dataclasses import dataclass
from threading import RLock
from typing import Any

from pydantic import ValidationError

from app.core.json_utils import extract_json_value
from app.core.settings import Settings
from app.schemas.audio import ProviderHealth
from app.services.llm.base import SchemaT
from app.services.model_preload import (
    mlx_operation_lock,
    release_mlx_resources,
    resolve_model_backend,
)


@dataclass
class _LoadedModel:
    model_name: str
    backend: str
    model: Any
    processor: Any


@dataclass
class _TokenizerProcessor:
    tokenizer: Any
    detokenizer: Any

    @property
    def chat_template(self) -> Any:
        return getattr(self.tokenizer, "chat_template", None)


class MLXTextProvider:
    provider_name = "mlx_text"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._loaded: _LoadedModel | None = None
        self._lock = RLock()

    def _resolve_model_name(self, mode: str) -> str:
        return (
            self.settings.text_model_quality if mode == "quality" else self.settings.text_model_fast
        )

    def _load(self, mode: str) -> _LoadedModel:
        with self._lock, mlx_operation_lock():
            model_name = self._resolve_model_name(mode)
            if self._loaded is not None and self._loaded.model_name == model_name:
                return self._loaded
            backend = resolve_model_backend(model_name)
            if backend == "mlx_vlm":
                try:
                    from mlx_vlm.tokenizer_utils import load_tokenizer
                    from mlx_vlm.utils import StoppingCriteria, get_model_path, load_model
                except ImportError as exc:
                    raise RuntimeError(
                        "mlx-vlm is not installed. Install it to use Qwen3.5 MLX text models."
                    ) from exc
                model_path = get_model_path(model_name)
                model = load_model(model_path)
                tokenizer_wrapper = load_tokenizer(model_path)
                tokenizer = tokenizer_wrapper._tokenizer
                tokenizer.stopping_criteria = StoppingCriteria(
                    tokenizer.eos_token_ids,
                    tokenizer,
                )
                processor = _TokenizerProcessor(
                    tokenizer=tokenizer,
                    detokenizer=tokenizer_wrapper.detokenizer,
                )
                self._loaded = _LoadedModel(
                    model_name=model_name,
                    backend=backend,
                    model=model,
                    processor=processor,
                )
                return self._loaded

            try:
                from mlx_lm import load
            except ImportError as exc:
                raise RuntimeError(
                    "mlx-lm is not installed. Install it to use the live MLX text provider."
                ) from exc
            model, tokenizer = load(model_name)
            self._loaded = _LoadedModel(
                model_name=model_name,
                backend=backend,
                model=model,
                processor=tokenizer,
            )
            return self._loaded

    def generate_text(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        max_tokens: int = 1200,
    ) -> str:
        with self._lock, mlx_operation_lock():
            loaded = self._load(mode)
            rendered_prompt = self._render_prompt(loaded, prompt)
            if loaded.backend == "mlx_vlm":
                try:
                    from mlx_vlm.generate import generate
                except ImportError as exc:
                    raise RuntimeError(
                        "mlx-vlm is not installed. Install it to use Qwen3.5 MLX text models."
                    ) from exc
                result = generate(
                    loaded.model,
                    loaded.processor,
                    prompt=rendered_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    verbose=False,
                )
                return result.text.strip()

            try:
                from mlx_lm import generate
            except ImportError as exc:
                raise RuntimeError(
                    "mlx-lm is not installed. Install it to use the live MLX text provider."
                ) from exc
            output = generate(
                loaded.model,
                loaded.processor,
                prompt=rendered_prompt,
                temp=temperature,
                max_tokens=max_tokens,
                verbose=False,
            )
            return output.strip()

    def generate_structured(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        response_model: type[SchemaT],
        max_tokens: int = 1600,
    ) -> SchemaT:
        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        full_prompt = (
            f"{prompt}\n\n"
            "Return a single JSON object matching this schema exactly.\n"
            f"{schema_json}\n"
            "Do not wrap the JSON in markdown fences."
        )
        raw = self.generate_text(
            full_prompt,
            mode=mode,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        json_text = extract_json_value(raw)
        try:
            return response_model.model_validate_json(json_text)
        except ValidationError:
            parsed = json.loads(json_text)
            coerced = self._coerce_payload(response_model, parsed)
            if coerced is None:
                raise
            return response_model.model_validate(coerced)

    def healthcheck(self) -> ProviderHealth:
        with self._lock:
            try:
                self._load(self.settings.default_mode)
            except Exception as exc:  # noqa: BLE001
                return ProviderHealth(provider=self.provider_name, available=False, detail=str(exc))
            return ProviderHealth(
                provider=self.provider_name,
                available=True,
                detail=f"Loaded {self._resolve_model_name(self.settings.default_mode)}",
            )

    def release(self) -> None:
        with self._lock, mlx_operation_lock():
            if self._loaded is None:
                return
            model = self._loaded.model
            processor = self._loaded.processor
            self._loaded = None
            del model, processor
            release_mlx_resources()

    @staticmethod
    def _render_prompt(loaded: _LoadedModel, prompt: str) -> str:
        tokenizer = getattr(loaded.processor, "tokenizer", loaded.processor)
        if not hasattr(tokenizer, "apply_chat_template") or not getattr(
            tokenizer,
            "chat_template",
            None,
        ):
            return prompt
        messages = [
            {"role": "system", "content": "You are a precise assistant. Return only the answer."},
            {"role": "user", "content": prompt},
        ]
        try:
            return tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
        except TypeError:
            return tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )

    @staticmethod
    def _coerce_payload(response_model: type[SchemaT], parsed: Any) -> Any | None:
        field_names = list(response_model.model_fields)
        if field_names != ["turns"]:
            return None
        if isinstance(parsed, list):
            return {"turns": parsed}
        if isinstance(parsed, dict) and {"turn_id", "speaker", "text"} <= set(parsed):
            return {"turns": [parsed]}
        return None
