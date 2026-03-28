from __future__ import annotations

from app.schemas.research import ResearchPlan, SourceDocument, VerifiedResearch
from app.schemas.script import EpisodeArgumentMap, EpisodeOutline, ScriptDocument, ScriptTurn


def compact_plan(plan: ResearchPlan) -> str:
    subtopics = "\n".join(
        f"- {subtopic.name}: {' | '.join(subtopic.core_questions[:2])}"
        for subtopic in plan.subtopics
    )
    queries = "\n".join(
        f"- {group.intent}: {', '.join(group.queries[:2])}"
        f" | families={','.join(group.source_families)}"
        for group in plan.query_sets[:7]
    )
    return (
        f"topic={plan.topic_normalized}\n"
        f"freshness_policy={plan.freshness_policy}\n"
        f"topic_feasibility={plan.topic_feasibility}\n"
        f"novelty_hook={plan.novelty_hook}\n"
        f"supportive_case={plan.supportive_case}\n"
        f"critical_case={plan.critical_case}\n"
        f"agreement_points={' | '.join(plan.agreement_points[:2]) or 'none'}\n"
        f"disagreement_points={' | '.join(plan.disagreement_points[:2]) or 'none'}\n"
        f"source_targets={plan.source_targets}\n"
        f"source_family_targets={plan.source_family_targets}\n"
        f"subtopics:\n{subtopics}\n"
        f"query_sets:\n{queries}"
    )


def compact_sources(sources: list[SourceDocument], *, max_sources: int = 6) -> str:
    ranked = sorted(
        sources,
        key=lambda source: (
            source.reliability_tier == "A",
            source.platform == "wikipedia",
            source.quality_score,
            len(source.transcript_segments),
        ),
        reverse=True,
    )[:max_sources]
    lines: list[str] = []
    for source in ranked:
        excerpt = source.transcript_segments[:2]
        if not excerpt and source.cleaned_text:
            excerpt = _split_excerpt(source.cleaned_text)
        lines.append(
            "\n".join(
                [
                    f"- source_id={source.source_id}",
                    f"  platform={source.platform}",
                    f"  source_family={source.source_family}",
                    f"  reliability_tier={source.reliability_tier}",
                    f"  content_type={source.content_type}",
                    f"  title={source.title}",
                    f"  attribution={source.attribution_text or 'none'}",
                    f"  quality_score={round(source.quality_score, 2)}",
                    f"  summary={source.summary[:220]}",
                    f"  excerpt={' '.join(excerpt[:2])[:260]}",
                ]
            )
        )
    return "\n".join(lines)


def compact_verified_research(verified: VerifiedResearch) -> str:
    return compact_verified_research_for_script(verified)


def compact_verified_research_for_script(verified: VerifiedResearch, *, max_claims: int = 5) -> str:
    claim_lines = "\n".join(
        f"- {claim.claim_id} | {claim.subtopic} | {claim.status} | "
        f"sources={','.join(claim.supporting_source_ids[:3])} | {claim.claim_text}"
        for claim in verified.claims[:max_claims]
    )
    viewpoint_lines = "\n".join(
        f"- {card.viewpoint_id} | {card.subtopic} | {card.signal_strength} | "
        f"{card.attribution_text}: {card.viewpoint_text[:180]}"
        for card in verified.viewpoint_cards[:max_claims]
    )
    warnings = "; ".join(verified.warnings[:3])
    dossier = verified.dossier
    dossier_lines = ""
    if dossier is not None:
        agreement_summary = " | ".join(item.statement for item in dossier.agreement_points[:2])
        dossier_lines = (
            f"\ncoverage={dossier.coverage_report.model_dump(mode='json')}\n"
            f"agreement_points={agreement_summary}\n"
            f"debate_angles={' | '.join(angle.angle for angle in dossier.debate_angles[:3])}\n"
            f"contradictions={' | '.join(item.statement for item in dossier.contradictions[:2])}"
        )
    return (
        f"warnings={warnings or 'none'}\nclaims:\n{claim_lines}\n"
        f"viewpoints:\n{viewpoint_lines or 'none'}{dossier_lines}"
    )


def compact_verified_research_for_framing(
    verified: VerifiedResearch, *, max_claims: int = 4
) -> str:
    supported = [claim for claim in verified.claims if claim.status != "unsupported"][:max_claims]
    claim_lines = "\n".join(
        f"- {claim.claim_id} | {claim.subtopic} | {claim.status} | "
        f"{claim.claim_text[:200]} | support={claim.support_reason[:70]}"
        for claim in supported
    )
    syntheses = "\n".join(
        f"- {subtopic}: {summary[:180]}"
        for subtopic, summary in list(verified.subtopic_syntheses.items())[: max_claims + 1]
    )
    viewpoints = "\n".join(
        f"- {item.attribution_text}: {item.viewpoint_text[:180]}"
        for item in verified.viewpoint_cards[:max_claims]
    )
    dossier = ""
    if verified.dossier is not None:
        agreement_lines = "\n".join(
            f"- {item.statement[:180]}" for item in verified.dossier.agreement_points[:3]
        )
        dossier = (
            "\nagreement_points:\n" + agreement_lines + "\n"
            "\ndebate_angles:\n"
            + "\n".join(f"- {item.angle[:180]}" for item in verified.dossier.debate_angles[:4])
            + "\ncontradictions:\n"
            + "\n".join(f"- {item.statement[:180]}" for item in verified.dossier.contradictions[:3])
        )
    return (
        f"claims:\n{claim_lines}\nviewpoints:\n{viewpoints or 'none'}\n"
        f"subtopic_notes:\n{syntheses}{dossier}"
    )


def compact_outline(outline: EpisodeOutline) -> str:
    segments = "\n".join(
        f"- {segment.name} | {segment.estimated_minutes}m | "
        f"claims={','.join(segment.claim_refs[:3])} | {segment.summary}"
        for segment in outline.segments
    )
    return (
        f"hook={outline.hook}\n"
        f"surprise_moment={outline.surprise_moment}\n"
        f"wrap_up={outline.wrap_up}\n"
        f"segments:\n{segments}"
    )


def compact_argument_map(argument_map: EpisodeArgumentMap) -> str:
    beats = "\n".join(
        f"- {beat.label} | {beat.subtopic} | claims={','.join(beat.claim_refs[:3])} | "
        f"evidence={beat.evidence[:140]} | challenge={beat.challenge[:120]} | "
        f"implication={beat.implication[:120]}"
        for beat in argument_map.reasoning_beats
    )
    return (
        f"central_question={argument_map.central_question}\n"
        f"opening_hook={argument_map.opening_hook}\n"
        f"stakes={argument_map.stakes}\n"
        f"core_thesis={argument_map.core_thesis}\n"
        f"counter_thesis={argument_map.counter_thesis}\n"
        f"misconception_or_reversal={argument_map.misconception_or_reversal}\n"
        f"unresolved_tension={argument_map.unresolved_tension}\n"
        f"closing_payoff={argument_map.closing_payoff}\n"
        f"reasoning_beats:\n{beats}"
    )


def compact_script(script: ScriptDocument, *, max_turns: int = 18) -> str:
    turns = "\n".join(
        f"- turn={turn.turn_id} speaker={turn.speaker} move={turn.debate_move} "
        f"beat_refs={','.join(turn.argument_beat_refs[:2]) or 'none'} "
        f"refs={','.join(turn.source_refs[:3])} text={turn.text[:220]}"
        for turn in script.turns[:max_turns]
    )
    return (
        f"title={script.title}\n"
        f"estimated_minutes={script.estimated_minutes_total}\n"
        f"warnings={'; '.join(script.warnings[:4])}\n"
        f"turns:\n{turns}"
    )


def script_excerpt(turns: list[ScriptTurn], *, limit: int) -> str:
    selected = turns[:limit]
    return "\n".join(f"- {turn.speaker}: {turn.text}" for turn in selected)


def compact_retry_feedback(messages: list[str], *, max_items: int = 5) -> str:
    if not messages:
        return "none"
    return "\n".join(f"- {message}" for message in messages[:max_items])


def _split_excerpt(text: str) -> list[str]:
    sentences = [item.strip() for item in text.replace("\n", " ").split(".") if item.strip()]
    return [sentence.rstrip(".") + "." for sentence in sentences[:2]]
