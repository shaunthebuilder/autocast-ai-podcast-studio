from __future__ import annotations

import re
from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.prompts import load_prompt
from app.schemas.audio import AudioSegment
from app.schemas.diagnostics import StageGenerationDiagnostic
from app.schemas.request import PodcastRequest
from app.schemas.script import ScriptDocument, ScriptTurn
from app.services.llm.base import TextProvider
from app.services.llm.prompt_compaction import compact_script
from app.services.script.analysis import closing_payoff_present, opening_hook_present
from app.services.script.duration import estimate_script_minutes, estimate_turn_seconds


class DialogueTurnPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: int
    speaker: Literal["host_a", "host_b"]
    text: str
    emotion: str | None = None


class DialoguePolishPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turns: list[DialogueTurnPayload]


class DialogueEditor:
    def __init__(self, text_provider: TextProvider | None, fixture_mode: bool) -> None:
        self.text_provider = text_provider
        self.fixture_mode = fixture_mode

    def polish(self, request: PodcastRequest, script: ScriptDocument) -> ScriptDocument:
        polished, _ = self.polish_with_diagnostic(request, script)
        return polished

    def polish_with_diagnostic(
        self, request: PodcastRequest, script: ScriptDocument
    ) -> tuple[ScriptDocument, StageGenerationDiagnostic]:
        fallback_error: str | None = None
        if not self.fixture_mode and self.text_provider is not None:
            prompt = load_prompt("dialogue_editor.md").format(
                topic=request.topic,
                target_length=request.target_length_min,
                script=compact_script(script),
            )
            try:
                payload = self.text_provider.generate_structured(
                    prompt,
                    mode=request.mode,
                    temperature=0.6,
                    response_model=DialoguePolishPayload,
                    max_tokens=1600,
                )
                return (
                    self._script_from_payload(script, payload),
                    StageGenerationDiagnostic(
                        stage="dialogue_polish",
                        source="model",
                        provider=getattr(self.text_provider, "provider_name", "unknown"),
                        model_name=self._model_name(request.mode),
                        prompt_characters=len(prompt),
                        prompt_lines=prompt.count("\n") + 1,
                        input_summary={"turns": len(script.turns)},
                        notes="Structured dialogue polish output accepted.",
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                fallback_error = str(exc)
        return (
            self._deterministic_polish(request, script),
            StageGenerationDiagnostic(
                stage="dialogue_polish",
                source="fallback",
                provider="deterministic_dialogue_editor",
                model_name=self._model_name(request.mode),
                error_message=fallback_error,
                input_summary={"turns": len(script.turns)},
                notes="Fallback dialogue polish normalized turn pacing and punctuation.",
            ),
        )

    def _script_from_payload(
        self, original: ScriptDocument, payload: DialoguePolishPayload
    ) -> ScriptDocument:
        indexed_payload = {turn.turn_id: turn for turn in payload.turns}
        if not indexed_payload:
            raise ValueError("Dialogue polish returned no turns.")
        polished_turns: list[ScriptTurn] = []
        matched_turns = 0
        for original_turn in original.turns:
            item = indexed_payload.get(original_turn.turn_id)
            updated = original_turn.model_copy(deep=True)
            if item is not None and item.speaker == original_turn.speaker:
                text = " ".join(item.text.split())
                if text:
                    updated.text = text
                    if item.emotion:
                        updated.emotion = item.emotion
                    matched_turns += 1
            updated.estimated_seconds = estimate_turn_seconds(
                updated.text,
                speaking_rate=updated.speaking_rate,
                pause_before_ms=updated.pause_before_ms,
                pause_after_ms=updated.pause_after_ms,
            )
            polished_turns.append(updated)
        if matched_turns == 0:
            raise ValueError("Dialogue polish returned no usable turn rewrites.")
        polished = original.model_copy(deep=True)
        polished.turns = polished_turns
        polished.estimated_minutes_total = estimate_script_minutes(polished.turns)
        if not opening_hook_present(polished.turns):
            polished.turns[0].text = original.turns[0].text
            polished.turns[0].estimated_seconds = estimate_turn_seconds(
                polished.turns[0].text,
                speaking_rate=polished.turns[0].speaking_rate,
                pause_before_ms=polished.turns[0].pause_before_ms,
                pause_after_ms=polished.turns[0].pause_after_ms,
            )
        if not closing_payoff_present(polished.turns):
            polished.turns[-1].text = original.turns[-1].text
            polished.turns[-1].estimated_seconds = estimate_turn_seconds(
                polished.turns[-1].text,
                speaking_rate=polished.turns[-1].speaking_rate,
                pause_before_ms=polished.turns[-1].pause_before_ms,
                pause_after_ms=polished.turns[-1].pause_after_ms,
            )
        polished.estimated_minutes_total = estimate_script_minutes(polished.turns)
        polished = self._apply_structural_delivery(polished)
        if original.estimated_minutes_total >= 5.0 and polished.estimated_minutes_total < 5.0:
            polished = self._restore_runtime_floor(original, polished, minimum_minutes=5.0)
        return polished

    def tighten_to_cap(
        self, request: PodcastRequest, script: ScriptDocument, max_minutes: float
    ) -> ScriptDocument:
        edited = self._deterministic_polish(request, script)
        while edited.estimated_minutes_total > max_minutes:
            longest_turn = max(edited.turns, key=lambda turn: turn.estimated_seconds)
            target_words = max(16, int(len(longest_turn.text.split()) * 0.82))
            longest_turn.text = self._trim_turn_text(longest_turn.text, target_words)
            longest_turn.estimated_seconds = estimate_turn_seconds(
                longest_turn.text,
                speaking_rate=longest_turn.speaking_rate,
                pause_before_ms=longest_turn.pause_before_ms,
                pause_after_ms=longest_turn.pause_after_ms,
            )
            edited.estimated_minutes_total = estimate_script_minutes(edited.turns)
        return edited

    def tighten_to_actual_duration(
        self,
        request: PodcastRequest,
        script: ScriptDocument,
        segments: list[AudioSegment],
        *,
        max_minutes: float,
    ) -> ScriptDocument:
        total_pause_seconds = sum(
            (turn.pause_before_ms + turn.pause_after_ms) / 1000.0 for turn in script.turns
        )
        segment_lookup = {segment.turn_id: segment for segment in segments}
        actual_speech_seconds = sum(
            segment_lookup.get(
                turn.turn_id,
                AudioSegment(
                    segment_id="",
                    turn_id=turn.turn_id,
                    speaker=turn.speaker,
                    voice_id="",
                    wav_path="",
                    duration_seconds=max(turn.estimated_seconds, 0.0),
                    cache_key="",
                ),
            ).duration_seconds
            for turn in script.turns
        )
        total_words = sum(max(len(turn.text.split()), 1) for turn in script.turns)
        if actual_speech_seconds <= 0 or total_words <= 0:
            return self.tighten_to_cap(request, script, max_minutes)

        cap_seconds = max_minutes * 60.0
        target_speech_seconds = max(cap_seconds - total_pause_seconds - 4.0, 60.0)
        if actual_speech_seconds <= target_speech_seconds:
            return script

        seconds_per_word = actual_speech_seconds / total_words
        target_words = max(int(target_speech_seconds / seconds_per_word) - 6, 140)
        words_to_remove = max(total_words - target_words, 0)
        tightened = script.model_copy(deep=True)
        protected_turns = {tightened.turns[0].turn_id, tightened.turns[-1].turn_id}
        candidates = sorted(
            tightened.turns,
            key=lambda turn: (
                segment_lookup.get(turn.turn_id).duration_seconds
                if turn.turn_id in segment_lookup
                else turn.estimated_seconds,
                len(turn.text.split()),
            ),
            reverse=True,
        )
        for turn in candidates:
            if words_to_remove <= 0:
                break
            minimum_words = 22 if turn.turn_id in protected_turns else 16
            current_words = len(turn.text.split())
            reducible = max(current_words - minimum_words, 0)
            if reducible <= 0:
                continue
            remove_now = min(reducible, max(8, int(current_words * 0.18)), words_to_remove)
            target_turn_words = current_words - remove_now
            turn.text = self._trim_turn_text(turn.text, target_turn_words)
            turn.estimated_seconds = estimate_turn_seconds(
                turn.text,
                speaking_rate=turn.speaking_rate,
                pause_before_ms=turn.pause_before_ms,
                pause_after_ms=turn.pause_after_ms,
            )
            words_to_remove -= max(current_words - len(turn.text.split()), 0)
        tightened.estimated_minutes_total = estimate_script_minutes(tightened.turns)
        return tightened

    def _deterministic_polish(
        self, request: PodcastRequest, script: ScriptDocument
    ) -> ScriptDocument:
        del request
        polished = deepcopy(script)
        for index, turn in enumerate(polished.turns):
            turn.text = " ".join(turn.text.split())
            if turn.speaker == "host_a":
                emotions = ("probing", "incisive", "challenging", "urgent")
            else:
                emotions = ("authoritative", "grounded", "measured", "surgical")
            turn.emotion = emotions[index % len(emotions)]
            if index % 6 == 0:
                turn.pause_before_ms += 40
            turn.estimated_seconds = estimate_turn_seconds(
                turn.text,
                speaking_rate=turn.speaking_rate,
                pause_before_ms=turn.pause_before_ms,
                pause_after_ms=turn.pause_after_ms,
            )
        polished.estimated_minutes_total = estimate_script_minutes(polished.turns)
        return self._apply_structural_delivery(polished)

    @staticmethod
    def _apply_structural_delivery(script: ScriptDocument) -> ScriptDocument:
        overlap_budget = 2
        applied_overlap = 0
        for index, turn in enumerate(script.turns):
            if turn.debate_move in {"hook", "challenge", "reversal"} and turn.speaker == "host_a":
                turn.emotion = "incisive" if turn.debate_move != "reversal" else "urgent"
            elif turn.debate_move in {"thesis", "rebuttal", "synthesis", "closing_question"}:
                turn.emotion = "authoritative" if turn.speaker == "host_b" else "measured"
            elif turn.debate_move == "stakes":
                turn.emotion = "urgent" if turn.speaker == "host_a" else "grounded"
            turn.overlap_with_previous_ms = 0
            if index == 0:
                continue
            prev_turn = script.turns[index - 1]
            if (
                applied_overlap < overlap_budget
                and turn.debate_move in {"challenge", "rebuttal"}
                and prev_turn.debate_move in {"challenge", "rebuttal", "thesis"}
                and turn.speaker != prev_turn.speaker
            ):
                turn.overlap_with_previous_ms = 180 if turn.speaker == "host_a" else 120
                applied_overlap += 1
        script.estimated_minutes_total = estimate_script_minutes(script.turns)
        return script

    @staticmethod
    def _restore_runtime_floor(
        original: ScriptDocument,
        polished: ScriptDocument,
        *,
        minimum_minutes: float,
    ) -> ScriptDocument:
        repaired = polished.model_copy(deep=True)
        original_by_id = {turn.turn_id: turn for turn in original.turns}
        candidates = sorted(
            (
                turn.turn_id,
                original_by_id[turn.turn_id].estimated_seconds - turn.estimated_seconds,
            )
            for turn in repaired.turns
            if turn.turn_id in original_by_id
            and original_by_id[turn.turn_id].text != turn.text
            and original_by_id[turn.turn_id].estimated_seconds > turn.estimated_seconds
        )
        for turn_id, _ in reversed(candidates):
            if repaired.estimated_minutes_total >= minimum_minutes:
                break
            replacement = original_by_id[turn_id]
            target = next(turn for turn in repaired.turns if turn.turn_id == turn_id)
            target.text = replacement.text
            target.emotion = replacement.emotion
            target.estimated_seconds = replacement.estimated_seconds
            repaired.estimated_minutes_total = estimate_script_minutes(repaired.turns)
        return repaired

    @staticmethod
    def _trim_turn_text(text: str, target_words: int) -> str:
        words = text.split()
        if len(words) <= target_words:
            return " ".join(words)
        sentences = [item.strip() for item in re.split(r"(?<=[.!?])\s+", text) if item.strip()]
        kept: list[str] = []
        total = 0
        for sentence in sentences:
            sentence_words = sentence.split()
            if not kept:
                kept.append(sentence)
                total += len(sentence_words)
                continue
            if total + len(sentence_words) > target_words:
                break
            kept.append(sentence)
            total += len(sentence_words)
        if kept:
            candidate_words = " ".join(kept).split()
            if len(candidate_words) >= max(12, target_words - 4):
                return " ".join(candidate_words[:target_words]).rstrip(",;:") + "."
        trimmed = " ".join(words[:target_words]).rstrip(",;:")
        if trimmed.endswith(("?", "!")):
            return trimmed
        return trimmed + "."

    def _model_name(self, mode: str) -> str | None:
        if self.text_provider is None:
            return None
        resolver = getattr(self.text_provider, "_resolve_model_name", None)
        if callable(resolver):
            return str(resolver(mode))
        return None
