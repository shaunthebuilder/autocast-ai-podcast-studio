from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DebateMove = Literal[
    "hook",
    "thesis",
    "challenge",
    "rebuttal",
    "reversal",
    "stakes",
    "synthesis",
    "closing_question",
]


class OutlineSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    summary: str
    estimated_minutes: float
    claim_refs: list[str]


class EpisodeOutline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segments: list[OutlineSegment]
    estimated_minutes_total: float
    hook: str
    surprise_moment: str
    wrap_up: str


class ArgumentBeat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    subtopic: str
    claim_refs: list[str]
    evidence: str
    challenge: str
    implication: str


class EpisodeArgumentMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    central_question: str
    opening_hook: str
    stakes: str
    core_thesis: str
    counter_thesis: str
    reasoning_beats: list[ArgumentBeat]
    misconception_or_reversal: str
    unresolved_tension: str
    closing_payoff: str


class ScriptTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: int
    speaker: str
    role: str
    emotion: str
    pause_before_ms: int = 0
    pause_after_ms: int = 250
    speaking_rate: float = 1.0
    text: str
    estimated_seconds: float
    debate_move: DebateMove = "thesis"
    argument_beat_refs: list[str] = Field(default_factory=list)
    overlap_with_previous_ms: int = 0
    source_refs: list[str] = Field(default_factory=list)


class ScriptDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    outline: EpisodeOutline
    turns: list[ScriptTurn]
    estimated_minutes_total: float
    warnings: list[str] = Field(default_factory=list)


class ScriptUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turns: list[ScriptTurn]
