from __future__ import annotations

import re

from app.core.fixtures import get_fixture_topic
from app.core.prompts import load_prompt
from app.core.settings import Settings
from app.schemas.diagnostics import StageGenerationDiagnostic
from app.schemas.research import EvidenceClaim, ResearchPlan, SourceDocument, VerifiedResearch
from app.schemas.research_quality import ClaimIntegrityAssessment, ResearchCoherenceReport
from app.services.llm.base import TextProvider
from app.services.llm.prompt_compaction import compact_plan, compact_sources
from app.services.research.acceptance import resolve_acceptance_thresholds
from app.services.research.dossier import build_evidence_graph, build_research_dossier
from app.services.research.summarizer import ResearchSummarizer
from app.services.research.topic_analysis import (
    build_topic_profile,
    current_event_focus_score,
    overlap_ratio,
    text_term_set,
)


class EvidenceVerifier:
    def __init__(
        self,
        text_provider: TextProvider | None,
        fixture_mode: bool,
        settings: Settings | None = None,
        enable_model_generation: bool = True,
    ) -> None:
        self.text_provider = text_provider
        self.fixture_mode = fixture_mode
        self.enable_model_generation = enable_model_generation
        self.settings = settings or Settings()
        self.summarizer = ResearchSummarizer()
        self.last_evidence_graph: dict[str, object] = {"nodes": [], "edges": []}

    def verify(
        self,
        topic: str,
        plan: ResearchPlan,
        sources: list[SourceDocument],
        *,
        mode: str,
    ) -> VerifiedResearch:
        verified, _, _ = self.verify_with_diagnostic(topic, plan, sources, mode=mode)
        return verified

    def verify_with_diagnostic(
        self,
        topic: str,
        plan: ResearchPlan,
        sources: list[SourceDocument],
        *,
        mode: str,
        coherence_report: ResearchCoherenceReport | None = None,
    ) -> tuple[VerifiedResearch, StageGenerationDiagnostic, list[ClaimIntegrityAssessment]]:
        syntheses, source_refs = self.summarizer.build_subtopic_syntheses(
            plan,
            sources,
            topic=topic,
        )
        fallback_error: str | None = None
        diagnostic = StageGenerationDiagnostic(
            stage="evidence_verification",
            source="fallback",
            provider="deterministic_verifier",
            model_name=self._model_name(mode),
            error_message=self._fallback_reason(),
            notes="Fallback verifier built a rich research dossier.",
        )
        warnings: list[str] = []
        claims: list[EvidenceClaim] = []
        claim_integrity_assessments: list[ClaimIntegrityAssessment] = []
        source_lookup = {source.source_id: source for source in sources}
        if (
            self.enable_model_generation
            and not self.fixture_mode
            and self.text_provider is not None
        ):
            prompt = load_prompt("verifier.md").format(
                topic=topic,
                research_plan=compact_plan(plan),
                sources=compact_sources(sources, max_sources=10),
                syntheses=self._compact_syntheses(syntheses),
            )
            try:
                verified = self.text_provider.generate_structured(
                    prompt,
                    mode=mode,
                    temperature=0.1,
                    response_model=VerifiedResearch,
                    max_tokens=1600,
                )
                claims = verified.claims
                warnings = list(verified.warnings)
                diagnostic = StageGenerationDiagnostic(
                    stage="evidence_verification",
                    source="model",
                    provider=getattr(self.text_provider, "provider_name", "unknown"),
                    model_name=self._model_name(mode),
                    notes="Structured verifier output accepted.",
                )
                for claim in claims:
                    related_sources = [
                        source_lookup[source_id]
                        for source_id in claim.supporting_source_ids
                        if source_id in source_lookup
                    ]
                    claim_integrity_assessments.append(
                        self._assess_claim_integrity(
                            build_topic_profile(topic),
                            claim_id=claim.claim_id,
                            subtopic=claim.subtopic,
                            claim_text=claim.claim_text,
                            sources=related_sources,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                fallback_error = str(exc)
        if not claims:
            topic_profile = build_topic_profile(topic)
            claim_index = 1
            freshness_sensitive = plan.freshness_policy == "freshness-sensitive"
            seen_claim_texts: set[str] = set()

            for subtopic in plan.subtopics:
                supporting_ids = source_refs.get(subtopic.name, [])
                related_sources = [
                    source for source in sources if source.source_id in supporting_ids
                ]
                candidate_claims = self._claim_texts(
                    syntheses.get(subtopic.name, ""),
                    related_sources,
                    subtopic.name,
                    topic_profile=topic_profile,
                )
                if not candidate_claims:
                    candidate_claims = [f"{subtopic.name} needs stronger evidence."]
                emitted_for_subtopic = 0
                local_seen: set[str] = set()

                def _emit_claim(
                    claim_text: str,
                    *,
                    subtopic_name: str = subtopic.name,
                    sources_for_claim: list[SourceDocument] = related_sources,
                    supporting_ids_for_claim: list[str] = supporting_ids,
                    local_seen_claims: set[str] = local_seen,
                ) -> None:
                    nonlocal claim_index, emitted_for_subtopic
                    normalized_claim = " ".join(claim_text.lower().split())
                    local_seen_claims.add(normalized_claim)
                    seen_claim_texts.add(normalized_claim)
                    status, confidence, support_reason, contradictions = self._support_status(
                        claim_text,
                        sources_for_claim,
                        freshness_sensitive=freshness_sensitive,
                    )
                    integrity = self._assess_claim_integrity(
                        topic_profile,
                        claim_id=f"claim_{claim_index:02d}",
                        subtopic=subtopic_name,
                        claim_text=claim_text,
                        sources=sources_for_claim,
                    )
                    claim_integrity_assessments.append(integrity)
                    if not integrity.accepted:
                        status = "unsupported" if status == "weak" else "weak"
                        confidence = min(confidence, 0.45)
                        support_reason = (
                            "Claim integrity was too generic or too weak for a serious debate beat."
                        )
                        warnings.append(f"{subtopic_name} produced a weak claim candidate.")
                    claim = EvidenceClaim(
                        claim_id=f"claim_{claim_index:02d}",
                        claim_text=claim_text,
                        subtopic=subtopic_name,
                        supporting_source_ids=supporting_ids_for_claim,
                        confidence=confidence,
                        contradictions=contradictions,
                        status=status,  # type: ignore[arg-type]
                        support_reason=support_reason,
                    )
                    claims.append(claim)
                    if status != "supported":
                        warnings.append(f"{subtopic_name} is {status}.")
                    claim_index += 1
                    emitted_for_subtopic += 1

                for claim_text in candidate_claims:
                    normalized_claim = " ".join(claim_text.lower().split())
                    if normalized_claim in seen_claim_texts:
                        continue
                    _emit_claim(claim_text)
                    if emitted_for_subtopic >= 2:
                        break
                if emitted_for_subtopic < 2:
                    for claim_text in candidate_claims:
                        normalized_claim = " ".join(claim_text.lower().split())
                        if normalized_claim in local_seen:
                            continue
                        _emit_claim(claim_text)
                        if emitted_for_subtopic >= 2:
                            break
            diagnostic.error_message = fallback_error or diagnostic.error_message

        thresholds = resolve_acceptance_thresholds(
            self.settings,
            plan=plan,
            coherence_report=coherence_report,
        )
        dossier = build_research_dossier(
            topic,
            claims=claims,
            sources=sources,
            recent_window_days=self.settings.research_recent_window_days,
            thresholds=thresholds,
            coherence_report=coherence_report,
            accepted_claim_count=sum(1 for item in claim_integrity_assessments if item.accepted),
        )
        if (
            dossier.coverage_report.proceed_with_warnings
            and dossier.coverage_report.advisory_summary
        ):
            warnings.append(dossier.coverage_report.advisory_summary)
        if dossier.coverage_report.viewpoint_shortfalls:
            warnings.extend(
                [
                    "Viewpoint coverage is still thin: "
                    + ", ".join(dossier.coverage_report.viewpoint_shortfalls)
                ]
            )
        self.last_evidence_graph = build_evidence_graph(claims, sources)
        _ = get_fixture_topic(topic) if self.fixture_mode else None

        return (
            VerifiedResearch(
                claims=claims,
                research_brief=dossier.topic_brief,
                subtopic_syntheses=syntheses,
                warnings=warnings,
                insufficiency_reason=dossier.coverage_report.insufficiency_reason,
                fact_claim_cards=dossier.fact_claim_cards,
                viewpoint_cards=dossier.viewpoint_cards,
                dossier=dossier,
                coverage_report=dossier.coverage_report,
            ),
            diagnostic,
            claim_integrity_assessments,
        )

    @staticmethod
    def _compact_syntheses(syntheses: dict[str, str]) -> str:
        return "\n".join(
            f"- {subtopic}: {summary[:280]}" for subtopic, summary in list(syntheses.items())[:6]
        )

    def _support_status(
        self,
        claim_text: str,
        sources: list[SourceDocument],
        *,
        freshness_sensitive: bool,
    ) -> tuple[str, float, str, list[str]]:
        non_social = [source for source in sources if not source.is_social]
        high_quality = [source for source in non_social if source.reliability_tier in {"A", "B"}]
        recent_high_quality = [source for source in high_quality if source.freshness_score >= 0.7]
        domains = {source.domain for source in non_social if source.domain}
        contradictions = [source.title for source in sources if source.stance == "critical"][:2]
        if freshness_sensitive and len(recent_high_quality) >= 2 and len(domains) >= 2:
            return (
                "supported",
                0.9,
                "Freshness-sensitive claim backed by at least two recent "
                "high-quality non-social sources.",
                contradictions,
            )
        if len(non_social) >= 2 and len(domains) >= 2:
            return (
                "supported",
                0.86,
                "Claim backed by at least two independent non-social sources.",
                contradictions,
            )
        if any(source.platform == "wikipedia" for source in sources) and high_quality:
            return (
                "supported",
                0.8,
                "Wikipedia baseline plus at least one independent high-quality source.",
                contradictions,
            )
        if non_social:
            return (
                "weak",
                0.6,
                "Some non-social support exists, but the corroboration is still too narrow.",
                contradictions,
            )
        if sources and all(source.is_social for source in sources):
            return (
                "unsupported",
                0.25,
                "Social-only evidence is not enough for a strong factual claim.",
                contradictions,
            )
        return ("unsupported", 0.15, "No usable support found.", contradictions)

    @classmethod
    def _claim_texts(
        cls,
        synthesis: str,
        sources: list[SourceDocument],
        subtopic: str,
        *,
        topic_profile,
    ) -> list[str]:
        keywords = cls._subtopic_keywords(subtopic)
        candidates: list[tuple[int, str]] = []
        snippets = [item.strip() for item in re.split(r"(?<=[.!?])\s+", synthesis) if item.strip()]
        for snippet in snippets:
            score = cls._claim_sentence_score(snippet)
            score += cls._keyword_match_score(snippet, keywords)
            score += cls._topic_match_score(snippet, topic_profile)
            candidates.append((score, snippet))
        for source in sources:
            for blob in (source.summary, source.cleaned_text):
                snippets = [
                    item.strip() for item in re.split(r"(?<=[.!?])\s+", blob) if item.strip()
                ]
                for snippet in snippets:
                    score = cls._claim_sentence_score(snippet)
                    score += cls._keyword_match_score(snippet, keywords)
                    score += cls._topic_match_score(f"{source.title} {snippet}", topic_profile)
                    if source.reliability_tier in {"A", "B"}:
                        score += 2
                    candidates.append((score, snippet))
        deduped: list[str] = []
        seen: set[str] = set()
        for score, candidate in sorted(candidates, key=lambda item: item[0], reverse=True):
            normalized = " ".join(candidate.lower().split())
            if score <= 1 or normalized in seen:
                continue
            seen.add(normalized)
            if len(candidate) > 220:
                words = candidate.split()
                candidate = " ".join(words[:32]).rstrip(",") + "."
            deduped.append(candidate.rstrip(".") + ".")
            if len(deduped) >= 4:
                break
        return deduped

    @staticmethod
    def _topic_match_score(text: str, topic_profile) -> int:
        terms = text_term_set(text)
        score = 0
        score += int(
            overlap_ratio(
                set(topic_profile.core_terms) | set(topic_profile.entity_terms),
                terms,
            )
            * 10
        )
        event_focus = current_event_focus_score(topic_profile, text)
        score += int(max(0.0, event_focus) * 10)
        if event_focus < -0.05:
            score -= 5
        return score

    @staticmethod
    def _claim_sentence_score(sentence: str) -> int:
        cleaned = " ".join(sentence.split())
        lowered = cleaned.lower()
        score = 0
        word_count = len(cleaned.split())
        if 10 <= word_count <= 34:
            score += 3
        elif word_count >= 8:
            score += 1
        if cleaned and cleaned[0].isupper():
            score += 2
        if any(
            marker in lowered
            for marker in (
                "because",
                "therefore",
                "which meant",
                "allowed",
                "forced",
                "rather than",
                "however",
                "not just",
            )
        ):
            score += 4
        if any(marker in lowered for marker in ("official", "reported", "announced", "timeline")):
            score += 1
        if lowered.startswith(("he ", "she ", "they ", "it ", "this ", "that ")):
            score -= 3
        if "  " in sentence:
            score -= 1
        return score

    @staticmethod
    def _subtopic_keywords(subtopic: str) -> set[str]:
        return {word for word in re.findall(r"[a-z0-9]+", subtopic.lower()) if len(word) >= 4}

    @classmethod
    def _keyword_match_score(cls, sentence: str, keywords: set[str]) -> int:
        lowered = sentence.lower()
        return sum(2 for keyword in keywords if keyword in lowered)

    def _assess_claim_integrity(
        self,
        topic_profile,
        *,
        claim_id: str,
        subtopic: str,
        claim_text: str,
        sources: list[SourceDocument],
    ) -> ClaimIntegrityAssessment:
        terms = text_term_set(claim_text)
        topic_score = overlap_ratio(
            set(topic_profile.core_terms) | set(topic_profile.entity_terms), terms
        )
        specificity_score = min(1.0, len([token for token in terms if len(token) >= 5]) / 8.0)
        support_score = min(
            1.0,
            (
                sum(0.5 if source.is_social else 1.0 for source in sources)
                + sum(0.25 for source in sources if source.reliability_tier in {"A", "B"})
            )
            / 4.0,
        )
        event_focus = current_event_focus_score(topic_profile, claim_text)
        accepted = (
            (topic_score >= 0.2 and specificity_score >= 0.25 and support_score >= 0.3)
            or (topic_score >= 0.12 and specificity_score >= 0.2 and support_score >= 0.6)
            or (
                topic_profile.topic_kind == "current_event"
                and topic_score >= 0.1
                and specificity_score >= 0.2
                and support_score >= 0.5
                and event_focus >= 0.2
            )
        )
        reasons: list[str] = []
        if not accepted:
            if topic_score < 0.12:
                reasons.append("Claim drifted away from the requested topic.")
            if specificity_score < 0.2:
                reasons.append("Claim stayed too generic to anchor a debate beat.")
            if support_score < 0.3:
                reasons.append("Claim did not accumulate enough supporting evidence.")
            if topic_profile.topic_kind == "current_event" and event_focus < 0.1:
                reasons.append("Claim lost the release or timeline angle of the topic.")
        return ClaimIntegrityAssessment(
            claim_id=claim_id,
            subtopic=subtopic,
            claim_text=claim_text,
            topicality_score=round(topic_score, 2),
            specificity_score=round(specificity_score, 2),
            support_score=round(support_score, 2),
            accepted=accepted,
            reasons=reasons,
        )

    def _model_name(self, mode: str) -> str | None:
        if self.text_provider is None:
            return None
        resolver = getattr(self.text_provider, "_resolve_model_name", None)
        if callable(resolver):
            return str(resolver(mode))
        return None

    @staticmethod
    def _fallback_reason() -> str:
        return "Model verification disabled or unavailable."
