from __future__ import annotations

import re
from collections import Counter

from app.schemas.script import ScriptDocument, ScriptTurn

_GENERIC_FILLERS = {
    "okay but why does that matter for the rest of us",
    "that sounds small but it changed a lot right",
    "so the real story is not just the obvious headline",
    "wait so",
}
_GENERIC_ANALOGIES = (
    "cheat code",
    "plot twist",
    "the funny part",
    "real joke",
    "that is wild",
    "that is crazy",
    "sounds almost ridiculous",
    "cute historical footnote",
)
_HOOK_MARKERS = (
    "most people",
    "put on trial",
    "the question i want",
    "the harder question",
    "what if",
    "why did",
    "the problem is",
    "the case against",
)
_PAYOFF_MARKERS = (
    "the payoff",
    "the point is",
    "that leaves",
    "still matters",
    "that is why",
    "the verdict",
)
_AFTERTASTE_MARKERS = (
    "open tension",
    "the argument is not settled",
    "what stays with you",
    "the harder question",
    "still unresolved",
    "lingers",
    "lingering tension",
    "leaves the listener",
)
_ARTIFACT_MARKERS = (
    "mw parser output",
    "navbox",
    "hatnote",
    "hlist",
    "display inline",
    "font style",
    "body skin",
    "v t e",
)
_CHALLENGE_MARKERS = (
    "but here is the problem",
    "that still does not settle it",
    "why should anyone accept",
    "is that the root cause",
    "the case against",
    "the weak point",
    "the problem is",
    "if that is true",
)
_REBUTTAL_MARKERS = (
    "because the mechanism",
    "the answer gets harder",
    "the reason that matters",
    "that is where",
    "the easy reading fails",
    "in practice",
    "the mechanism is",
)
_STAKES_MARKERS = (
    "this matters because",
    "stakes change",
    "power",
    "risk",
    "advantage",
    "cost",
    "decisive",
    "stakes",
    "changed how",
)
_NOVELTY_MARKERS = (
    "misconception",
    "reversal",
    "counterintuitive",
    "the obvious reading",
    "not just",
    "hiding in plain sight",
    "tempting counterargument",
)
_SUMMARY_ONLY_PREFIXES = (
    "it is",
    "this is",
    "there was",
    "there were",
    "it was",
)
_STRUCTURAL_DEBATE_MOVES = {"challenge", "rebuttal", "reversal"}
_STRUCTURAL_CLOSING_MOVES = {"synthesis", "closing_question"}
_HOST_A_STRUCTURAL_MOVES = {"hook", "challenge", "reversal", "closing_question"}
_HOST_B_STRUCTURAL_MOVES = {"thesis", "rebuttal", "stakes", "synthesis", "closing_question"}


def normalize_turn_text(text: str) -> str:
    lowered = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return " ".join(lowered.split())


def repeated_turn_count(turns: list[ScriptTurn]) -> int:
    counts = Counter(normalize_turn_text(turn.text) for turn in turns if turn.text.strip())
    return sum(count - 1 for count in counts.values() if count > 1)


def unique_turn_ratio(turns: list[ScriptTurn]) -> float:
    if not turns:
        return 1.0
    unique = {normalize_turn_text(turn.text) for turn in turns if normalize_turn_text(turn.text)}
    return len(unique) / len(turns)


def repeated_source_ref_groups(turns: list[ScriptTurn]) -> int:
    groups = Counter(tuple(sorted(turn.source_refs)) for turn in turns if turn.source_refs)
    return max(groups.values(), default=0)


def generic_filler_turns(turns: list[ScriptTurn]) -> int:
    return sum(
        1
        for turn in turns
        if normalize_turn_text(turn.text) in _GENERIC_FILLERS
        or len(normalize_turn_text(turn.text).split()) < 6
    )


def generic_analogy_turns(turns: list[ScriptTurn]) -> int:
    return sum(
        1
        for turn in turns
        if any(marker in normalize_turn_text(turn.text) for marker in _GENERIC_ANALOGIES)
    )


def source_backed_turn_ratio(turns: list[ScriptTurn]) -> float:
    if not turns:
        return 1.0
    backed = sum(1 for turn in turns if turn.source_refs)
    return backed / len(turns)


def average_turn_words(turns: list[ScriptTurn]) -> float:
    if not turns:
        return 0.0
    return sum(len(normalize_turn_text(turn.text).split()) for turn in turns) / len(turns)


def artifact_turn_count(turns: list[ScriptTurn]) -> int:
    total = 0
    for turn in turns:
        normalized = normalize_turn_text(turn.text)
        if any(marker in normalized for marker in _ARTIFACT_MARKERS):
            total += 1
            continue
        if "{" in turn.text or "}" in turn.text or turn.text.count("|") >= 3:
            total += 1
    return total


def opening_hook_present(turns: list[ScriptTurn]) -> bool:
    if any(turn.debate_move == "hook" for turn in turns[:2]):
        return True
    opening = " ".join(normalize_turn_text(turn.text) for turn in turns[:2])
    return any(marker in opening for marker in _HOOK_MARKERS) or "?" in " ".join(
        turn.text for turn in turns[:2]
    )


def closing_payoff_present(turns: list[ScriptTurn]) -> bool:
    if any(turn.debate_move in _STRUCTURAL_CLOSING_MOVES for turn in turns[-2:]):
        return True
    closing = " ".join(normalize_turn_text(turn.text) for turn in turns[-2:])
    return any(marker in closing for marker in _PAYOFF_MARKERS)


def closing_aftertaste_present(turns: list[ScriptTurn]) -> bool:
    if any(turn.debate_move == "closing_question" for turn in turns[-2:]):
        return True
    closing = " ".join(normalize_turn_text(turn.text) for turn in turns[-2:])
    return any(marker in closing for marker in _AFTERTASTE_MARKERS) or "?" in " ".join(
        turn.text for turn in turns[-2:]
    )


def source_group_diversity(turns: list[ScriptTurn]) -> float:
    groups = [tuple(sorted(turn.source_refs)) for turn in turns if turn.source_refs]
    if not groups:
        return 0.0
    return len(set(groups)) / len(groups)


def debate_turn_count(turns: list[ScriptTurn]) -> int:
    structural = sum(1 for turn in turns if turn.debate_move in _STRUCTURAL_DEBATE_MOVES)
    lexical = sum(
        1
        for turn in turns
        if any(
            marker in normalize_turn_text(turn.text)
            for marker in (*_CHALLENGE_MARKERS, *_REBUTTAL_MARKERS)
        )
    )
    return max(structural, lexical)


def counterargument_present(turns: list[ScriptTurn]) -> bool:
    if any(turn.debate_move in {"challenge", "rebuttal", "reversal"} for turn in turns[1:5]):
        return True
    markers = ("counterargument", "but", "however", "tempting", "easy reading fails", "not settle")
    middle = " ".join(normalize_turn_text(turn.text) for turn in turns[1:-1] or turns)
    return any(marker in middle for marker in markers)


def stakes_present(turns: list[ScriptTurn]) -> bool:
    if any(turn.debate_move == "stakes" for turn in turns):
        return True
    text = " ".join(normalize_turn_text(turn.text) for turn in turns)
    return any(marker in text for marker in _STAKES_MARKERS)


def filler_question_turns(turns: list[ScriptTurn]) -> int:
    total = 0
    for turn in turns:
        normalized = normalize_turn_text(turn.text)
        if "?" not in turn.text:
            continue
        has_reasoning = any(
            marker in normalized
            for marker in (*_CHALLENGE_MARKERS, *_REBUTTAL_MARKERS, *_STAKES_MARKERS)
        )
        if len(normalized.split()) < 10 and not has_reasoning:
            total += 1
    return total


def summary_only_turns(turns: list[ScriptTurn]) -> int:
    total = 0
    for turn in turns:
        normalized = normalize_turn_text(turn.text)
        if any(
            marker in normalized
            for marker in (*_CHALLENGE_MARKERS, *_REBUTTAL_MARKERS, *_NOVELTY_MARKERS)
        ):
            continue
        if normalized.startswith(_SUMMARY_ONLY_PREFIXES) or (
            "because" not in normalized
            and "if" not in normalized
            and "but" not in normalized
            and "why" not in normalized
            and len(normalized.split()) <= 18
        ):
            total += 1
    return total


def novelty_density(turns: list[ScriptTurn]) -> float:
    if not turns:
        return 0.0
    novelty_turns = sum(
        1
        for turn in turns
        if any(marker in normalize_turn_text(turn.text) for marker in _NOVELTY_MARKERS)
    )
    return novelty_turns / len(turns)


def host_a_challenge_ratio(turns: list[ScriptTurn]) -> float:
    host_a_turns = [turn for turn in turns if turn.speaker == "host_a"]
    if not host_a_turns:
        return 0.0
    challenge = sum(
        1
        for turn in host_a_turns
        if turn.debate_move in _HOST_A_STRUCTURAL_MOVES
        or "?" in turn.text
        or any(marker in normalize_turn_text(turn.text) for marker in _CHALLENGE_MARKERS)
    )
    return challenge / len(host_a_turns)


def host_b_rebuttal_ratio(turns: list[ScriptTurn]) -> float:
    host_b_turns = [turn for turn in turns if turn.speaker == "host_b"]
    if not host_b_turns:
        return 0.0
    rebuttal = sum(
        1
        for turn in host_b_turns
        if turn.debate_move in _HOST_B_STRUCTURAL_MOVES
        or any(marker in normalize_turn_text(turn.text) for marker in _REBUTTAL_MARKERS)
        or (
            "because" in normalize_turn_text(turn.text)
            and len(normalize_turn_text(turn.text).split()) >= 20
        )
    )
    return rebuttal / len(host_b_turns)


def host_role_alignment_ok(turns: list[ScriptTurn]) -> bool:
    return host_a_challenge_ratio(turns) >= 0.4 and host_b_rebuttal_ratio(turns) >= 0.4


def challenge_rebuttal_pairs(turns: list[ScriptTurn]) -> int:
    pairs = 0
    for left, right in zip(turns, turns[1:], strict=False):
        if left.debate_move == "challenge" and right.debate_move == "rebuttal":
            pairs += 1
    if pairs:
        return pairs
    for left, right in zip(turns, turns[1:], strict=False):
        if left.speaker == "host_a" and right.speaker == "host_b":
            if "?" in left.text and (
                "because" in normalize_turn_text(right.text)
                or any(marker in normalize_turn_text(right.text) for marker in _REBUTTAL_MARKERS)
            ):
                pairs += 1
    return pairs


def reversal_present(turns: list[ScriptTurn]) -> bool:
    if any(turn.debate_move == "reversal" for turn in turns):
        return True
    return any(
        any(marker in normalize_turn_text(turn.text) for marker in _NOVELTY_MARKERS)
        for turn in turns
    )


def early_counterpressure_present(turns: list[ScriptTurn]) -> bool:
    opening_window = turns[:4]
    if any(turn.debate_move in {"challenge", "rebuttal"} for turn in opening_window[1:]):
        return True
    return any(
        "but" in normalize_turn_text(turn.text) or "however" in normalize_turn_text(turn.text)
        for turn in opening_window[1:]
    )


def argument_beat_coverage(turns: list[ScriptTurn]) -> float:
    beat_refs = {
        beat_ref for turn in turns for beat_ref in turn.argument_beat_refs if str(beat_ref).strip()
    }
    if not turns:
        return 0.0
    return round(len(beat_refs) / max(1, min(len(turns), 4)), 3)


def overlap_turn_count(turns: list[ScriptTurn]) -> int:
    return sum(1 for turn in turns if turn.overlap_with_previous_ms > 0)


def reasoning_chain_score(turns: list[ScriptTurn]) -> float:
    score = 0.0
    if opening_hook_present(turns):
        score += 1.0
    if early_counterpressure_present(turns):
        score += 1.0
    if counterargument_present(turns):
        score += 1.0
    if stakes_present(turns):
        score += 1.0
    if challenge_rebuttal_pairs(turns) >= 1:
        score += 1.0
    if reversal_present(turns):
        score += 1.0
    if closing_payoff_present(turns):
        score += 1.0
    if closing_aftertaste_present(turns):
        score += 1.0
    if host_role_alignment_ok(turns):
        score += 1.0
    if source_group_diversity(turns) >= 0.3:
        score += 1.0
    return round(score / 9.0, 3)


def script_quality_snapshot(script: ScriptDocument) -> dict[str, float | int | bool]:
    return {
        "repeated_turn_count": repeated_turn_count(script.turns),
        "unique_turn_ratio": round(unique_turn_ratio(script.turns), 3),
        "max_source_group_reuse": repeated_source_ref_groups(script.turns),
        "generic_filler_turns": generic_filler_turns(script.turns),
        "generic_analogy_turns": generic_analogy_turns(script.turns),
        "artifact_turn_count": artifact_turn_count(script.turns),
        "source_backed_turn_ratio": round(source_backed_turn_ratio(script.turns), 3),
        "average_turn_words": round(average_turn_words(script.turns), 2),
        "opening_hook_present": opening_hook_present(script.turns),
        "closing_payoff_present": closing_payoff_present(script.turns),
        "closing_aftertaste_present": closing_aftertaste_present(script.turns),
        "source_group_diversity": round(source_group_diversity(script.turns), 3),
        "debate_turn_count": debate_turn_count(script.turns),
        "challenge_rebuttal_pairs": challenge_rebuttal_pairs(script.turns),
        "counterargument_present": counterargument_present(script.turns),
        "early_counterpressure_present": early_counterpressure_present(script.turns),
        "stakes_present": stakes_present(script.turns),
        "filler_question_turns": filler_question_turns(script.turns),
        "summary_only_turns": summary_only_turns(script.turns),
        "novelty_density": round(novelty_density(script.turns), 3),
        "reversal_present": reversal_present(script.turns),
        "argument_beat_coverage": argument_beat_coverage(script.turns),
        "overlap_turn_count": overlap_turn_count(script.turns),
        "host_a_challenge_ratio": round(host_a_challenge_ratio(script.turns), 3),
        "host_b_rebuttal_ratio": round(host_b_rebuttal_ratio(script.turns), 3),
        "host_role_alignment_ok": host_role_alignment_ok(script.turns),
        "reasoning_chain_score": reasoning_chain_score(script.turns),
    }
