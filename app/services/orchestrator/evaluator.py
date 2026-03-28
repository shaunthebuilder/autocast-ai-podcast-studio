from __future__ import annotations

from collections import Counter

from app.core.settings import Settings
from app.schemas.evals import StageEvaluation
from app.schemas.research import ResearchPlan, SourceDocument, TopicClassification, VerifiedResearch
from app.schemas.research_quality import ResearchCoherenceReport
from app.schemas.script import EpisodeArgumentMap, ScriptDocument
from app.services.research.acceptance import (
    describe_shortfalls,
    identify_source_shortfalls,
    resolve_acceptance_thresholds,
    summarize_source_coverage,
)
from app.services.script.analysis import (
    argument_beat_coverage,
    artifact_turn_count,
    challenge_rebuttal_pairs,
    closing_aftertaste_present,
    closing_payoff_present,
    counterargument_present,
    debate_turn_count,
    early_counterpressure_present,
    filler_question_turns,
    generic_analogy_turns,
    generic_filler_turns,
    host_a_challenge_ratio,
    host_b_rebuttal_ratio,
    host_role_alignment_ok,
    opening_hook_present,
    overlap_turn_count,
    reasoning_chain_score,
    repeated_source_ref_groups,
    repeated_turn_count,
    reversal_present,
    source_backed_turn_ratio,
    source_group_diversity,
    stakes_present,
    summary_only_turns,
    unique_turn_ratio,
)


class OrchestratorEvaluator:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()

    def evaluate_plan(
        self,
        plan: ResearchPlan,
        classification: TopicClassification | None = None,
    ) -> StageEvaluation:
        score = 100
        missing: list[str] = []
        if not 4 <= len(plan.subtopics) <= 6:
            score -= 25
            missing.append("Expected 4 to 6 non-overlapping subtopics.")
        if not plan.novelty_hook:
            score -= 15
            missing.append("Novelty hook is missing.")
        if plan.topic_feasibility == "low":
            score -= 25
            missing.append("Topic feasibility is low inside the curated source universe.")
        required_lanes = {
            "background",
            "primary_official",
            "breaking_latest",
            "reputable_news",
            "expert_analysis",
            "commentary_opinion",
            "counter_position",
            "supportive_case",
            "agreement_consensus",
            "disagreement_faultlines",
            "social_corroboration",
        }
        present_lanes = {group.intent for group in plan.query_sets}
        missing_lanes = sorted(required_lanes - present_lanes)
        if missing_lanes:
            score -= 20
            missing.append("Missing research lanes: " + ", ".join(missing_lanes) + ".")
        if plan.freshness_policy == "freshness-sensitive" and not any(
            any(marker in query.lower() for marker in ("latest", "breaking", "update", "recent"))
            for group in plan.query_sets
            for query in group.queries
        ):
            score -= 10
            missing.append("Freshness-sensitive topic lacks recent-query intent.")
        if not plan.supportive_case.strip():
            score -= 10
            missing.append("Supportive case objective is missing.")
        if not plan.critical_case.strip():
            score -= 10
            missing.append("Critical case objective is missing.")
        if not plan.agreement_points:
            score -= 10
            missing.append("Agreement objective is missing.")
        if not plan.disagreement_points:
            score -= 10
            missing.append("Disagreement objective is missing.")
        invalid_frame_warnings: list[str] = []
        if classification is not None:
            invalid_frame_warnings = [
                warning
                for warning in classification.classification_warnings
                if any(
                    marker in warning
                    for marker in (
                        "comparison_side",
                        "audience_leak",
                        "frame_invalid",
                        "query_entity_invalid",
                    )
                )
            ]
        if invalid_frame_warnings:
            score -= 40
            missing.append(
                "Topic classification frame is invalid: " + ", ".join(invalid_frame_warnings) + "."
            )
        subtopic_names = " ".join(subtopic.name.lower() for subtopic in plan.subtopics)
        if plan.topic_domain == "automotive" and any(
            marker in subtopic_names
            for marker in (
                "career breakout",
                "franchise leverage",
                "mainstream reach",
                "core fandom",
            )
        ):
            score -= 35
            missing.append(
                "Plan template does not match the domain: automotive debate got "
                "entertainment comparison subtopics."
            )
        audience_terms = {
            "enthusiast",
            "enthusiasts",
            "fans",
            "fan",
            "investors",
            "investor",
            "critics",
            "critic",
        }
        if classification is not None:
            invalid_queries = [
                query
                for group in plan.query_sets
                for query in group.queries
                if (
                    classification.topic_kind == "comparison"
                    and classification.comparison_sides_confident
                    and classification.comparison_side_a
                    and classification.comparison_side_a.lower() not in query.lower()
                    and classification.comparison_side_b
                    and classification.comparison_side_b.lower() not in query.lower()
                    and any(term in query.lower() for term in audience_terms)
                )
            ]
        if invalid_queries:
            score -= 35
            missing.append("Query plan leaked audience nouns into comparison entities.")
        normalized_topic = plan.topic_normalized.strip().lower()
        if any(
            query.strip().lower() == normalized_topic
            for group in plan.query_sets
            for query in group.queries
        ):
            score -= 35
            missing.append("Query plan reused the raw prompt instead of canonical entity queries.")
        if any(
            anchor.strip().lower() == normalized_topic
            for subtopic in plan.subtopics
            for anchor in subtopic.source_targets.wikipedia_anchors
        ):
            score -= 35
            missing.append(
                "Wikipedia anchors reused the raw prompt instead of normalized entities."
            )
        if (
            classification is not None
            and classification.topic_domain == "automotive"
            and not (plan.primary_subject or classification.comparison_side_a)
        ):
            score -= 35
            missing.append("Automotive plan is missing a normalized named product entity.")
        passed = score >= 70 and not missing
        return StageEvaluation(
            pass_=passed,
            score=max(score, 0),
            missing_subtopics=missing,
            weak_claims=[],
            retry_queries=[],
            notes="Research plan is usable." if passed else "Research plan needs revision.",
        )

    def evaluate_research(
        self,
        plan: ResearchPlan,
        sources: list[SourceDocument],
        coherence_report: ResearchCoherenceReport | None = None,
    ) -> StageEvaluation:
        score = 100
        retry_queries: list[str] = []
        weak_claims: list[str] = []
        thresholds = resolve_acceptance_thresholds(
            self.settings,
            plan=plan,
            coherence_report=coherence_report,
        )
        summary = summarize_source_coverage(
            sources,
            recent_window_days=self.settings.research_recent_window_days,
        )
        shortfalls = identify_source_shortfalls(
            summary,
            thresholds,
            coherence_report=coherence_report,
        )
        blocking_shortfalls = [
            code
            for code in shortfalls
            if code
            in {
                "accepted_sources",
                "tier_ab_non_social",
                "recent_sources",
                "classification_frame_invalid",
                "comparison_balance",
                "named_side_coverage_missing",
                "off_topic_corpus",
            }
        ]
        advisory_shortfalls = [code for code in shortfalls if code not in blocking_shortfalls]
        if "accepted_sources" in blocking_shortfalls:
            score -= 20
            retry_queries.append(f"{plan.topic_normalized} latest analysis")
        if "source_families" in advisory_shortfalls:
            score -= 8
        if "domains" in advisory_shortfalls:
            score -= 5
        if "tier_ab_non_social" in blocking_shortfalls:
            score -= 15
        if "recent_sources" in blocking_shortfalls:
            score -= 15
        if "classification_frame_invalid" in blocking_shortfalls:
            score -= 30
            weak_claims.extend(
                describe_shortfalls(
                    ["classification_frame_invalid"],
                    summary,
                    thresholds,
                    coherence_report=coherence_report,
                )
            )
        if "named_side_coverage_missing" in blocking_shortfalls:
            score -= 25
            weak_claims.extend(
                describe_shortfalls(
                    ["named_side_coverage_missing"],
                    summary,
                    thresholds,
                    coherence_report=coherence_report,
                )
            )
        if "primary_sources" in advisory_shortfalls:
            score -= 4
        if coherence_report is not None:
            if coherence_report.topic_kind == "comparison":
                if (
                    coherence_report.comparison_balance_applied
                    and not coherence_report.comparison_balance_ok
                ):
                    score -= 25
                    weak_claims.extend(
                        describe_shortfalls(
                            ["comparison_balance"],
                            summary,
                            thresholds,
                            coherence_report=coherence_report,
                        )
                    )
            elif not coherence_report.topic_safety_coherent:
                score -= 20
                weak_claims.extend(
                    describe_shortfalls(
                        ["off_topic_corpus"],
                        summary,
                        thresholds,
                        coherence_report=coherence_report,
                    )
                )
            rejected_count = len(coherence_report.rejected_source_ids)
            if rejected_count >= max(2, len(sources)):
                score -= 15
                weak_claims.append("Too many retrieved sources were rejected as off-topic.")
        for subtopic in plan.subtopics:
            if not any(
                subtopic.name.split()[0].lower() in source.cleaned_text.lower()
                for source in sources
            ):
                weak_claims.append(subtopic.name)
                score -= 5
        weak_claims.extend(
            describe_shortfalls(
                [
                    code
                    for code in blocking_shortfalls + advisory_shortfalls
                    if code not in {"comparison_balance", "off_topic_corpus"}
                ],
                summary,
                thresholds,
                coherence_report=coherence_report,
            )
        )
        weak_claims = list(dict.fromkeys(weak_claims))
        passed = score >= 70 and not blocking_shortfalls
        return StageEvaluation(
            pass_=passed,
            score=max(score, 0),
            missing_subtopics=[],
            weak_claims=weak_claims,
            retry_queries=retry_queries,
            notes=(
                "Research coverage is adequate."
                if passed and not advisory_shortfalls
                else "Research coverage is adequate with warnings."
                if passed
                else "Research coverage is thin."
            ),
        )

    def evaluate_argument_map(
        self, argument_map: EpisodeArgumentMap, verified: VerifiedResearch
    ) -> StageEvaluation:
        score = 100
        weak_claims: list[str] = []
        if len(argument_map.reasoning_beats) < 3:
            score -= 25
            weak_claims.append("Argument map does not have enough reasoning beats.")
        if len(argument_map.reasoning_beats) > 5:
            score -= 15
            weak_claims.append("Argument map is trying to juggle too many beats.")
        if not argument_map.central_question.endswith("?"):
            score -= 10
            weak_claims.append("Central question is not phrased as a live tension.")
        if len(argument_map.counter_thesis.split()) < 8:
            score -= 10
            weak_claims.append("Counter-thesis is too thin.")
        if len(argument_map.unresolved_tension.split()) < 8:
            score -= 10
            weak_claims.append("Unresolved tension is too weak.")
        if not argument_map.reasoning_beats:
            score -= 20
            weak_claims.append("Reasoning beats are empty.")
        else:
            for beat in argument_map.reasoning_beats:
                if not beat.challenge.strip():
                    score -= 8
                    weak_claims.append(f"{beat.subtopic} is missing a challenge.")
                if not beat.implication.strip():
                    score -= 8
                    weak_claims.append(f"{beat.subtopic} is missing an implication.")
                if not beat.claim_refs:
                    score -= 8
                    weak_claims.append(f"{beat.subtopic} is missing claim refs.")
        supported_claim_ids = {
            claim.claim_id for claim in verified.claims if claim.status != "unsupported"
        }
        if any(
            claim_ref not in supported_claim_ids
            for beat in argument_map.reasoning_beats
            for claim_ref in beat.claim_refs
        ):
            score -= 15
            weak_claims.append("Argument map leans on unsupported claim refs.")
        passed = score >= 75 and not any("missing" in item.lower() for item in weak_claims)
        return StageEvaluation(
            pass_=passed,
            score=max(score, 0),
            missing_subtopics=[],
            weak_claims=weak_claims,
            retry_queries=[],
            notes="Editorial framing is ready." if passed else "Editorial framing needs revision.",
        )

    def evaluate_script(
        self, script: ScriptDocument, verified: VerifiedResearch
    ) -> StageEvaluation:
        score = 100
        weak_claims: list[str] = []
        if not 8 <= len(script.turns) <= 18:
            score -= 25
            weak_claims.append("Turn count is outside the target range.")
        if not 5.0 <= script.estimated_minutes_total <= 10.0:
            score -= 25
            weak_claims.append("Estimated runtime is outside the preferred draft band.")
        speaker_counts = Counter(turn.speaker for turn in script.turns)
        total = sum(speaker_counts.values()) or 1
        host_a_share = speaker_counts.get("host_a", 0) / total
        if not 0.4 <= host_a_share <= 0.6:
            score -= 15
            weak_claims.append("Speaker balance drifted away from the target range.")
        if any(not turn.source_refs for turn in script.turns):
            score -= 10
            weak_claims.append("Some turns are missing source refs.")
        if repeated_turn_count(script.turns) > 0 or unique_turn_ratio(script.turns) < 0.96:
            score -= 40
            weak_claims.append("The script reuses the same wording too often.")
        if repeated_source_ref_groups(script.turns) > max(4, len(script.turns) // 4):
            score -= 20
            weak_claims.append("Too many turns reuse the same tiny evidence set.")
        if source_backed_turn_ratio(script.turns) < 1.0:
            score -= 15
            weak_claims.append("Too many turns lost visible source grounding.")
        if source_group_diversity(script.turns) < 0.25:
            score -= 20
            weak_claims.append("The episode does not move across distinct evidence clusters.")
        if generic_filler_turns(script.turns) > 0:
            score -= 15
            weak_claims.append("Generic filler turns are still present.")
        if generic_analogy_turns(script.turns) > 0:
            score -= 15
            weak_claims.append("The script is leaning on canned analogy phrasing.")
        if filler_question_turns(script.turns) > 1:
            score -= 15
            weak_claims.append(
                "Too many questions are rhetorical filler rather than real pressure."
            )
        if summary_only_turns(script.turns) > max(2, len(script.turns) // 4):
            score -= 15
            weak_claims.append("Too many turns merely summarize instead of argue.")
        if debate_turn_count(script.turns) < 3:
            score -= 20
            weak_claims.append("The script lacks sustained debate tension.")
        if challenge_rebuttal_pairs(script.turns) < 1:
            score -= 20
            weak_claims.append("The script never lands a real challenge and rebuttal exchange.")
        if not counterargument_present(script.turns):
            score -= 15
            weak_claims.append("The script never gives the opposing interpretation real weight.")
        if not early_counterpressure_present(script.turns):
            score -= 10
            weak_claims.append("The script waits too long to surface the real disagreement.")
        if not stakes_present(script.turns):
            score -= 10
            weak_claims.append("The episode does not establish why the argument matters.")
        if not reversal_present(script.turns):
            score -= 10
            weak_claims.append("The episode is not surfacing a real reversal or misconception.")
        if not host_role_alignment_ok(script.turns):
            score -= 15
            weak_claims.append("Host roles are not distinct enough.")
        if host_a_challenge_ratio(script.turns) < 0.4:
            score -= 10
            weak_claims.append("Host A is not pressing the argument hard enough.")
        if host_b_rebuttal_ratio(script.turns) < 0.4:
            score -= 10
            weak_claims.append("Host B is not landing enough evidence-led rebuttals.")
        if artifact_turn_count(script.turns) > 0:
            score -= 40
            weak_claims.append("Markup or extraction artifacts leaked into the script.")
        if not opening_hook_present(script.turns):
            score -= 10
            weak_claims.append("The opening lacks a clear hook.")
        if not closing_payoff_present(script.turns):
            score -= 10
            weak_claims.append("The ending lacks a clear payoff.")
        if not closing_aftertaste_present(script.turns):
            score -= 10
            weak_claims.append(
                "The ending does not leave an unresolved tension or durable thought."
            )
        if argument_beat_coverage(script.turns) < 0.5:
            score -= 15
            weak_claims.append("The script is not visibly moving across enough argument beats.")
        if reasoning_chain_score(script.turns) < 0.75:
            score -= 20
            weak_claims.append("The reasoning chain is incomplete or too soft.")
        unsupported_claims = [
            claim.claim_id for claim in verified.claims if claim.status == "unsupported"
        ]
        if unsupported_claims:
            score -= 10
        passed = (
            score >= 78
            and repeated_turn_count(script.turns) == 0
            and generic_filler_turns(script.turns) == 0
            and generic_analogy_turns(script.turns) == 0
            and artifact_turn_count(script.turns) == 0
            and debate_turn_count(script.turns) >= 3
            and challenge_rebuttal_pairs(script.turns) >= 1
            and counterargument_present(script.turns)
            and early_counterpressure_present(script.turns)
            and reversal_present(script.turns)
            and host_role_alignment_ok(script.turns)
            and argument_beat_coverage(script.turns) >= 0.5
            and reasoning_chain_score(script.turns) >= 0.75
        )
        return StageEvaluation(
            pass_=passed,
            score=max(score, 0),
            missing_subtopics=[],
            weak_claims=weak_claims,
            retry_queries=[],
            notes="Script is ready for dialogue polish." if passed else "Script needs revision.",
        )

    def evaluate_dialogue(self, script: ScriptDocument) -> StageEvaluation:
        score = 100
        weak_claims: list[str] = []
        if script.estimated_minutes_total > 10.0:
            score -= 30
            weak_claims.append("The script exceeds the hard runtime cap.")
        if script.estimated_minutes_total < 5.0:
            score -= 30
            weak_claims.append("The script is too short for the minimum runtime.")
        if any(turn.pause_after_ms < 0 or turn.pause_before_ms < 0 for turn in script.turns):
            score -= 20
            weak_claims.append("Pause metadata contains negative values.")
        if len({turn.speaker for turn in script.turns}) < 2:
            score -= 20
            weak_claims.append("Only one speaker is present.")
        if any(not turn.text.strip() for turn in script.turns):
            score -= 20
            weak_claims.append("Empty turns are present.")
        if repeated_turn_count(script.turns) > 0 or unique_turn_ratio(script.turns) < 0.96:
            score -= 35
            weak_claims.append("Dialogue polish still contains repeated turns.")
        if source_group_diversity(script.turns) < 0.3:
            score -= 20
            weak_claims.append("Dialogue polish still leans on too few evidence clusters.")
        if generic_analogy_turns(script.turns) > 0:
            score -= 15
            weak_claims.append("Dialogue polish still uses canned analogy beats.")
        if filler_question_turns(script.turns) > 1:
            score -= 15
            weak_claims.append("Dialogue polish still contains filler questions.")
        if summary_only_turns(script.turns) > max(2, len(script.turns) // 4):
            score -= 15
            weak_claims.append("Dialogue polish still sounds too summary-like.")
        if debate_turn_count(script.turns) < 3:
            score -= 20
            weak_claims.append("Dialogue polish flattened the debate tension.")
        if challenge_rebuttal_pairs(script.turns) < 1:
            score -= 20
            weak_claims.append("Dialogue polish lost the central challenge and rebuttal.")
        if not counterargument_present(script.turns):
            score -= 15
            weak_claims.append("Dialogue polish lost the counterargument.")
        if not early_counterpressure_present(script.turns):
            score -= 10
            weak_claims.append("Dialogue polish delays the real disagreement too much.")
        if not host_role_alignment_ok(script.turns):
            score -= 15
            weak_claims.append("Dialogue polish flattened the host roles.")
        if artifact_turn_count(script.turns) > 0:
            score -= 40
            weak_claims.append("Dialogue polish still contains extraction artifacts.")
        if not opening_hook_present(script.turns):
            score -= 10
            weak_claims.append("Dialogue polish lost the opening hook.")
        if not closing_payoff_present(script.turns):
            score -= 10
            weak_claims.append("Dialogue polish lost the final payoff.")
        if not closing_aftertaste_present(script.turns):
            score -= 10
            weak_claims.append("Dialogue polish no longer leaves a lasting tension.")
        if not reversal_present(script.turns):
            score -= 10
            weak_claims.append("Dialogue polish lost the reversal or misconception beat.")
        if argument_beat_coverage(script.turns) < 0.5:
            score -= 15
            weak_claims.append("Dialogue polish no longer tracks enough argument beats.")
        if overlap_turn_count(script.turns) > 2:
            score -= 10
            weak_claims.append("Dialogue polish added too many overlapping interruptions.")
        if reasoning_chain_score(script.turns) < 0.75:
            score -= 20
            weak_claims.append("Dialogue polish weakened the reasoning chain.")
        passed = (
            score >= 78
            and repeated_turn_count(script.turns) == 0
            and generic_analogy_turns(script.turns) == 0
            and artifact_turn_count(script.turns) == 0
            and debate_turn_count(script.turns) >= 3
            and challenge_rebuttal_pairs(script.turns) >= 1
            and counterargument_present(script.turns)
            and early_counterpressure_present(script.turns)
            and reversal_present(script.turns)
            and host_role_alignment_ok(script.turns)
            and argument_beat_coverage(script.turns) >= 0.5
            and overlap_turn_count(script.turns) <= 2
            and reasoning_chain_score(script.turns) >= 0.75
        )
        return StageEvaluation(
            pass_=passed,
            score=max(score, 0),
            missing_subtopics=[],
            weak_claims=weak_claims,
            retry_queries=[],
            notes="Dialogue is synthesizable." if passed else "Dialogue needs tightening.",
        )
