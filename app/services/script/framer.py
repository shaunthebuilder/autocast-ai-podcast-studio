from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.core.prompts import load_prompt
from app.schemas.diagnostics import StageGenerationDiagnostic
from app.schemas.request import PodcastRequest
from app.schemas.research import EvidenceClaim, VerifiedResearch
from app.schemas.script import ArgumentBeat, EpisodeArgumentMap
from app.services.llm.base import TextProvider
from app.services.llm.prompt_compaction import compact_verified_research_for_framing


class ArgumentBeatPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    subtopic: str
    claim_refs: list[str]
    evidence: str
    challenge: str
    implication: str


class EpisodeArgumentMapPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    central_question: str
    opening_hook: str
    stakes: str
    core_thesis: str
    counter_thesis: str
    reasoning_beats: list[ArgumentBeatPayload]
    misconception_or_reversal: str
    unresolved_tension: str
    closing_payoff: str


class EditorialFramer:
    def __init__(
        self,
        text_provider: TextProvider | None,
        fixture_mode: bool,
        *,
        enable_model_generation: bool = False,
    ) -> None:
        self.text_provider = text_provider
        self.fixture_mode = fixture_mode
        self.enable_model_generation = enable_model_generation

    def frame(
        self, request: PodcastRequest, verified_research: VerifiedResearch
    ) -> EpisodeArgumentMap:
        framed, _ = self.frame_with_diagnostic(request, verified_research)
        return framed

    def frame_with_diagnostic(
        self,
        request: PodcastRequest,
        verified_research: VerifiedResearch,
    ) -> tuple[EpisodeArgumentMap, StageGenerationDiagnostic]:
        fallback_error: str | None = None
        if (
            not self.fixture_mode
            and self.text_provider is not None
            and self.enable_model_generation
        ):
            prompt = load_prompt("editorial_framing.md").format(
                topic=request.topic,
                target_length=request.target_length_min,
                audience=request.audience or "",
                angle=request.angle or "",
                verified_research=compact_verified_research_for_framing(verified_research),
            )
            try:
                payload = self.text_provider.generate_structured(
                    prompt,
                    mode=request.mode,
                    temperature=0.35,
                    response_model=EpisodeArgumentMapPayload,
                    max_tokens=900,
                )
                return (
                    EpisodeArgumentMap.model_validate(payload.model_dump(mode="json")),
                    StageGenerationDiagnostic(
                        stage="editorial_framing",
                        source="model",
                        provider=getattr(self.text_provider, "provider_name", "unknown"),
                        model_name=self._model_name(request.mode),
                        prompt_characters=len(prompt),
                        prompt_lines=prompt.count("\n") + 1,
                        input_summary={"claims": min(len(verified_research.claims), 5)},
                        notes="Structured argument map accepted.",
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                fallback_error = str(exc)
        return (
            self._deterministic_frame(request, verified_research),
            StageGenerationDiagnostic(
                stage="editorial_framing",
                source="fallback",
                provider="deterministic_editorial_framer",
                model_name=self._model_name(request.mode),
                error_message=fallback_error or "Model framing is disabled by settings.",
                input_summary={"claims": len(verified_research.claims)},
                notes="Fallback framing built thesis, counter-thesis, and reasoning beats.",
            ),
        )

    def _deterministic_frame(
        self,
        request: PodcastRequest,
        verified_research: VerifiedResearch,
    ) -> EpisodeArgumentMap:
        supported = [claim for claim in verified_research.claims if claim.status != "unsupported"]
        if not supported:
            supported = verified_research.claims[:1]
        dossier = verified_research.dossier
        core_claim = supported[0]
        counter_claim = supported[1] if len(supported) > 1 else core_claim
        stakes_claim = supported[2] if len(supported) > 2 else counter_claim
        last_claim = supported[-1]

        beats: list[ArgumentBeat] = []
        max_beats = min(max(len(supported), 3), 5)
        for index, claim in enumerate(supported[:max_beats], start=1):
            challenge = self._challenge_for_claim(claim, supported, index)
            implication = self._implication_for_claim(claim, stakes_claim, index)
            beats.append(
                ArgumentBeat(
                    label=f"Beat {index}",
                    subtopic=claim.subtopic,
                    claim_refs=[claim.claim_id],
                    evidence=self._sentence(claim.claim_text),
                    challenge=challenge,
                    implication=implication,
                )
            )

        return EpisodeArgumentMap(
            central_question=self._central_question(
                request.topic, core_claim, counter_claim, dossier
            ),
            opening_hook=self._opening_hook(request.topic, core_claim, counter_claim, dossier),
            stakes=self._stakes(request.topic, stakes_claim, dossier),
            core_thesis=self._core_thesis(core_claim),
            counter_thesis=self._counter_thesis(counter_claim, core_claim, dossier),
            reasoning_beats=beats,
            misconception_or_reversal=self._misconception_or_reversal(
                request.topic, counter_claim, last_claim, dossier
            ),
            unresolved_tension=self._unresolved_tension(
                request.topic,
                verified_research,
                last_claim,
            ),
            closing_payoff=self._closing_payoff(request.topic, core_claim, last_claim),
        )

    @staticmethod
    def _sentence(text: str) -> str:
        cleaned = " ".join(text.split()).strip()
        return cleaned.rstrip(".") + "."

    @classmethod
    def _central_question(
        cls, topic: str, core_claim: EvidenceClaim, counter_claim: EvidenceClaim, dossier
    ) -> str:
        if dossier is not None and dossier.debate_angles:
            return (
                f"Which interpretation of {topic.lower()} survives the richest "
                f"evidence set: {dossier.debate_angles[0].angle.lower()}?"
            )
        return (
            f"What is the real reason {topic.lower()} mattered: the obvious headline, "
            "or the deeper system change behind "
            f"{cls._sentence(counter_claim.claim_text).rstrip('.')}?"
        )

    @classmethod
    def _opening_hook(
        cls, topic: str, core_claim: EvidenceClaim, counter_claim: EvidenceClaim, dossier
    ) -> str:
        if dossier is not None and dossier.agreement_points and dossier.contradictions:
            return (
                f"Serious sources already agree on one thing: "
                f"{dossier.agreement_points[0].statement} "
                f"But the fight starts here: {dossier.contradictions[0].statement}"
            )
        if dossier is not None and dossier.viewpoint_cards:
            viewpoint = dossier.viewpoint_cards[0]
            return (
                f"Most people treat {topic.lower()} like a settled story. "
                f"But {viewpoint.attribution_text.lower()} {viewpoint.viewpoint_text}"
            )
        if dossier is not None and dossier.contradictions:
            return (
                f"Most people think {topic.lower()} is straightforward. "
                f"But the source file splits immediately: {dossier.contradictions[0].statement}"
            )
        return (
            f"Most people treat {topic.lower()} like a settled story. "
            f"But if {cls._sentence(core_claim.claim_text).rstrip('.')}, "
            "the harder question is whether the real transformation was hiding inside "
            f"{cls._sentence(counter_claim.claim_text).rstrip('.')}."
        )

    @classmethod
    def _stakes(cls, topic: str, stakes_claim: EvidenceClaim, dossier) -> str:
        if dossier is not None and dossier.agreement_points:
            return (
                f"{dossier.agreement_points[0].statement} "
                "What is still live is whether "
                f"{cls._sentence(stakes_claim.claim_text).rstrip('.')}"
                " changes the broader verdict."
            )
        if dossier is not None and dossier.coverage_report.recent_source_count:
            return (
                f"This matters because {cls._sentence(stakes_claim.claim_text).rstrip('.')}. "
                "The dossier also shows "
                f"{dossier.coverage_report.recent_source_count} recent sources, "
                "which means the argument is still moving in public."
            )
        return (
            f"This matters because {cls._sentence(stakes_claim.claim_text).rstrip('.')}. "
            f"If that is true, {topic.lower()} was not a side note; it changed how power, risk, "
            "or advantage moved through the system."
        )

    @classmethod
    def _core_thesis(cls, claim: EvidenceClaim) -> str:
        return cls._sentence(claim.claim_text)

    @classmethod
    def _counter_thesis(cls, claim: EvidenceClaim, core_claim: EvidenceClaim, dossier) -> str:
        if dossier is not None and dossier.viewpoint_cards:
            viewpoint = dossier.viewpoint_cards[0]
            return (
                f"The strongest pushback in the dossier is explicitly attributed: "
                f"{viewpoint.attribution_text} {viewpoint.viewpoint_text}"
            )
        if claim.claim_id == core_claim.claim_id:
            return (
                "The obvious interpretation understates the story because "
                f"{cls._sentence(core_claim.claim_text).rstrip('.')}"
                " only became decisive once it rewired the surrounding system."
            )
        return (
            f"The tempting counterargument is that {cls._sentence(claim.claim_text).rstrip('.')}"
            " explains the whole story, when it may only explain the surface."
        )

    @classmethod
    def _challenge_for_claim(
        cls, claim: EvidenceClaim, claims: list[EvidenceClaim], index: int
    ) -> str:
        if index == 1:
            return "Is that the root cause, or just the first visible effect?"
        previous = claims[index - 2]
        return (
            f"If {cls._sentence(previous.claim_text).rstrip('.')}, "
            f"why was {claim.subtopic.lower()} "
            "the point where the consequences became impossible to ignore?"
        )

    @classmethod
    def _implication_for_claim(
        cls, claim: EvidenceClaim, stakes_claim: EvidenceClaim, index: int
    ) -> str:
        if index == 1:
            return (
                f"If {cls._sentence(claim.claim_text).rstrip('.')}, "
                "then the system was more fragile "
                "or more malleable than it first looked."
            )
        return (
            "That pushes the episode toward a bigger claim: "
            f"{cls._sentence(stakes_claim.claim_text).rstrip('.')}"
        )

    @classmethod
    def _misconception_or_reversal(
        cls, topic: str, counter_claim: EvidenceClaim, last_claim: EvidenceClaim, dossier
    ) -> str:
        if dossier is not None and dossier.viewpoint_cards:
            viewpoint = dossier.viewpoint_cards[0]
            return (
                f"The misconception is that {topic.lower()} collapses into one neat story. "
                "The reversal is that "
                f"{viewpoint.attribution_text.lower()} {viewpoint.viewpoint_text}"
            )
        if dossier is not None and dossier.contradictions:
            return (
                f"The misconception is that {topic.lower()} collapses into one neat story. "
                f"The reversal is that {dossier.contradictions[0].statement.lower()}"
            )
        return (
            f"The misconception is that {topic.lower()} was only about "
            f"{counter_claim.subtopic.lower()}. "
            "The reversal is that "
            f"{cls._sentence(last_claim.claim_text).rstrip('.')}"
            " changes what the topic was actually doing."
        )

    @classmethod
    def _unresolved_tension(
        cls, topic: str, verified_research: VerifiedResearch, last_claim: EvidenceClaim
    ) -> str:
        if verified_research.dossier is not None and verified_research.dossier.contradictions:
            return verified_research.dossier.contradictions[0].statement
        weak = [claim.subtopic for claim in verified_research.claims if claim.status == "weak"]
        if verified_research.viewpoint_cards:
            viewpoint = verified_research.viewpoint_cards[0]
            return (
                f"The open tension is whether {viewpoint.attribution_text.lower()} "
                f"{viewpoint.viewpoint_text.lower()} changes the verdict on {topic.lower()}, "
                "or simply sharpens the disagreement."
            )
        if weak:
            return (
                f"The open tension is whether {', '.join(weak[:2]).lower()} changes the verdict on "
                f"{topic.lower()}, or simply complicates it."
            )
        return (
            "The open tension is whether the same force behind "
            f"{cls._sentence(last_claim.claim_text).rstrip('.')}"
            " also created costs or dependencies that are easy to miss."
        )

    @classmethod
    def _closing_payoff(
        cls, topic: str, core_claim: EvidenceClaim, last_claim: EvidenceClaim
    ) -> str:
        return (
            f"The payoff is that {topic.lower()} still matters because "
            f"{cls._sentence(core_claim.claim_text).rstrip('.')} and because "
            f"{cls._sentence(last_claim.claim_text).rstrip('.')}. "
            "That leaves the listener with an argument, not just a summary."
        )

    def _model_name(self, mode: str) -> str | None:
        if self.text_provider is None:
            return None
        resolver = getattr(self.text_provider, "_resolve_model_name", None)
        if callable(resolver):
            return str(resolver(mode))
        return None


def render_argument_map_markdown(argument_map: EpisodeArgumentMap) -> str:
    lines = [
        "# Editorial Argument Map",
        "",
        f"**Central Question:** {argument_map.central_question}",
        "",
        f"**Opening Hook:** {argument_map.opening_hook}",
        "",
        f"**Stakes:** {argument_map.stakes}",
        "",
        f"**Core Thesis:** {argument_map.core_thesis}",
        "",
        f"**Counter Thesis:** {argument_map.counter_thesis}",
        "",
        "## Reasoning Beats",
        "",
    ]
    for beat in argument_map.reasoning_beats:
        lines.extend(
            [
                f"### {beat.label} · {beat.subtopic}",
                f"- Evidence: {beat.evidence}",
                f"- Challenge: {beat.challenge}",
                f"- Implication: {beat.implication}",
                f"- Claim refs: {', '.join(beat.claim_refs) or 'none'}",
                "",
            ]
        )
    lines.extend(
        [
            f"**Misconception / Reversal:** {argument_map.misconception_or_reversal}",
            "",
            f"**Unresolved Tension:** {argument_map.unresolved_tension}",
            "",
            f"**Closing Payoff:** {argument_map.closing_payoff}",
            "",
        ]
    )
    return "\n".join(lines)
