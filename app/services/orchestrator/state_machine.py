from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from app.schemas.job import JobStage

STAGE_SEQUENCE = [
    JobStage.REQUEST_INTAKE,
    JobStage.TOPIC_UNDERSTANDING,
    JobStage.TOPIC_CLASSIFICATION,
    JobStage.RESEARCH_PLANNING,
    JobStage.PLAN_EVALUATION,
    JobStage.SOURCE_RETRIEVAL,
    JobStage.RESEARCH_EVALUATION,
    JobStage.EVIDENCE_VERIFICATION,
    JobStage.EDITORIAL_FRAMING,
    JobStage.EPISODE_OUTLINE,
    JobStage.SCRIPT_DRAFT,
    JobStage.SCRIPT_EVALUATION,
    JobStage.DIALOGUE_POLISH,
    JobStage.DIALOGUE_EVALUATION,
    JobStage.TTS_RENDER,
    JobStage.FINALIZATION,
]


@dataclass
class StageTimer:
    stage: JobStage
    started_at: float

    @classmethod
    def start(cls, stage: JobStage) -> StageTimer:
        return cls(stage=stage, started_at=perf_counter())

    def elapsed(self) -> float:
        return round(perf_counter() - self.started_at, 3)
