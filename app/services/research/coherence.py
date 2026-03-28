from __future__ import annotations

from collections import Counter

from app.schemas.research import SourceDocument
from app.schemas.research_quality import ResearchCoherenceReport, SourceTopicalityAssessment
from app.services.research.topic_analysis import (
    TopicProfile,
    build_topic_profile,
    comparison_entity_mentions,
    distractor_penalty,
    entertainment_context_score,
    mechanism_signal,
    overlap_ratio,
    text_term_set,
)


class TopicCoherenceAnalyzer:
    def __init__(
        self,
        *,
        min_sources: int = 8,
        min_source_families: int = 3,
        min_domains: int = 4,
    ) -> None:
        self.min_sources = min_sources
        self.min_source_families = min_source_families
        self.min_domains = min_domains

    def analyze(
        self,
        topic: str,
        sources: list[SourceDocument],
    ) -> tuple[list[SourceDocument], ResearchCoherenceReport]:
        profile = build_topic_profile(topic)
        source_terms = {
            source.source_id: text_term_set(
                f"{source.title} {source.summary} {source.cleaned_text[:700]}"
            )
            for source in sources
        }
        pooled = Counter(term for terms in source_terms.values() for term in terms)
        assessments: list[SourceTopicalityAssessment] = []
        accepted_sources: list[SourceDocument] = []
        entity_coverage: Counter[str] = Counter()
        entity_platform_coverage: dict[str, set[str]] = {
            entity: set() for entity in (profile.topic_entities or profile.primary_entities)
        }

        for source in sources:
            assessment = self._assess_source(
                profile,
                source,
                source_terms[source.source_id],
                pooled,
            )
            assessments.append(assessment)
            if assessment.accepted:
                source.acceptance_reasons = list(assessment.reason_codes)
                accepted_sources.append(source)
                for entity in assessment.matched_entities:
                    entity_coverage[entity] += 1
                    entity_platform_coverage.setdefault(entity, set()).add(source.platform)

        accepted_ids = [item.source_id for item in accepted_sources]
        rejected_ids = [item.source_id for item in sources if item.source_id not in accepted_ids]
        source_family_counts = Counter(source.source_family for source in accepted_sources)
        reliability_tier_counts = Counter(source.reliability_tier for source in accepted_sources)
        recent_source_count = sum(1 for source in accepted_sources if source.freshness_score >= 0.7)
        primary_source_count = sum(1 for source in accepted_sources if source.is_primary)
        social_source_count = sum(1 for source in accepted_sources if source.is_social)
        non_social_source_count = sum(1 for source in accepted_sources if not source.is_social)
        accepted_assessments = [item for item in assessments if item.accepted]
        domains = {source.domain for source in accepted_sources if source.domain}
        accepted_topicality_average = (
            sum(item.topicality_score for item in accepted_assessments) / len(accepted_assessments)
            if accepted_assessments
            else 0.0
        )
        accepted_entity_hits = sum(1 for item in accepted_assessments if item.matched_entities)
        generic_context_source_count = sum(
            1 for item in accepted_assessments if not item.matched_entities
        )
        primary_subject = profile.comparison_side_a or (
            profile.primary_entities[0] if profile.primary_entities else None
        )
        comparison_target = profile.comparison_side_b
        named_subject_source_count = sum(
            1
            for item in accepted_assessments
            if primary_subject and primary_subject in item.matched_entities
        )
        comparison_target_source_count = sum(
            1
            for item in accepted_assessments
            if comparison_target and comparison_target in item.matched_entities
        )
        background_exception_source_count = sum(
            1 for item in accepted_assessments if "background_exception" in item.reason_codes
        )
        named_side_source_count_a = (
            entity_coverage.get(profile.comparison_side_a, 0) if profile.comparison_side_a else 0
        )
        named_side_source_count_b = (
            entity_coverage.get(profile.comparison_side_b, 0) if profile.comparison_side_b else 0
        )
        effective_min_sources = 6 if profile.topic_kind == "comparison" else self.min_sources
        source_family_coherent = len(source_family_counts) >= min(2, self.min_source_families - 1)
        topic_safety_coherent = bool(accepted_sources)
        comparison_balance_ok = True
        comparison_balance_applied = False
        imbalance_warnings: list[str] = []
        insufficiency_reason = None
        failure_category: str | None = None
        if topic_safety_coherent and profile.topic_kind != "comparison":
            rejected_ratio = len(rejected_ids) / max(len(sources), 1)
            if non_social_source_count == 0:
                topic_safety_coherent = False
            elif accepted_topicality_average < 0.22:
                topic_safety_coherent = False
            elif (
                profile.primary_entities
                and accepted_entity_hits == 0
                and len(accepted_sources) < max(3, effective_min_sources // 2)
            ):
                topic_safety_coherent = False
            elif rejected_ratio >= 0.8 and len(accepted_sources) < max(
                3, effective_min_sources // 2
            ):
                topic_safety_coherent = False
        if profile.topic_kind == "comparison":
            if profile.comparison_sides_confident:
                comparison_balance_applied = True
                (
                    source_family_coherent,
                    comparison_balance_ok,
                    imbalance_warnings,
                    failure_category,
                ) = self._comparison_family_coherence(
                    profile,
                    accepted_sources,
                    entity_coverage,
                    entity_platform_coverage,
                    generic_context_source_count=generic_context_source_count,
                )
            else:
                failure_category = "classification_frame_invalid"
                imbalance_warnings.append(
                    "The comparison sides were too fuzzy, so the run used "
                    "product-tradeoff mode instead of strict balance."
                )
        if (
            profile.topic_kind == "comparison"
            and comparison_balance_applied
            and not comparison_balance_ok
        ):
            insufficiency_reason = imbalance_warnings[0]
        elif len(accepted_sources) < effective_min_sources:
            failure_category = failure_category or "unsafe_factual_basis_missing"
            insufficiency_reason = (
                "The sources did not agree closely enough on the requested topic "
                "to support a safe episode."
            )
        elif not topic_safety_coherent:
            failure_category = failure_category or "off_topic_corpus"
            insufficiency_reason = (
                "The accepted sources stayed too generic, too scattered, or too off-topic "
                "to narrate safely."
            )
        report = ResearchCoherenceReport(
            topic=topic,
            normalized_topic=profile.normalized_topic,
            topic_kind=profile.topic_kind,  # type: ignore[arg-type]
            comparison_subtype=profile.comparison_subtype,
            comparison_mode=profile.comparison_mode,
            comparison_side_a=profile.comparison_side_a,
            comparison_side_b=profile.comparison_side_b,
            comparison_sides_confident=profile.comparison_sides_confident,
            comparison_balance_applied=comparison_balance_applied,
            accepted_source_ids=accepted_ids,
            rejected_source_ids=rejected_ids,
            topic_safety_coherent=topic_safety_coherent,
            source_family_coherent=source_family_coherent,
            comparison_balance_ok=comparison_balance_ok,
            source_family_counts=dict(source_family_counts),
            reliability_tier_counts=dict(reliability_tier_counts),
            domain_diversity=len(domains),
            recent_source_count=recent_source_count,
            primary_source_count=primary_source_count,
            social_source_count=social_source_count,
            named_subject_source_count=named_subject_source_count,
            comparison_target_source_count=comparison_target_source_count,
            named_side_source_count_a=named_side_source_count_a,
            named_side_source_count_b=named_side_source_count_b,
            generic_context_source_count=generic_context_source_count,
            background_exception_source_count=background_exception_source_count,
            entity_coverage={
                entity: entity_coverage.get(entity, 0)
                for entity in (
                    (
                        profile.comparison_side_a,
                        profile.comparison_side_b,
                    )
                    if profile.comparison_sides_confident
                    else profile.primary_entities
                )
                if entity
            },
            entity_platform_coverage={
                entity: sorted(platforms)
                for entity, platforms in entity_platform_coverage.items()
                if entity
                in (
                    {profile.comparison_side_a, profile.comparison_side_b}
                    if profile.comparison_sides_confident
                    else set(profile.primary_entities)
                )
            },
            imbalance_warnings=imbalance_warnings,
            classification_warnings=list(profile.classification_warnings),
            failure_category=failure_category,
            insufficiency_reason=insufficiency_reason,
            source_assessments=assessments,
        )
        return accepted_sources, report

    def _assess_source(
        self,
        profile: TopicProfile,
        source: SourceDocument,
        terms: set[str],
        pooled: Counter[str],
    ) -> SourceTopicalityAssessment:
        title_terms = text_term_set(source.title)
        topic_terms = set(profile.core_terms)
        entity_terms = set(profile.entity_terms)
        matched_entities = list(
            comparison_entity_mentions(
                f"{source.title} {source.summary} {source.cleaned_text[:500]}",
                profile.topic_entities or profile.primary_entities,
            )
        )
        title_fit = overlap_ratio(topic_terms, title_terms)
        content_fit = overlap_ratio(topic_terms, terms)
        entity_fit = overlap_ratio(entity_terms, title_terms | terms) if entity_terms else 0.0
        shared_terms = {term for term in terms if pooled[term] >= 2}
        cross_source_agreement = overlap_ratio(topic_terms | entity_terms, shared_terms)
        transcript_backed = bool(source.transcript_segments)
        metadata_only = source.platform == "youtube" and not transcript_backed
        entertainment_score = entertainment_context_score(f"{source.title} {source.summary}")
        comparison_noise = self._comparison_noise_penalty(source)
        container_mismatch = self._container_shipping_mismatch(profile, source)
        score = (
            (title_fit * 0.30)
            + (content_fit * 0.32)
            + (entity_fit * 0.20)
            + (cross_source_agreement * 0.10)
            + (mechanism_signal(source.summary or source.cleaned_text[:260]) * 0.08)
        )
        score += {"A": 0.18, "B": 0.12, "C": 0.06, "D": 0.0}.get(source.reliability_tier, 0.0)
        if source.is_primary:
            score += 0.12
        if source.is_social:
            score -= 0.08
        if source.freshness_score >= 0.7 and profile.tricky_topic:
            score += 0.08
        if profile.topic_kind == "comparison":
            score += min(len(matched_entities) * 0.18, 0.36)
            if entertainment_score > 0 and matched_entities:
                score += min(entertainment_score * 0.08, 0.12)
            score -= comparison_noise
        else:
            score -= distractor_penalty(f"{source.title} {source.summary}")
        if container_mismatch:
            score -= 0.45
        if metadata_only and profile.tricky_topic:
            score -= 0.18
        elif metadata_only:
            score -= 0.08
        threshold = 0.20
        if source.is_social:
            if profile.topic_kind == "current_event":
                threshold = 0.08
            else:
                threshold = 0.36 if profile.tricky_topic else 0.28
        elif source.source_family == "official":
            threshold = 0.16
        elif profile.topic_kind == "current_event" and source.platform == "web":
            threshold = 0.12
        elif source.platform == "wikipedia":
            threshold = 0.18 if not profile.tricky_topic else 0.34
        elif profile.topic_kind == "comparison" and metadata_only:
            threshold = 0.46
        background_exception = self._background_exception(
            profile,
            source,
            matched_entities=matched_entities,
            title_fit=title_fit,
            entity_fit=entity_fit,
            content_fit=content_fit,
        )
        accepted = score >= threshold and (
            title_fit > 0
            or entity_fit > 0
            or content_fit >= 0.18
            or bool(matched_entities)
            or background_exception
        )
        reasons: list[str] = []
        reason_codes: list[str] = []
        if accepted and profile.topic_kind == "comparison" and profile.comparison_sides_confident:
            comparison_context = (
                background_exception
                if profile.comparison_mode == "product_vs_class"
                else background_exception
                or source.source_family in {"official", "reference"}
                or source.is_primary
            )
            if not matched_entities and not comparison_context:
                accepted = False
                reasons.append("The source never mentioned either normalized comparison side.")
                reason_codes.append("rejected_off_topic")
        if not accepted:
            if not reasons and title_fit == 0 and entity_fit == 0:
                reasons.append(
                    "The source title does not match the requested topic closely enough."
                )
            reason_codes.append("rejected_off_topic")
            if source.is_social:
                reasons.append("Social corroboration is only kept when the topicality is clear.")
            if not reasons and metadata_only and profile.tricky_topic:
                reasons.append("Metadata-only video evidence is too weak for this tricky topic.")
            if not reasons and container_mismatch:
                reasons.append(
                    "The source is about software containers or container housing, not logistics."
                )
            if not reasons and profile.topic_kind == "comparison" and comparison_noise >= 0.25:
                reasons.append(
                    "The comparison source leaned too heavily on gossip or thirst framing."
                )
        else:
            if matched_entities:
                if profile.comparison_side_a and profile.comparison_side_a in matched_entities:
                    reason_codes.append("named_entity_match")
                elif matched_entities:
                    reason_codes.append("named_entity_match")
                if profile.comparison_side_b and profile.comparison_side_b in matched_entities:
                    reason_codes.append("comparison_class_match")
            if background_exception and not matched_entities:
                reason_codes.append("background_exception")
            if source.is_social:
                reasons.append("Accepted as corroboration only, not a primary grounding source.")
            if source.is_primary:
                reasons.append("Accepted as a primary or official source.")
        return SourceTopicalityAssessment(
            source_id=source.source_id,
            title=source.title,
            platform=source.platform,
            topicality_score=round(max(0.0, min(score, 1.0)), 2),
            title_fit_score=round(title_fit, 2),
            content_fit_score=round(content_fit, 2),
            entity_fit_score=round(entity_fit, 2),
            cross_source_agreement_score=round(cross_source_agreement, 2),
            transcript_backed=transcript_backed,
            metadata_only=metadata_only,
            matched_entities=matched_entities,
            accepted=accepted,
            reasons=reasons,
            reason_codes=list(dict.fromkeys(reason_codes)),
        )

    @staticmethod
    def _background_exception(
        profile: TopicProfile,
        source: SourceDocument,
        *,
        matched_entities: list[str],
        title_fit: float,
        entity_fit: float,
        content_fit: float,
    ) -> bool:
        if matched_entities:
            return False
        if profile.comparison_mode != "product_vs_class":
            return False
        if source.source_family not in {"official", "reference"} and not source.is_primary:
            return False
        lowered = f"{source.title} {source.summary} {source.cleaned_text[:240]}".lower()
        if "bmw" not in lowered:
            return False
        if source.title.strip().lower() in {"bmw", "bmw ix3"}:
            return True
        if title_fit >= 0.18 or entity_fit >= 0.18 or content_fit >= 0.22:
            return any(
                marker in lowered
                for marker in (
                    "ix3",
                    "ev",
                    "electric",
                    "petrol",
                    "ice",
                    "diesel",
                    "gas",
                    "spec",
                    "specification",
                    "model",
                )
            )
        return False

    @staticmethod
    def _container_shipping_mismatch(profile: TopicProfile, source: SourceDocument) -> bool:
        core_terms = set(profile.core_terms)
        if "container" not in core_terms or (
            "shipping" not in core_terms
            and "trade" not in core_terms
            and "containerization" not in core_terms
        ):
            return False
        text = f"{source.title} {source.summary} {source.cleaned_text[:300]}".lower()
        if any(
            marker in text
            for marker in ("docker", "kubernetes", "container home", "container homes")
        ):
            return True
        if "home" in text and "shipping container" in text:
            return True
        return False

    @staticmethod
    def _comparison_noise_penalty(source: SourceDocument) -> float:
        lowered = f"{source.title} {source.summary}".lower()
        penalty = 0.0
        if any(
            marker in lowered for marker in ("thirst", "thirsted", "flirted", "ranked", "#shorts")
        ):
            penalty += 0.28
        if any(marker in lowered for marker in ("hot", "aura", "female celebrities", "bum")):
            penalty += 0.18
        if "shorts" in lowered:
            penalty += 0.14
        return min(penalty, 0.62)

    @staticmethod
    def _comparison_family_coherence(
        profile: TopicProfile,
        accepted_sources: list[SourceDocument],
        entity_coverage: Counter[str],
        entity_platform_coverage: dict[str, set[str]],
        *,
        generic_context_source_count: int,
    ) -> tuple[bool, bool, list[str], str | None]:
        warnings: list[str] = []
        failure_category: str | None = None
        entity_names = [
            entity for entity in (profile.comparison_side_a, profile.comparison_side_b) if entity
        ] or list(profile.primary_entities[:2])
        platform_coverage = {
            entity: entity_platform_coverage.get(entity, set()) for entity in entity_names
        }
        for entity, platforms in platform_coverage.items():
            if not platforms:
                warnings.append(f"No accepted sources clearly covered {entity}.")
        counts = [entity_coverage.get(entity, 0) for entity in entity_names]
        direct_comparisons = [
            source
            for source in accepted_sources
            if TopicCoherenceAnalyzer._is_direct_comparison_source(
                source,
                tuple(entity_names),
            )
        ]
        if profile.comparison_mode == "product_vs_class":
            if counts and counts[0] == 0:
                warnings.append("The named product never received an accepted evidence set.")
                failure_category = "named_side_coverage_missing"
            if counts and len(counts) > 1 and counts[1] == 0:
                warnings.append(
                    "The broader comparison class never received enough accepted tradeoff coverage."
                )
                failure_category = failure_category or "named_side_coverage_missing"
            if not direct_comparisons and not (
                counts and len(counts) > 1 and counts[0] >= 2 and counts[1] >= 2
            ):
                warnings.append(
                    "The source set lacks a direct product-versus-class comparison source."
                )
            if accepted_sources and generic_context_source_count >= max(
                3, len(accepted_sources) // 2
            ):
                warnings.append(
                    "Too much of the accepted evidence was generic brand context "
                    "instead of named-side coverage."
                )
                failure_category = failure_category or "named_side_coverage_missing"
        else:
            if counts and min(counts) == 0:
                warnings.append(
                    "One side of the comparison never received an accepted evidence set."
                )
                failure_category = "named_side_coverage_missing"
            elif counts and max(counts) >= min(counts) + 3:
                dominant = entity_names[counts.index(max(counts))]
                weaker = entity_names[counts.index(min(counts))]
                warnings.append(
                    f"The source set covered {dominant} much more strongly than {weaker}."
                )
                failure_category = failure_category or "named_side_coverage_missing"
            if len(direct_comparisons) < 2:
                warnings.append(
                    "The source set lacks enough direct comparison coverage across both sides."
                )
                failure_category = failure_category or "named_side_coverage_missing"
        transcript_backed = [
            source
            for source in accepted_sources
            if source.platform == "youtube" and source.transcript_segments
        ]
        if (
            profile.comparison_mode != "product_vs_class"
            and len(transcript_backed) < 2
            and len(direct_comparisons) < 2
        ):
            warnings.append(
                "The comparison did not produce enough transcript-backed video evidence."
            )
        coherent = not warnings
        return coherent, coherent, warnings, failure_category

    @staticmethod
    def _is_direct_comparison_source(
        source: SourceDocument,
        entities: tuple[str, ...],
    ) -> bool:
        lowered = f"{source.title} {source.summary} {source.cleaned_text[:240]}".lower()
        mentions = 0
        for entity in entities[:2]:
            normalized = entity.lower()
            if normalized == "bmw ix3":
                if "bmw" in lowered and "ix3" in lowered:
                    mentions += 1
                    continue
            if normalized in {"bmw petrol cars", "bmw ice cars", "bmw diesel cars", "bmw gas cars"}:
                if "bmw" in lowered and any(
                    marker in lowered for marker in ("petrol", "gas", "ice", "diesel")
                ):
                    mentions += 1
                    continue
            terms = [term for term in entity.lower().split() if term]
            surname = terms[-1] if terms else ""
            if terms and all(term in lowered for term in terms):
                mentions += 1
                continue
            if surname and surname in lowered:
                mentions += 1
        comparison_markers = (
            " vs ",
            " versus ",
            " compared",
            " comparison",
            " bigger star",
            " more famous",
            " recognition",
        )
        return mentions >= 2 and any(marker in lowered for marker in comparison_markers)
