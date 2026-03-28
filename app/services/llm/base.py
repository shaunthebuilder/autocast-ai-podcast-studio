from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

from app.schemas.audio import ProviderHealth

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class TextProvider(Protocol):
    provider_name: str

    def generate_text(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        max_tokens: int = 1200,
    ) -> str: ...

    def generate_structured(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        response_model: type[SchemaT],
        max_tokens: int = 1600,
    ) -> SchemaT: ...

    def healthcheck(self) -> ProviderHealth: ...


class FixtureTextProvider:
    provider_name = "fixture_text"

    def generate_text(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        max_tokens: int = 1200,
    ) -> str:
        del mode, temperature, max_tokens
        return prompt[:800]

    def generate_structured(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        response_model: type[SchemaT],
        max_tokens: int = 1600,
    ) -> SchemaT:
        del prompt, mode, temperature, max_tokens
        raise RuntimeError(
            "FixtureTextProvider.generate_structured should not be called directly. "
            "Fixture mode uses deterministic stage services instead."
        )

    def healthcheck(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name, available=True, detail="Fixture provider active."
        )
