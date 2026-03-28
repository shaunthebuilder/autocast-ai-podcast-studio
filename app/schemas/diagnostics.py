from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.evals import StageEvaluation


class StageGenerationDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str
    attempt: int = 1
    source: Literal["model", "fallback"]
    provider: str
    model_name: str | None = None
    error_message: str | None = None
    elapsed_seconds: float | None = None
    budget_seconds: float | None = None
    prompt_characters: int | None = None
    prompt_lines: int | None = None
    input_summary: dict[str, int | str] = Field(default_factory=dict)
    notes: str = ""


class StageDiagnosticsDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stages: list[StageGenerationDiagnostic] = Field(default_factory=list)


class QualityStageDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str
    attempt: int = 1
    quality: dict[str, float | int | bool | str]
    evaluation: StageEvaluation


class QualityDiagnosticsDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stages: list[QualityStageDiagnostic] = Field(default_factory=list)
