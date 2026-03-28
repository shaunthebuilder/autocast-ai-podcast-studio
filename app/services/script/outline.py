from __future__ import annotations

from app.schemas.request import PodcastRequest
from app.schemas.research import VerifiedResearch
from app.schemas.script import EpisodeArgumentMap, EpisodeOutline, OutlineSegment


class OutlineGenerator:
    def create_outline(
        self,
        request: PodcastRequest,
        argument_map: EpisodeArgumentMap,
        verified_research: VerifiedResearch,
    ) -> EpisodeOutline:
        minutes = float(request.target_length_min)
        weights = [0.14, 0.17, 0.17, 0.17, 0.17, 0.18]
        beats = argument_map.reasoning_beats
        beat_refs = [beat.claim_refs for beat in beats]

        segments: list[OutlineSegment] = [
            OutlineSegment(
                name="Hook",
                summary=argument_map.opening_hook,
                estimated_minutes=round(minutes * weights[0], 2),
                claim_refs=beat_refs[0] if beat_refs else [],
            ),
            OutlineSegment(
                name="Baseline",
                summary=self._baseline_summary(argument_map, verified_research),
                estimated_minutes=round(minutes * weights[1], 2),
                claim_refs=self._baseline_refs(verified_research, beat_refs),
            ),
            OutlineSegment(
                name="Case For",
                summary=self._supportive_summary(argument_map, verified_research),
                estimated_minutes=round(minutes * weights[2], 2),
                claim_refs=self._supportive_refs(verified_research, beat_refs),
            ),
            OutlineSegment(
                name="Case Against",
                summary=self._critical_summary(argument_map, verified_research),
                estimated_minutes=round(minutes * weights[3], 2),
                claim_refs=self._critical_refs(verified_research, beat_refs),
            ),
            OutlineSegment(
                name="Fault Line",
                summary=self._fault_line_summary(argument_map, verified_research),
                estimated_minutes=round(minutes * weights[4], 2),
                claim_refs=self._fault_line_refs(verified_research, beat_refs),
            ),
            OutlineSegment(
                name="Verdict",
                summary=(
                    f"{argument_map.stakes} {argument_map.unresolved_tension} "
                    f"{argument_map.closing_payoff}"
                ),
                estimated_minutes=round(minutes * weights[5], 2),
                claim_refs=beat_refs[-1] if beat_refs else [],
            ),
        ]
        total = round(sum(segment.estimated_minutes for segment in segments), 2)
        surprise_moment = (
            self._first_contradiction(verified_research) or argument_map.misconception_or_reversal
        )
        return EpisodeOutline(
            segments=segments,
            estimated_minutes_total=total,
            hook=argument_map.opening_hook,
            surprise_moment=surprise_moment,
            wrap_up=argument_map.closing_payoff,
        )

    @staticmethod
    def _baseline_summary(
        argument_map: EpisodeArgumentMap,
        verified_research: VerifiedResearch,
    ) -> str:
        dossier = verified_research.dossier
        if dossier is not None and dossier.agreement_points:
            baseline = dossier.agreement_points[0].statement
            return f"{baseline} {argument_map.stakes}"
        if verified_research.fact_claim_cards:
            return f"{verified_research.fact_claim_cards[0].claim_text} {argument_map.stakes}"
        return argument_map.stakes

    @staticmethod
    def _supportive_summary(
        argument_map: EpisodeArgumentMap,
        verified_research: VerifiedResearch,
    ) -> str:
        dossier = verified_research.dossier
        if dossier is not None:
            for viewpoint in dossier.viewpoint_cards:
                if viewpoint.stance in {"supportive", "affirming", "positive", "pro"}:
                    return (
                        f"{viewpoint.attribution_text} {viewpoint.viewpoint_text} "
                        f"{argument_map.core_thesis}"
                    )
            if dossier.debate_angles:
                return (
                    f"{argument_map.core_thesis} The strongest case for it is "
                    f"{dossier.debate_angles[0].angle.lower()}."
                )
        return argument_map.core_thesis

    @classmethod
    def _critical_summary(
        cls,
        argument_map: EpisodeArgumentMap,
        verified_research: VerifiedResearch,
    ) -> str:
        dossier = verified_research.dossier
        if dossier is not None:
            for viewpoint in dossier.viewpoint_cards:
                if viewpoint.stance in {"critical", "skeptical", "negative", "against"}:
                    return f"{viewpoint.attribution_text} {viewpoint.viewpoint_text}"
            if dossier.contradictions:
                return f"{dossier.contradictions[0].statement} {argument_map.counter_thesis}"
            tradeoff = cls._tradeoff_fact(verified_research)
            if tradeoff is not None:
                return (
                    "Counter-position material is thin, so the challenge comes from "
                    f"the tradeoff that {tradeoff} {argument_map.counter_thesis}"
                )
        return argument_map.counter_thesis

    @classmethod
    def _fault_line_summary(
        cls,
        argument_map: EpisodeArgumentMap,
        verified_research: VerifiedResearch,
    ) -> str:
        dossier = verified_research.dossier
        if dossier is not None:
            agreement = dossier.agreement_points[0].statement if dossier.agreement_points else None
            contradiction = dossier.contradictions[0].statement if dossier.contradictions else None
            if agreement and contradiction:
                return f"{agreement} The live fault line is {contradiction}"
            if contradiction:
                return f"{contradiction} {argument_map.unresolved_tension}"
        return argument_map.misconception_or_reversal

    @staticmethod
    def _baseline_refs(
        verified_research: VerifiedResearch,
        beat_refs: list[list[str]],
    ) -> list[str]:
        if verified_research.fact_claim_cards:
            return verified_research.fact_claim_cards[0].supporting_source_ids[:3]
        return beat_refs[0] if beat_refs else []

    @staticmethod
    def _supportive_refs(
        verified_research: VerifiedResearch,
        beat_refs: list[list[str]],
    ) -> list[str]:
        dossier = verified_research.dossier
        if dossier is not None:
            for viewpoint in dossier.viewpoint_cards:
                if viewpoint.stance in {"supportive", "affirming", "positive", "pro"}:
                    return viewpoint.source_ids[:3]
        return beat_refs[0] if beat_refs else []

    @classmethod
    def _critical_refs(
        cls,
        verified_research: VerifiedResearch,
        beat_refs: list[list[str]],
    ) -> list[str]:
        dossier = verified_research.dossier
        if dossier is not None:
            for viewpoint in dossier.viewpoint_cards:
                if viewpoint.stance in {"critical", "skeptical", "negative", "against"}:
                    return viewpoint.source_ids[:3]
            if dossier.contradictions:
                return dossier.contradictions[0].source_ids[:3]
        tradeoff = cls._tradeoff_fact_card(verified_research)
        if tradeoff is not None:
            return tradeoff.supporting_source_ids[:3]
        return beat_refs[1] if len(beat_refs) > 1 else (beat_refs[0] if beat_refs else [])

    @staticmethod
    def _fault_line_refs(
        verified_research: VerifiedResearch,
        beat_refs: list[list[str]],
    ) -> list[str]:
        dossier = verified_research.dossier
        if dossier is not None and dossier.contradictions:
            return dossier.contradictions[0].source_ids[:3]
        return beat_refs[-1] if beat_refs else []

    @staticmethod
    def _first_contradiction(verified_research: VerifiedResearch) -> str | None:
        dossier = verified_research.dossier
        if dossier is None or not dossier.contradictions:
            return None
        return dossier.contradictions[0].statement

    @classmethod
    def _tradeoff_fact(cls, verified_research: VerifiedResearch) -> str | None:
        card = cls._tradeoff_fact_card(verified_research)
        return card.claim_text if card is not None else None

    @staticmethod
    def _tradeoff_fact_card(verified_research: VerifiedResearch):
        for card in verified_research.fact_claim_cards:
            lowered = card.claim_text.lower()
            if any(
                marker in lowered for marker in ("cost", "limit", "tradeoff", "risk", "bottleneck")
            ):
                return card
        if len(verified_research.fact_claim_cards) > 1:
            return verified_research.fact_claim_cards[1]
        return None
