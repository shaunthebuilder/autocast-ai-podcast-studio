from __future__ import annotations

from app.schemas.request import PodcastRequest
from app.schemas.research import ResearchPlan
from app.services.research.planner import ResearchPlanner


class _FailingTextProvider:
    provider_name = "failing_provider"

    def generate_text(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        max_tokens: int = 1200,
    ) -> str:
        raise RuntimeError("not used")

    def generate_structured(
        self,
        prompt: str,
        *,
        mode: str,
        temperature: float,
        response_model: type,
        max_tokens: int = 1600,
    ):
        del prompt, mode, temperature, response_model, max_tokens
        raise RuntimeError("synthetic structured generation failure")

    def healthcheck(self):
        raise RuntimeError("not used")

    @staticmethod
    def _resolve_model_name(mode: str) -> str:
        return f"fake-{mode}"


def test_planner_captures_model_failure_in_diagnostics() -> None:
    planner = ResearchPlanner(text_provider=_FailingTextProvider(), fixture_mode=False)
    request = PodcastRequest(
        job_id="job123",
        topic="How container shipping changed global trade",
        target_length_min=8,
        host_a_persona_id="fixture_host_a",
        host_b_persona_id="fixture_host_b",
        mode="quality",
    )

    plan, diagnostic = planner.plan_with_diagnostic(request)

    assert isinstance(plan, ResearchPlan)
    assert diagnostic.stage == "research_planning"
    assert diagnostic.source == "fallback"
    assert diagnostic.provider == "deterministic_planner"
    assert diagnostic.model_name == "fake-quality"
    assert "synthetic structured generation failure" in str(diagnostic.error_message)
