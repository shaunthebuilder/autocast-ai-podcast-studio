from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StageEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    pass_: bool = Field(alias="pass")
    score: int
    missing_subtopics: list[str] = Field(default_factory=list)
    weak_claims: list[str] = Field(default_factory=list)
    retry_queries: list[str] = Field(default_factory=list)
    notes: str


class StageRetryAdvice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retry: bool
    instructions: list[str] = Field(default_factory=list)
