from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.prompts import load_prompt
from app.schemas.diagnostics import StageGenerationDiagnostic
from app.schemas.request import PodcastRequest
from app.schemas.research import EvidenceClaim, VerifiedResearch
from app.schemas.script import (
    EpisodeArgumentMap,
    EpisodeOutline,
    OutlineSegment,
    ScriptDocument,
    ScriptTurn,
)
from app.services.llm.base import TextProvider
from app.services.llm.prompt_compaction import (
    compact_argument_map,
    compact_outline,
    compact_retry_feedback,
    compact_verified_research,
)
from app.services.script.analysis import (
    artifact_turn_count,
    closing_payoff_present,
    normalize_turn_text,
    opening_hook_present,
    repeated_source_ref_groups,
    source_group_diversity,
)
from app.services.script.duration import estimate_script_minutes, estimate_turn_seconds


class DraftTurnPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker: Literal["host_a", "host_b"]
    text: str
    debate_move: str | None = None
    argument_beat_refs: list[str] = Field(default_factory=list)
    source_refs: list[str] = Field(default_factory=list)


class DraftScriptPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turns: list[DraftTurnPayload]


class ScriptWriter:
    def __init__(self, text_provider: TextProvider | None, fixture_mode: bool) -> None:
        self.text_provider = text_provider
        self.fixture_mode = fixture_mode

    def draft(
        self,
        request: PodcastRequest,
        argument_map: EpisodeArgumentMap,
        outline: EpisodeOutline,
        verified_research: VerifiedResearch,
    ) -> ScriptDocument:
        script, _ = self.draft_with_diagnostic(
            request,
            argument_map,
            outline,
            verified_research,
        )
        return script

    def draft_with_diagnostic(
        self,
        request: PodcastRequest,
        argument_map: EpisodeArgumentMap,
        outline: EpisodeOutline,
        verified_research: VerifiedResearch,
        retry_feedback: list[str] | None = None,
    ) -> tuple[ScriptDocument, StageGenerationDiagnostic]:
        fallback_error: str | None = None
        if not self.fixture_mode and self.text_provider is not None:
            prompt = load_prompt("script_writer.md").format(
                topic=request.topic,
                target_length=request.target_length_min,
                argument_map=compact_argument_map(argument_map),
                outline=compact_outline(outline),
                verified_research=compact_verified_research(verified_research),
                retry_feedback=compact_retry_feedback(retry_feedback or []),
            )
            try:
                payload = self.text_provider.generate_structured(
                    prompt,
                    mode=request.mode,
                    temperature=0.55,
                    response_model=DraftScriptPayload,
                    max_tokens=2200,
                )
                return (
                    self._script_from_payload(
                        payload,
                        request,
                        argument_map,
                        outline,
                        verified_research,
                    ),
                    StageGenerationDiagnostic(
                        stage="script_draft",
                        source="model",
                        provider=getattr(self.text_provider, "provider_name", "unknown"),
                        model_name=self._model_name(request.mode),
                        prompt_characters=len(prompt),
                        prompt_lines=prompt.count("\n") + 1,
                        input_summary={
                            "claims": min(len(verified_research.claims), 6),
                            "beats": len(argument_map.reasoning_beats),
                            "segments": len(outline.segments),
                            "retry_feedback": len(retry_feedback or []),
                        },
                        notes="Structured script output accepted.",
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                fallback_error = str(exc)
        return (
            self._deterministic_draft(request, argument_map, outline, verified_research),
            StageGenerationDiagnostic(
                stage="script_draft",
                source="fallback",
                provider="deterministic_script_writer",
                model_name=self._model_name(request.mode),
                error_message=fallback_error,
                input_summary={
                    "claims": len(verified_research.claims),
                    "beats": len(argument_map.reasoning_beats),
                    "segments": len(outline.segments),
                },
                notes="Fallback script writer used debate-first argument beats.",
            ),
        )

    def _script_from_payload(
        self,
        payload: DraftScriptPayload,
        request: PodcastRequest,
        argument_map: EpisodeArgumentMap,
        outline: EpisodeOutline,
        verified_research: VerifiedResearch,
    ) -> ScriptDocument:
        if not payload.turns:
            raise ValueError("Structured script payload was empty.")
        turns: list[ScriptTurn] = []
        seen: set[str] = set()
        for index, item in enumerate(payload.turns, start=1):
            text = " ".join(item.text.split())
            normalized = normalize_turn_text(text)
            if not normalized:
                raise ValueError("Structured script payload contained an empty turn.")
            if normalized in seen:
                raise ValueError("Structured script payload repeated the same turn text.")
            seen.add(normalized)
            if not item.source_refs:
                raise ValueError("Structured script payload omitted source refs.")
            pause_before = 130 if item.speaker == "host_a" else 90
            pause_after = 220 if item.speaker == "host_a" else 300
            turns.append(
                ScriptTurn(
                    turn_id=index,
                    speaker=item.speaker,
                    role="challenger" if item.speaker == "host_a" else "litigator",
                    emotion="probing" if item.speaker == "host_a" else "authoritative",
                    pause_before_ms=pause_before,
                    pause_after_ms=pause_after,
                    speaking_rate=1.0,
                    text=text,
                    estimated_seconds=estimate_turn_seconds(
                        text,
                        speaking_rate=1.0,
                        pause_before_ms=pause_before,
                        pause_after_ms=pause_after,
                    ),
                    debate_move=self._resolve_debate_move(item.debate_move, index, item.speaker),
                    argument_beat_refs=self._resolve_argument_beat_refs(
                        item.argument_beat_refs,
                        item.source_refs,
                        index,
                        argument_map,
                    ),
                    source_refs=item.source_refs,
                )
            )
        turns = self._stabilize_model_turns(
            request,
            argument_map,
            outline,
            verified_research,
            turns,
        )
        return ScriptDocument(
            title=request.topic,
            outline=outline,
            turns=turns,
            estimated_minutes_total=estimate_script_minutes(turns),
            warnings=list(verified_research.warnings),
        )

    def _stabilize_model_turns(
        self,
        request: PodcastRequest,
        argument_map: EpisodeArgumentMap,
        outline: EpisodeOutline,
        verified_research: VerifiedResearch,
        turns: list[ScriptTurn],
    ) -> list[ScriptTurn]:
        stabilized = [turn.model_copy(deep=True) for turn in turns]
        template = self._deterministic_draft(request, argument_map, outline, verified_research)
        template_turns = [
            turn.model_copy(deep=True) for turn in template.turns if self._turn_is_usable(turn)
        ]
        minimum_minutes = 6.0
        minimum_turns = 8

        if template_turns and not opening_hook_present(stabilized):
            stabilized[0] = template_turns[0].model_copy(deep=True)

        if template_turns:
            stabilized = self._enrich_model_turns(
                stabilized,
                template_turns,
                minimum_minutes=minimum_minutes,
                minimum_turns=minimum_turns,
            )

        if estimate_script_minutes(stabilized) < minimum_minutes:
            stabilized = self._add_claim_bridges(
                stabilized,
                verified_research.claims,
                minimum_minutes=minimum_minutes,
            )

        if template_turns and not closing_payoff_present(stabilized):
            stabilized[-1] = template_turns[-1].model_copy(deep=True)

        reindexed: list[ScriptTurn] = []
        for index, turn in enumerate(stabilized, start=1):
            updated = turn.model_copy(deep=True)
            updated.turn_id = index
            updated.estimated_seconds = estimate_turn_seconds(
                updated.text,
                speaking_rate=updated.speaking_rate,
                pause_before_ms=updated.pause_before_ms,
                pause_after_ms=updated.pause_after_ms,
            )
            reindexed.append(updated)
        if (
            source_group_diversity(reindexed) < 0.3
            or repeated_source_ref_groups(reindexed) > max(4, len(reindexed) // 4)
        ) and template_turns:
            reindexed = self._redistribute_source_refs(reindexed, template_turns)
        return reindexed

    @staticmethod
    def _redistribute_source_refs(
        turns: list[ScriptTurn],
        template_turns: list[ScriptTurn],
    ) -> list[ScriptTurn]:
        distinct_groups: list[list[str]] = []
        for template_turn in template_turns:
            if template_turn.source_refs and template_turn.source_refs not in distinct_groups:
                distinct_groups.append(template_turn.source_refs)
        if not distinct_groups:
            return turns
        redistributed: list[ScriptTurn] = []
        for index, turn in enumerate(turns):
            updated = turn.model_copy(deep=True)
            updated.source_refs = list(distinct_groups[index % len(distinct_groups)])
            redistributed.append(updated)
        return redistributed

    @classmethod
    def _enrich_model_turns(
        cls,
        turns: list[ScriptTurn],
        template_turns: list[ScriptTurn],
        *,
        minimum_minutes: float,
        minimum_turns: int,
    ) -> list[ScriptTurn]:
        enriched = [turn.model_copy(deep=True) for turn in turns]
        seen = {normalize_turn_text(turn.text) for turn in enriched}
        max_new_turns = max(0, minimum_turns - len(enriched)) + 1
        new_turns_added = 0
        for template_turn in template_turns:
            if (
                estimate_script_minutes(enriched) >= minimum_minutes
                and len(enriched) >= minimum_turns
            ):
                break
            normalized = normalize_turn_text(template_turn.text)
            if not normalized or normalized in seen:
                continue
            if cls._expand_matching_turn(enriched, template_turn):
                seen.add(normalized)
                continue
            if new_turns_added >= max_new_turns:
                continue
            insertion_index = max(len(enriched) - 1, 0)
            enriched.insert(insertion_index, template_turn.model_copy(deep=True))
            new_turns_added += 1
            seen.add(normalized)
        return enriched

    @classmethod
    def _add_claim_bridges(
        cls,
        turns: list[ScriptTurn],
        claims: list[EvidenceClaim],
        *,
        minimum_minutes: float,
    ) -> list[ScriptTurn]:
        enriched = [turn.model_copy(deep=True) for turn in turns]
        seen = {normalize_turn_text(turn.text) for turn in enriched}
        for claim in claims:
            if estimate_script_minutes(enriched) >= minimum_minutes:
                break
            sentence = cls._claim_bridge_sentence(claim)
            normalized = normalize_turn_text(sentence)
            if not normalized or normalized in seen:
                continue
            speaker = "host_a" if len(enriched) % 2 == 0 else "host_b"
            bridge = cls._turn_from_text(
                turn_id=0,
                speaker=speaker,
                text=sentence,
                source_refs=list(claim.supporting_source_ids[:3]),
            )
            enriched.insert(max(len(enriched) - 1, 0), bridge)
            seen.add(normalized)
        return enriched

    @staticmethod
    def _expand_matching_turn(turns: list[ScriptTurn], template_turn: ScriptTurn) -> bool:
        if len(turns) <= 2:
            return False
        for existing in reversed(turns[1:-1]):
            if existing.speaker != template_turn.speaker:
                continue
            if len(existing.text.split()) >= 96:
                continue
            existing.text = existing.text.rstrip(".?!") + " " + template_turn.text
            existing.estimated_seconds = estimate_turn_seconds(
                existing.text,
                speaking_rate=existing.speaking_rate,
                pause_before_ms=existing.pause_before_ms,
                pause_after_ms=existing.pause_after_ms,
            )
            existing.source_refs = list(
                dict.fromkeys(existing.source_refs + template_turn.source_refs)
            )
            return True
        return False

    def _deterministic_draft(
        self,
        request: PodcastRequest,
        argument_map: EpisodeArgumentMap,
        outline: EpisodeOutline,
        verified_research: VerifiedResearch,
    ) -> ScriptDocument:
        claim_lookup = {claim.claim_id: claim for claim in verified_research.claims}
        turns: list[ScriptTurn] = []
        seen: set[str] = set()
        turn_id = 1

        opening_refs = self._source_groups_for_refs(
            self._refs_for_claims(argument_map.reasoning_beats[:1], claim_lookup)
        )[0]
        thesis_refs = self._source_groups_for_refs(
            self._refs_for_claims(argument_map.reasoning_beats[1:2], claim_lookup)
            or self._refs_for_claims(argument_map.reasoning_beats[:1], claim_lookup)
        )[0]
        opening_turns = [
            (
                "host_a",
                self._host_a_hook(argument_map.opening_hook, argument_map.central_question),
                "hook",
                [argument_map.reasoning_beats[0].label] if argument_map.reasoning_beats else [],
                opening_refs,
            ),
            (
                "host_b",
                self._host_b_thesis(argument_map.core_thesis, argument_map.stakes),
                "thesis",
                [argument_map.reasoning_beats[0].label] if argument_map.reasoning_beats else [],
                thesis_refs or self._refs_for_claim_text(argument_map.core_thesis, claim_lookup),
            ),
        ]

        middle_turns: list[tuple[str, str, str, list[str], list[str]]] = []
        for index, beat in enumerate(argument_map.reasoning_beats[:3], start=1):
            refs = self._refs_for_beat(beat, claim_lookup)
            ref_groups = self._source_groups_for_refs(refs)
            middle_turns.extend(
                [
                    (
                        "host_a",
                        self._host_a_challenge(beat, index),
                        "challenge",
                        [beat.label],
                        ref_groups[0],
                    ),
                    (
                        "host_b",
                        self._host_b_rebuttal(beat, argument_map, index),
                        "rebuttal",
                        [beat.label],
                        ref_groups[1],
                    ),
                ]
            )
        stakes_refs = self._combine_refs(
            self._refs_for_claim_text(argument_map.stakes, claim_lookup),
            self._refs_for_claims(argument_map.reasoning_beats[1:3], claim_lookup),
        )
        middle_turns.insert(
            min(4, len(middle_turns)),
            (
                "host_a",
                self._host_a_stakes(argument_map.stakes),
                "stakes",
                [beat.label for beat in argument_map.reasoning_beats[1:3]],
                stakes_refs,
            ),
        )
        if verified_research.viewpoint_cards:
            viewpoint = verified_research.viewpoint_cards[0]
            middle_turns.insert(
                min(5, len(middle_turns)),
                (
                    "host_b",
                    self._host_b_viewpoint(viewpoint.attribution_text, viewpoint.viewpoint_text),
                    "rebuttal",
                    [viewpoint.subtopic],
                    viewpoint.source_ids[:3] or self._fallback_source_refs(verified_research),
                ),
            )
            if len(verified_research.viewpoint_cards) > 1:
                counter_view = verified_research.viewpoint_cards[1]
                middle_turns.insert(
                    min(6, len(middle_turns)),
                    (
                        "host_a",
                        self._host_a_viewpoint_challenge(
                            counter_view.attribution_text,
                            counter_view.viewpoint_text,
                        ),
                        "challenge",
                        [counter_view.subtopic],
                        counter_view.source_ids[:3]
                        or self._fallback_source_refs(verified_research),
                    ),
                )

        closing_refs = self._combine_refs(
            self._refs_for_claims(argument_map.reasoning_beats[-2:], claim_lookup),
            self._refs_for_claim_text(argument_map.closing_payoff, claim_lookup),
        )
        closing_turns = [
            (
                "host_a",
                self._host_a_reversal(
                    argument_map.misconception_or_reversal,
                    argument_map.unresolved_tension,
                ),
                "reversal",
                [argument_map.reasoning_beats[-1].label] if argument_map.reasoning_beats else [],
                closing_refs,
            ),
            (
                "host_b",
                self._host_b_close(argument_map.closing_payoff, argument_map.unresolved_tension),
                "closing_question",
                [beat.label for beat in argument_map.reasoning_beats[-2:]],
                closing_refs,
            ),
        ]

        for speaker, raw_text, debate_move, beat_refs, refs in [
            *opening_turns,
            *middle_turns,
            *closing_turns,
        ]:
            text = " ".join(raw_text.split())
            normalized = normalize_turn_text(text)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            if not refs:
                refs = self._fallback_source_refs(verified_research)
            turns.append(
                self._turn_from_text(
                    turn_id,
                    speaker,
                    text,
                    refs,
                    debate_move=debate_move,
                    argument_beat_refs=beat_refs,
                )
            )
            turn_id += 1

        if outline.segments and len(turns) < 8:
            turns = self._ensure_outline_coverage(turns, outline, verified_research)

        return ScriptDocument(
            title=request.topic,
            outline=outline,
            turns=turns,
            estimated_minutes_total=estimate_script_minutes(turns),
            warnings=list(verified_research.warnings),
        )

    def _ensure_outline_coverage(
        self,
        turns: list[ScriptTurn],
        outline: EpisodeOutline,
        verified_research: VerifiedResearch,
    ) -> list[ScriptTurn]:
        enriched = [turn.model_copy(deep=True) for turn in turns]
        covered = " ".join(turn.text.lower() for turn in enriched)
        for segment in outline.segments[1:-1]:
            probe = segment.name.lower().split()[0]
            if probe and probe in covered:
                continue
            refs = self._refs_for_outline_segment(segment, verified_research)
            speaker = "host_a" if len(enriched) % 2 == 0 else "host_b"
            sentence = (
                f"The pressure point in {segment.name.lower()} is this: {segment.summary}"
                if speaker == "host_a"
                else f"What makes {segment.name.lower()} decisive is this: {segment.summary}"
            )
            enriched.insert(
                max(len(enriched) - 2, 1),
                self._turn_from_text(0, speaker, sentence, refs),
            )
        return self._reindex(enriched)

    def _segment_materials(
        self,
        segment: OutlineSegment,
        segment_claims: list[EvidenceClaim],
        verified_research: VerifiedResearch,
    ) -> list[str]:
        candidates = [segment.summary]
        for claim in segment_claims:
            candidates.append(claim.claim_text)
            synthesis = verified_research.subtopic_syntheses.get(claim.subtopic, "")
            candidates.extend(self._sentences(synthesis)[:2])
        materials: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            for sentence in self._sentences(candidate):
                normalized = normalize_turn_text(sentence)
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    materials.append(sentence)
                if len(materials) >= 4:
                    return materials
        return materials or [segment.summary]

    @staticmethod
    def _sentences(text: str) -> list[str]:
        parts = [item.strip() for item in re.split(r"(?<=[.!?])\s+", text) if item.strip()]
        results: list[str] = []
        for part in parts:
            cleaned = " ".join(part.split())
            if len(cleaned) < 40:
                continue
            lowered = cleaned.lower()
            if any(
                marker in lowered
                for marker in ("mw-parser-output", "navbox", "hatnote", "display:inline", "v t e")
            ):
                continue
            if "{" in cleaned or "}" in cleaned or cleaned.count("|") >= 3:
                continue
            if len(cleaned) > 260:
                cleaned = " ".join(cleaned.split()[:38]).rstrip(",") + "."
            results.append(cleaned.rstrip(".") + ".")
        return results or ([text.strip()] if text.strip() else [])

    @staticmethod
    def _host_a_hook(opening_hook: str, central_question: str) -> str:
        return (
            f"{opening_hook.rstrip('.')} The question on trial is this: "
            f"{central_question.rstrip('?')}?"
        )

    @staticmethod
    def _host_b_thesis(core_thesis: str, stakes: str) -> str:
        return (
            f"{core_thesis.rstrip('.')} The reason that matters is not cosmetic. "
            f"{stakes.rstrip('.')}."
        )

    @staticmethod
    def _host_a_challenge(beat, index: int) -> str:
        opener = "But here is the problem." if index == 1 else "That still does not settle it."
        return (
            f"{opener} {beat.challenge.rstrip('?')}. "
            f"If {beat.evidence.rstrip('.')}, why believe the bigger claim?"
        )

    @staticmethod
    def _host_b_rebuttal(beat, argument_map: EpisodeArgumentMap, index: int) -> str:
        bridge = (
            "Because the mechanism is hiding in plain sight."
            if index == 1
            else "The answer gets harder, not softer."
        )
        counter = argument_map.counter_thesis.rstrip(".")
        return (
            f"{bridge} {beat.evidence.rstrip('.')} {beat.implication.rstrip('.')} "
            f"That is where the easy reading fails: {counter}."
        )

    @staticmethod
    def _host_a_reversal(misconception_or_reversal: str, unresolved_tension: str) -> str:
        return (
            f"{misconception_or_reversal.rstrip('.')} "
            "And that opens the harder part: "
            f"{unresolved_tension.rstrip('.')}."
        )

    @staticmethod
    def _host_a_stakes(stakes: str) -> str:
        return f"That is not just a classification spat. {stakes.rstrip('.')}."

    @staticmethod
    def _host_b_viewpoint(attribution_text: str, viewpoint_text: str) -> str:
        return (
            f"We should keep one interpretation explicitly labeled. "
            f"{attribution_text.rstrip('.')} {viewpoint_text.rstrip('.')}."
        )

    @staticmethod
    def _host_a_viewpoint_challenge(attribution_text: str, viewpoint_text: str) -> str:
        return (
            f"That perspective matters, but it stays a speaker's opinion: "
            f"{attribution_text.rstrip('.')} {viewpoint_text.rstrip('.')}."
        )

    @staticmethod
    def _host_b_close(closing_payoff: str, unresolved_tension: str) -> str:
        return (
            f"{closing_payoff.rstrip('.')} The verdict holds for now, but the open question is "
            f"whether {unresolved_tension.rstrip('.').lower()}?"
        )

    @classmethod
    def _claim_bridge_sentence(cls, claim: EvidenceClaim) -> str:
        return (
            f"But the next piece of evidence raises the stakes: {claim.claim_text.rstrip('.')}. "
            "That is not background color; it changes the verdict."
        )

    @staticmethod
    def _turn_from_text(
        turn_id: int,
        speaker: str,
        text: str,
        source_refs: list[str],
        *,
        debate_move: str = "thesis",
        argument_beat_refs: list[str] | None = None,
    ) -> ScriptTurn:
        pause_before = 130 if speaker == "host_a" else 90
        pause_after = 220 if speaker == "host_a" else 300
        return ScriptTurn(
            turn_id=turn_id,
            speaker=speaker,
            role="challenger" if speaker == "host_a" else "litigator",
            emotion=ScriptWriter._default_emotion(speaker, max(turn_id, 1)),
            pause_before_ms=pause_before,
            pause_after_ms=pause_after,
            speaking_rate=1.0,
            text=" ".join(text.split()),
            estimated_seconds=estimate_turn_seconds(
                " ".join(text.split()),
                speaking_rate=1.0,
                pause_before_ms=pause_before,
                pause_after_ms=pause_after,
            ),
            debate_move=ScriptWriter._resolve_debate_move(debate_move, turn_id, speaker),
            argument_beat_refs=list(dict.fromkeys(argument_beat_refs or []))[:2],
            source_refs=list(dict.fromkeys(source_refs))[:3],
        )

    @staticmethod
    def _fallback_source_refs(verified_research: VerifiedResearch) -> list[str]:
        refs: list[str] = []
        for claim in verified_research.claims:
            for source_id in claim.supporting_source_ids:
                if source_id not in refs:
                    refs.append(source_id)
        return refs[:3] or ["src_missing"]

    @staticmethod
    def _refs_for_claims(
        beats: list,
        claim_lookup: dict[str, EvidenceClaim],
    ) -> list[str]:
        refs: list[str] = []
        for beat in beats:
            for claim_id in beat.claim_refs:
                claim = claim_lookup.get(claim_id)
                if claim is None:
                    continue
                for source_id in claim.supporting_source_ids:
                    if source_id not in refs:
                        refs.append(source_id)
        return refs[:3]

    @classmethod
    def _refs_for_beat(
        cls,
        beat,
        claim_lookup: dict[str, EvidenceClaim],
    ) -> list[str]:
        refs = cls._refs_for_claims([beat], claim_lookup)
        return refs or ["src_missing"]

    @staticmethod
    def _source_groups_for_refs(refs: list[str]) -> list[list[str]]:
        deduped = list(dict.fromkeys(refs))[:3] or ["src_missing"]
        if len(deduped) == 1:
            return [deduped, deduped]
        if len(deduped) == 2:
            return [[deduped[0]], [deduped[1], deduped[0]]]
        return [[deduped[0], deduped[1]], [deduped[1], deduped[2]]]

    @staticmethod
    def _combine_refs(primary: list[str], secondary: list[str]) -> list[str]:
        combined = list(dict.fromkeys(primary + secondary))
        return combined[:3] or ["src_missing"]

    @staticmethod
    def _refs_for_claim_text(
        text: str,
        claim_lookup: dict[str, EvidenceClaim],
    ) -> list[str]:
        normalized_text = normalize_turn_text(text)
        refs: list[str] = []
        for claim in claim_lookup.values():
            claim_text = normalize_turn_text(claim.claim_text)
            if claim_text and (
                claim_text in normalized_text
                or normalized_text in claim_text
                or any(token in claim_text for token in normalized_text.split()[:6])
            ):
                for source_id in claim.supporting_source_ids:
                    if source_id not in refs:
                        refs.append(source_id)
        return refs[:3]

    def _refs_for_outline_segment(
        self,
        segment: OutlineSegment,
        verified_research: VerifiedResearch,
    ) -> list[str]:
        claim_lookup = {claim.claim_id: claim for claim in verified_research.claims}
        refs: list[str] = []
        for claim_id in segment.claim_refs:
            claim = claim_lookup.get(claim_id)
            if claim is None:
                continue
            for source_id in claim.supporting_source_ids:
                if source_id not in refs:
                    refs.append(source_id)
        return refs[:3] or self._fallback_source_refs(verified_research)

    def _model_name(self, mode: str) -> str | None:
        if self.text_provider is None:
            return None
        resolver = getattr(self.text_provider, "_resolve_model_name", None)
        if callable(resolver):
            return str(resolver(mode))
        return None

    @staticmethod
    def _turn_is_usable(turn: ScriptTurn) -> bool:
        if artifact_turn_count([turn]) != 0:
            return False
        normalized = normalize_turn_text(turn.text)
        banned_markers = (
            "the funny part",
            "cheat code",
            "real joke",
            "plot twist",
            "that is wild",
            "sounds almost ridiculous",
        )
        return not any(marker in normalized for marker in banned_markers)

    @staticmethod
    def _default_emotion(speaker: str, turn_id: int) -> str:
        if speaker == "host_a":
            options = ("probing", "incisive", "challenging", "urgent")
        else:
            options = ("authoritative", "grounded", "measured", "surgical")
        return options[(turn_id - 1) % len(options)]

    @staticmethod
    def _resolve_debate_move(
        candidate: str | None,
        turn_id: int,
        speaker: str,
    ) -> str:
        allowed = {
            "hook",
            "thesis",
            "challenge",
            "rebuttal",
            "reversal",
            "stakes",
            "synthesis",
            "closing_question",
        }
        normalized = str(candidate or "").strip().lower()
        if normalized in allowed:
            return normalized
        if turn_id == 1:
            return "hook"
        if turn_id == 2 and speaker == "host_b":
            return "thesis"
        if speaker == "host_a":
            return "challenge"
        return "rebuttal"

    @staticmethod
    def _resolve_argument_beat_refs(
        candidate_refs: list[str],
        source_refs: list[str],
        turn_id: int,
        argument_map: EpisodeArgumentMap,
    ) -> list[str]:
        del source_refs
        provided = [ref for ref in dict.fromkeys(candidate_refs) if str(ref).strip()]
        if provided:
            return provided[:2]
        if not argument_map.reasoning_beats:
            return []
        beat = argument_map.reasoning_beats[
            min(max(turn_id - 2, 0) // 2, len(argument_map.reasoning_beats) - 1)
        ]
        return [beat.label]

    @staticmethod
    def _reindex(turns: list[ScriptTurn]) -> list[ScriptTurn]:
        reindexed: list[ScriptTurn] = []
        for index, turn in enumerate(turns, start=1):
            updated = turn.model_copy(deep=True)
            updated.turn_id = index
            updated.estimated_seconds = estimate_turn_seconds(
                updated.text,
                speaking_rate=updated.speaking_rate,
                pause_before_ms=updated.pause_before_ms,
                pause_after_ms=updated.pause_after_ms,
            )
            reindexed.append(updated)
        return reindexed


def render_script_markdown(script: ScriptDocument) -> str:
    lines = [
        f"# {script.title}",
        "",
        f"Estimated minutes: {script.estimated_minutes_total:.2f}",
        "",
    ]
    for turn in script.turns:
        refs = ", ".join(turn.source_refs)
        lines.append(f"**{turn.speaker}**: {turn.text}")
        lines.append(f"_refs: {refs or 'none'}_")
        lines.append("")
    return "\n".join(lines).strip() + "\n"
