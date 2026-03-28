from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from types import SimpleNamespace

from app.core.fixtures import get_fixture_topic
from app.core.prompts import load_prompt
from app.schemas.diagnostics import StageGenerationDiagnostic
from app.schemas.request import PodcastRequest
from app.schemas.research import (
    IntentFrame,
    QueryGroup,
    ResearchPlan,
    ResearchSubtopic,
    SourceTargets,
    TopicClassification,
)
from app.services.llm.base import TextProvider
from app.services.research.retrieval import topic_feasibility_signal
from app.services.research.topic_analysis import build_topic_profile

_FRESHNESS_MARKERS = {
    "today",
    "latest",
    "recent",
    "breaking",
    "launch",
    "launched",
    "release",
    "released",
    "announced",
    "news",
    "update",
    "updated",
    "war",
    "conflict",
    "election",
    "ceasefire",
    "tariffs",
}


class ResearchPlanner:
    def __init__(
        self,
        text_provider: TextProvider | None,
        fixture_mode: bool,
        enable_model_generation: bool = True,
    ) -> None:
        self.text_provider = text_provider
        self.fixture_mode = fixture_mode
        self.enable_model_generation = enable_model_generation

    def plan(
        self,
        request: PodcastRequest,
        classification: TopicClassification | None = None,
    ) -> ResearchPlan:
        plan, _ = self.plan_with_diagnostic(request, classification=classification)
        return plan

    def plan_with_diagnostic(
        self,
        request: PodcastRequest,
        classification: TopicClassification | None = None,
    ) -> tuple[ResearchPlan, StageGenerationDiagnostic]:
        classification = classification or self._classification_from_topic(request.topic)
        fallback_error: str | None = None
        if (
            self.enable_model_generation
            and not self.fixture_mode
            and self.text_provider is not None
        ):
            prompt = load_prompt("planner.md").format(
                topic=request.topic,
                audience=request.audience or "",
                angle=request.angle or "",
                target_length=request.target_length_min,
                topic_kind=classification.topic_kind,
                topic_domain=classification.topic_domain,
                freshness_hint=classification.freshness_policy_hint,
                opposition_frame=classification.opposition_frame,
                research_posture=classification.research_posture,
                comparison_side_a=classification.comparison_side_a or "",
                comparison_side_b=classification.comparison_side_b or "",
                debate_goal=classification.debate_goal,
                judgment_standard=classification.judgment_standard,
                classification_warnings=", ".join(classification.classification_warnings),
            )
            try:
                return (
                    self.text_provider.generate_structured(
                        prompt,
                        mode=request.mode,
                        temperature=0.2,
                        response_model=ResearchPlan,
                        max_tokens=900,
                    ),
                    StageGenerationDiagnostic(
                        stage="research_planning",
                        source="model",
                        provider=getattr(self.text_provider, "provider_name", "unknown"),
                        model_name=self._model_name(request.mode),
                        notes="Structured planning output accepted.",
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                fallback_error = str(exc)
        return (
            self._deterministic_plan(request, classification=classification),
            StageGenerationDiagnostic(
                stage="research_planning",
                source="fallback",
                provider="deterministic_planner",
                model_name=self._model_name(request.mode),
                error_message=fallback_error or self._fallback_reason(),
                notes="Fallback planner used source-family-aware research lanes.",
            ),
        )

    def _deterministic_plan(
        self,
        request: PodcastRequest,
        *,
        classification: TopicClassification | None = None,
    ) -> ResearchPlan:
        fixture = get_fixture_topic(request.topic) if self.fixture_mode else None
        classification = classification or self._classification_from_topic(request.topic)
        raw_profile = build_topic_profile(
            request.topic,
            audience=request.audience,
            angle=request.angle,
        )
        profile_data = dict(raw_profile.__dict__)
        profile_data.update(
            topic_kind=classification.topic_kind,
            comparison_subtype=classification.comparison_subtype,
            comparison_mode=classification.comparison_mode,
            comparison_side_a=classification.comparison_side_a,
            comparison_side_b=classification.comparison_side_b,
            comparison_sides_confident=classification.comparison_sides_confident,
            topic_domain=classification.topic_domain,
            debate_goal=classification.debate_goal,
            topic_entities=tuple(classification.topic_entities) or raw_profile.topic_entities,
            classification_warnings=tuple(classification.classification_warnings),
            opposition_frame=classification.opposition_frame,
            research_posture=classification.research_posture,
        )
        profile = SimpleNamespace(**profile_data)
        freshness = fixture["freshness_policy"] if fixture else classification.freshness_policy_hint
        subtopic_names = self._subtopic_names(request.topic, profile)
        subtopics = [
            ResearchSubtopic(
                name=name,
                core_questions=self._questions_for_subtopic(request.topic, name),
                source_targets=SourceTargets(
                    wikipedia_anchors=self._wikipedia_anchors(request.topic, name, profile),
                    youtube_evidence_targets=3 if freshness == "stable" else 2,
                ),
            )
            for name in subtopic_names
        ]
        query_sets = self._query_sets_for_topic(request, freshness, profile)
        wikipedia_count = len(fixture["wikipedia_pages"]) if fixture else 2
        usable_videos = (
            sum(
                1 for video in fixture.get("youtube_videos", []) if video.get("transcript_segments")
            )
            if fixture
            else 10
        )
        web_count = (
            len(fixture.get("web_articles", []))
            + len(fixture.get("news_articles", []))
            + len(fixture.get("official_documents", []))
            if fixture
            else 8
        )
        feasibility = topic_feasibility_signal(
            wikipedia_count + min(web_count, 2), usable_videos + min(web_count, 4)
        )
        return ResearchPlan(
            topic_normalized=request.topic.strip(),
            primary_subject=self._primary_subject(profile, request.topic),
            comparison_target=self._comparison_target(profile),
            debate_shape=self._debate_shape(profile),
            topic_domain=classification.topic_domain,
            research_posture=classification.research_posture,
            subtopics=subtopics,
            core_questions=list(
                self._flatten(question for question in (s.core_questions for s in subtopics))
            ),
            query_sets=query_sets,
            freshness_policy=freshness,
            source_targets={
                "wikipedia_pages": 2,
                "youtube_videos": 8 if freshness == "stable" else 6,
                "youtube_channels": 4,
                "accepted_sources": 16,
                "claim_cards": 12,
                "viewpoint_cards": 6,
                "raw_candidates": 24,
                "recent_sources": 4 if freshness == "freshness-sensitive" else 2,
                "tier_ab_sources": 4,
            },
            source_family_targets={
                "reference": 1,
                "video": 2,
                "news": 2 if freshness == "freshness-sensitive" else 1,
                "official": 1 if freshness != "stable" else 0,
                "analysis": 2,
                "social": 1,
            },
            episode_arc=[
                "Open with the most surprising or contested framing.",
                "Lay down the baseline mechanics and timeline.",
                "Bring in the strongest reporting, official framing, and expert interpretation.",
                "Press the best counterargument or contradiction hard enough to create debate.",
                "Close on what still matters and what remains unresolved.",
            ],
            topic_feasibility=feasibility,  # type: ignore[arg-type]
            novelty_hook=self._novelty_hook(request.topic, profile.topic_kind, freshness),
            supportive_case=self._supportive_case(request.topic, profile.topic_kind),
            critical_case=self._critical_case(request.topic, profile),
            agreement_points=self._agreement_points(request.topic, profile),
            disagreement_points=self._disagreement_points(request.topic, profile),
        )

    @staticmethod
    def _classification_from_topic(topic: str) -> TopicClassification:
        profile = build_topic_profile(topic)
        freshness = ResearchPlanner._guess_freshness_policy(topic)
        return TopicClassification(
            raw_topic=profile.raw_topic,
            normalized_topic=profile.normalized_topic,
            topic_kind=profile.topic_kind,  # type: ignore[arg-type]
            comparison_subtype=profile.comparison_subtype,
            comparison_mode=profile.comparison_mode,
            comparison_side_a=profile.comparison_side_a,
            comparison_side_b=profile.comparison_side_b,
            comparison_sides_confident=profile.comparison_sides_confident,
            debate_goal=profile.debate_goal,
            judgment_standard=profile.debate_goal,
            intent_signals=list(profile.intent_signals),
            topic_entities=list(profile.topic_entities),
            classification_warnings=list(profile.classification_warnings),
            understanding_confidence=0.0,
            understanding_sources=[],
            intent_frame=IntentFrame(
                primary_subject=profile.comparison_side_a,
                comparison_target=profile.comparison_side_b,
                topic_entities=list(profile.topic_entities),
                comparison_mode=profile.comparison_mode,
                comparison_side_a=profile.comparison_side_a,
                comparison_side_b=profile.comparison_side_b,
                judgment_standard=profile.debate_goal,
                desired_disagreement=profile.opposition_frame,
                debate_mode=(
                    "tradeoff"
                    if profile.comparison_mode == "product_vs_class"
                    else "strict_comparison"
                    if profile.topic_kind == "comparison"
                    else "debate"
                ),
            ),
            topic_domain=profile.topic_domain,  # type: ignore[arg-type]
            freshness_policy_hint=freshness,  # type: ignore[arg-type]
            opposition_frame=profile.opposition_frame,
            research_posture=profile.research_posture,
            reasoning_notes=[],
        )

    @staticmethod
    def _guess_freshness_policy(topic: str) -> str:
        lowered = topic.lower()
        automotive_topic = any(
            marker in lowered
            for marker in ("bmw", "audi", "mercedes", "tesla", "car", "cars", "ev", "petrol")
        )
        if automotive_topic and not re.search(r"\b20\d{2}\b", lowered):
            if any(marker in lowered for marker in ("today", "breaking", "just announced")):
                return "freshness-sensitive"
            if any(
                marker in lowered for marker in ("latest", "new", "best yet", "most sophisticated")
            ):
                return "mixed"
        if any(marker in lowered for marker in _FRESHNESS_MARKERS):
            return "freshness-sensitive"
        years = {int(match) for match in re.findall(r"\b(20\d{2})\b", lowered)}
        current_year = datetime.now(UTC).year
        if years and max(years) >= current_year - 1:
            return "freshness-sensitive"
        if years or any(marker in lowered for marker in ("history", "modern", "current")):
            return "mixed"
        return "stable"

    @staticmethod
    def _subtopic_names(topic: str, profile) -> list[str]:  # noqa: ANN001
        lower = topic.lower()
        if "container" in lower and "shipping" in lower:
            return [
                "Break-bulk bottlenecks before the container",
                "The standard box and intermodal coordination",
                "Ports, cranes, and inland logistics redesign",
                "How costs, reliability, and inventory changed",
                "Why the new shipping map changed global trade",
            ]
        if "haber-bosch" in lower or ("haber" in lower and "bosch" in lower):
            return [
                "The nitrogen bottleneck before synthetic fertilizer",
                "The industrial chemistry breakthrough",
                "Why yields and food systems changed",
                "Military and industrial consequences",
                "Environmental costs and modern dependence",
            ]
        if "gps" in lower or "global positioning system" in lower:
            return [
                "Navigation and timing before GPS",
                "How satellite timing actually works",
                "Military origin and civilian diffusion",
                "What GPS changed in logistics and daily life",
                "The hidden dependencies GPS created",
            ]
        if (
            profile.topic_kind == "comparison"
            and profile.comparison_subtype == "comparison_product"
        ):
            return [
                "What is actually being compared and by what standard",
                "Engineering sophistication and platform tradeoffs",
                "Driving feel, software, and what feels like a real brand experience",
                "Ownership tradeoffs: cost, charging or fueling, and maintenance",
                "The strongest EV case, the strongest petrol case, and where the comparison breaks",
            ]
        if profile.topic_kind == "comparison":
            return [
                "Career breakout and franchise leverage",
                "Commercial visibility and mainstream reach",
                "Recognition beyond the core fandom",
                "Critical regard versus mass popularity",
                "The strongest case for each side",
            ]
        if profile.topic_kind == "brand":
            return [
                "What the brand used to signal",
                "Where the product logic changed",
                "How rivals reset expectations",
                "Why the market stopped rewarding the old strengths",
                "What would have to change for a comeback",
            ]
        if profile.topic_kind in {"normative", "current_event"}:
            return [
                "What happened and what changed most recently",
                "How officials, reporters, and observers frame the issue",
                "The deepest mechanism or incentive underneath the headline",
                "The strongest critique or counter-position",
                "What remains unresolved or contested",
            ]
        return [
            "Baseline definition and chronology",
            "Mechanism and moving parts",
            "How the system changed over time",
            "Why the biggest effects emerged where they did",
            "Misconceptions, contradictions, and what still matters",
        ]

    @staticmethod
    def _questions_for_subtopic(topic: str, subtopic: str) -> list[str]:
        return [
            f"What is the most important point about {subtopic.lower()} for {topic}?",
            f"Which high-quality sources best explain {subtopic.lower()}?",
            f"What tension, contradiction, or counterpoint makes {subtopic.lower()} interesting?",
        ]

    def _query_sets_for_topic(
        self,
        request: PodcastRequest,
        freshness: str,
        profile,
    ) -> list[QueryGroup]:  # noqa: ANN001
        topic = request.topic
        query_seed = self._query_seed(profile, topic)
        lowered = topic.lower()
        if "container" in lowered and "shipping" in lowered:
            return self._with_debate_query_sets(
                topic,
                [
                    QueryGroup(
                        intent="background",
                        queries=[
                            "containerization history explained",
                            "shipping containers global trade explained",
                            "Malcom McLean containerization overview",
                        ],
                        source_families=["reference", "analysis", "video"],
                        freshness_intent="baseline",
                    ),
                    QueryGroup(
                        intent="primary_official",
                        queries=[
                            "UNCTAD container shipping report",
                            "World Bank container port performance report",
                            "IMO container shipping report",
                        ],
                        source_families=["official", "reference", "analysis"],
                        freshness_intent="baseline",
                    ),
                    QueryGroup(
                        intent="breaking_latest",
                        queries=[
                            "container shipping trade data 2026",
                            "container shipping current market analysis",
                            "container shipping logistics latest analysis",
                        ],
                        source_families=["news", "official"],
                        freshness_intent="current",
                    ),
                    QueryGroup(
                        intent="reputable_news",
                        queries=[
                            "container shipping Reuters global trade analysis",
                            "containerization BBC global trade analysis",
                            "shipping containers Financial Times trade analysis",
                        ],
                        source_families=["news"],
                        freshness_intent="context",
                    ),
                    QueryGroup(
                        intent="expert_analysis",
                        queries=[
                            "containerization global trade deep dive",
                            "Malcom McLean containerization economics",
                            "container shipping supply chains analysis",
                        ],
                        source_families=["analysis", "video", "news"],
                        freshness_intent="context",
                    ),
                    QueryGroup(
                        intent="commentary_opinion",
                        queries=[
                            "container shipping commentary global trade opinion",
                            "containerization columnist view logistics trade",
                            "container shipping expert opinion supply chains",
                        ],
                        source_families=["analysis", "news", "video"],
                        freshness_intent="commentary",
                    ),
                    QueryGroup(
                        intent="counter_position",
                        queries=[
                            "container shipping downsides ports labor critique",
                            "containerization environmental costs analysis",
                            "container shipping bottlenecks criticism",
                        ],
                        source_families=["analysis", "news"],
                        freshness_intent="counter",
                    ),
                    QueryGroup(
                        intent="social_corroboration",
                        queries=[
                            "container shipping logistics discussion",
                            "containerization supply chain discussion",
                            "port operations container shipping posts",
                        ],
                        source_families=["social"],
                        freshness_intent="corroboration",
                    ),
                ],
                query_seed=query_seed,
            )
        if "gpt-5.4" in lowered or ("openai" in lowered and "release" in lowered):
            return self._with_debate_query_sets(
                topic,
                [
                    QueryGroup(
                        intent="background",
                        queries=[
                            "OpenAI GPT-5.4 explained",
                            "GPT-5.4 capabilities overview",
                            "GPT-5.4 model launch explained",
                        ],
                        source_families=["reference", "analysis", "video"],
                        freshness_intent="baseline",
                    ),
                    QueryGroup(
                        intent="primary_official",
                        queries=[
                            "OpenAI GPT-5.4 official announcement",
                            "OpenAI GPT-5.4 release notes",
                            "OpenAI GPT-5.4 blog",
                        ],
                        source_families=["official", "reference"],
                        freshness_intent="current",
                    ),
                    QueryGroup(
                        intent="breaking_latest",
                        queries=[
                            "OpenAI GPT-5.4 March 2026 latest updates",
                            "GPT-5.4 March 2026 breaking news",
                            "OpenAI GPT-5.4 launch March 2026",
                        ],
                        source_families=["news", "official", "social"],
                        freshness_intent="breaking",
                    ),
                    QueryGroup(
                        intent="reputable_news",
                        queries=[
                            "OpenAI GPT-5.4 Reuters March 2026",
                            "OpenAI GPT-5.4 AP News March 2026",
                            "OpenAI GPT-5.4 BBC March 2026",
                        ],
                        source_families=["news"],
                        freshness_intent="current",
                    ),
                    QueryGroup(
                        intent="expert_analysis",
                        queries=[
                            "GPT-5.4 expert analysis",
                            "OpenAI GPT-5.4 deep dive",
                            "GPT-5.4 implications analysis",
                        ],
                        source_families=["analysis", "video", "news"],
                        freshness_intent="context",
                    ),
                    QueryGroup(
                        intent="commentary_opinion",
                        queries=[
                            "GPT-5.4 opinion expert reaction",
                            "OpenAI GPT-5.4 commentary",
                            "GPT-5.4 columnist take",
                        ],
                        source_families=["analysis", "news", "video", "social"],
                        freshness_intent="commentary",
                    ),
                    QueryGroup(
                        intent="counter_position",
                        queries=[
                            "GPT-5.4 criticism",
                            "GPT-5.4 skeptics",
                            "OpenAI GPT-5.4 what critics say",
                        ],
                        source_families=["analysis", "news", "social"],
                        freshness_intent="counter",
                    ),
                    QueryGroup(
                        intent="social_corroboration",
                        queries=[
                            "GPT-5.4 social reaction",
                            "OpenAI GPT-5.4 posts",
                            "GPT-5.4 developer reaction",
                        ],
                        source_families=["social"],
                        freshness_intent="corroboration",
                    ),
                ],
                query_seed=query_seed,
            )
        if "atlantic" in lowered and "ceasefire" in lowered:
            return self._with_debate_query_sets(
                topic,
                [
                    QueryGroup(
                        intent="background",
                        queries=[
                            "Atlantic ceasefire talks explained",
                            "Atlantic ceasefire talks March 2026 overview",
                            "Atlantic ceasefire talks context",
                        ],
                        source_families=["reference", "analysis", "video"],
                        freshness_intent="baseline",
                    ),
                    QueryGroup(
                        intent="primary_official",
                        queries=[
                            "Atlantic ceasefire talks official statement",
                            "Atlantic ceasefire talks government statement",
                            "Atlantic ceasefire talks diplomatic statement",
                        ],
                        source_families=["official", "reference"],
                        freshness_intent="current",
                    ),
                    QueryGroup(
                        intent="breaking_latest",
                        queries=[
                            "Atlantic ceasefire talks March 2026 latest updates",
                            "Atlantic ceasefire talks breaking news",
                            "Atlantic ceasefire talks March 2026",
                        ],
                        source_families=["news", "official", "social"],
                        freshness_intent="breaking",
                    ),
                    QueryGroup(
                        intent="reputable_news",
                        queries=[
                            "Atlantic ceasefire talks Reuters March 2026",
                            "Atlantic ceasefire talks AP News March 2026",
                            "Atlantic ceasefire talks BBC March 2026",
                        ],
                        source_families=["news"],
                        freshness_intent="current",
                    ),
                    QueryGroup(
                        intent="expert_analysis",
                        queries=[
                            "Atlantic ceasefire talks expert analysis",
                            "Atlantic ceasefire talks deep dive",
                            "Atlantic ceasefire talks implications",
                        ],
                        source_families=["analysis", "video", "news"],
                        freshness_intent="context",
                    ),
                    QueryGroup(
                        intent="commentary_opinion",
                        queries=[
                            "Atlantic ceasefire talks commentary",
                            "Atlantic ceasefire talks opinion analysis",
                            "Atlantic ceasefire talks expert take",
                        ],
                        source_families=["analysis", "news", "video", "social"],
                        freshness_intent="commentary",
                    ),
                    QueryGroup(
                        intent="counter_position",
                        queries=[
                            "Atlantic ceasefire talks criticism",
                            "Atlantic ceasefire talks skeptics",
                            "Atlantic ceasefire talks what critics say",
                        ],
                        source_families=["analysis", "news", "social"],
                        freshness_intent="counter",
                    ),
                    QueryGroup(
                        intent="social_corroboration",
                        queries=[
                            "Atlantic ceasefire talks social reaction",
                            "Atlantic ceasefire talks eyewitness posts",
                            "Atlantic ceasefire talks reaction posts",
                        ],
                        source_families=["social"],
                        freshness_intent="corroboration",
                    ),
                ],
                query_seed=query_seed,
            )
        if (
            profile.topic_kind == "comparison"
            and profile.comparison_subtype == "comparison_product"
        ):
            side_a = profile.comparison_side_a or "the named product"
            side_b = profile.comparison_side_b or "the comparison class"
            angle = request.angle or ""
            return self._with_debate_query_sets(
                topic,
                [
                    QueryGroup(
                        intent="background",
                        queries=[
                            f"{side_a} review",
                            f"{side_a} specs",
                            f"{side_a} vs {side_b} overview",
                        ],
                        source_families=["reference", "analysis", "video"],
                        freshness_intent="baseline",
                    ),
                    QueryGroup(
                        intent="primary_official",
                        queries=[
                            f"{side_a} official specs",
                            f"{side_a} official BMW announcement",
                            f"{side_a} technical details official",
                        ],
                        source_families=["official", "reference"],
                        freshness_intent=(
                            "current" if freshness == "freshness-sensitive" else "baseline"
                        ),
                    ),
                    QueryGroup(
                        intent="breaking_latest",
                        queries=[
                            f"{side_a} latest review 2026",
                            f"{side_a} latest updates",
                            f"{side_a} latest news vs {side_b}",
                        ],
                        source_families=["news", "official", "social"],
                        freshness_intent="breaking",
                    ),
                    QueryGroup(
                        intent="reputable_news",
                        queries=[
                            f"{side_a} Reuters review",
                            f"{side_a} Autocar review",
                            f"{side_a} What Car review",
                        ],
                        source_families=["news"],
                        freshness_intent="current" if freshness != "stable" else "context",
                    ),
                    QueryGroup(
                        intent="expert_analysis",
                        queries=[
                            f"{side_a} vs {side_b} engineering analysis",
                            f"{side_a} software drivetrain packaging deep dive",
                            f"{side_a} vs petrol BMW analysis {angle}".strip(),
                        ],
                        source_families=["analysis", "video", "news"],
                        freshness_intent="context",
                    ),
                    QueryGroup(
                        intent="commentary_opinion",
                        queries=[
                            f"{side_a} opinion feels like a real BMW",
                            f"{side_a} vs {side_b} commentary",
                            f"{side_a} expert take {angle}".strip(),
                        ],
                        source_families=["analysis", "news", "video", "social"],
                        freshness_intent="commentary",
                    ),
                    QueryGroup(
                        intent="counter_position",
                        queries=[
                            f"{side_a} criticism",
                            f"why drivers prefer {side_b}",
                            f"{side_a} skeptics what critics say",
                        ],
                        source_families=["analysis", "news", "social"],
                        freshness_intent="counter",
                    ),
                    QueryGroup(
                        intent="social_corroboration",
                        queries=[
                            f"{side_a} owner reaction",
                            f"{side_a} vs petrol BMW discussion",
                            f"{side_a} enthusiast reaction",
                        ],
                        source_families=["social"],
                        freshness_intent="corroboration",
                    ),
                ],
                query_seed=side_a,
            )
        current_month = datetime.now(UTC).strftime("%B %Y")
        latest_suffix = (
            f"{current_month} latest" if freshness == "freshness-sensitive" else "overview"
        )
        query_seed = self._query_seed(profile, topic)
        return self._with_debate_query_sets(
            topic,
            [
                QueryGroup(
                    intent="background",
                    queries=[
                        f"{query_seed} background",
                        f"{query_seed} explained",
                        f"{query_seed} {latest_suffix}",
                    ],
                    source_families=["reference", "analysis", "video"],
                    freshness_intent="baseline",
                ),
                QueryGroup(
                    intent="primary_official",
                    queries=[
                        f"{query_seed} official statement",
                        f"{query_seed} release notes",
                        f"{query_seed} government report",
                    ],
                    source_families=["official", "reference"],
                    freshness_intent="current"
                    if freshness == "freshness-sensitive"
                    else "baseline",
                ),
                QueryGroup(
                    intent="breaking_latest",
                    queries=[
                        f"{query_seed} breaking news",
                        f"{query_seed} latest updates",
                        f"{query_seed} {latest_suffix}",
                    ],
                    source_families=["news", "official", "social"],
                    freshness_intent="breaking",
                ),
                QueryGroup(
                    intent="reputable_news",
                    queries=[
                        f"{query_seed} Reuters analysis",
                        f"{query_seed} AP News",
                        f"{query_seed} BBC analysis",
                    ],
                    source_families=["news"],
                    freshness_intent="current" if freshness != "stable" else "context",
                ),
                QueryGroup(
                    intent="expert_analysis",
                    queries=[
                        f"{query_seed} expert analysis",
                        f"{query_seed} deep dive",
                        f"{query_seed} implications",
                    ],
                    source_families=["analysis", "video", "news"],
                    freshness_intent="context",
                ),
                QueryGroup(
                    intent="commentary_opinion",
                    queries=[
                        f"{query_seed} opinion",
                        f"{query_seed} commentary",
                        f"{query_seed} expert take",
                    ],
                    source_families=["analysis", "news", "video", "social"],
                    freshness_intent="commentary",
                ),
                QueryGroup(
                    intent="counter_position",
                    queries=[
                        f"{query_seed} criticism",
                        f"{query_seed} skeptics",
                        f"{query_seed} what critics say",
                    ],
                    source_families=["analysis", "news", "social"],
                    freshness_intent="counter",
                ),
                QueryGroup(
                    intent="social_corroboration",
                    queries=[
                        f"{query_seed} eyewitness",
                        f"{query_seed} reaction",
                        f"{query_seed} social posts",
                    ],
                    source_families=["social"],
                    freshness_intent="corroboration",
                ),
            ],
            query_seed=query_seed,
        )

    @staticmethod
    def _wikipedia_anchors(topic: str, subtopic: str, profile) -> list[str]:  # noqa: ANN001
        del subtopic
        anchors: list[str] = []
        primary_subject = ResearchPlanner._primary_subject(profile, topic)
        comparison_target = ResearchPlanner._comparison_target(profile)
        if primary_subject:
            anchors.append(primary_subject)
        if comparison_target and getattr(profile, "comparison_mode", None) != "product_vs_class":
            anchors.append(comparison_target)
        if not anchors and getattr(profile, "primary_entities", ()):
            anchors.extend(list(profile.primary_entities[:2]))
        if not anchors and getattr(profile, "core_terms", ()):
            anchors.append(" ".join(profile.core_terms[:4]))
        return list(
            dict.fromkeys(anchor.strip() for anchor in anchors if anchor and anchor.strip())
        )

    @staticmethod
    def _primary_subject(profile, topic: str) -> str | None:  # noqa: ANN001
        subject = getattr(profile, "comparison_side_a", None)
        if subject:
            return subject
        lowered = topic.lower()
        if "bmw" in lowered and "ix3" in lowered:
            return "BMW iX3"
        entities = list(
            getattr(profile, "topic_entities", ()) or getattr(profile, "primary_entities", ())
        )
        return entities[0] if entities else None

    @staticmethod
    def _comparison_target(profile) -> str | None:  # noqa: ANN001
        return getattr(profile, "comparison_side_b", None)

    @staticmethod
    def _debate_shape(profile) -> str:  # noqa: ANN001
        if getattr(profile, "comparison_mode", None) == "product_vs_class":
            return "product review with comparative tradeoffs"
        if getattr(profile, "topic_kind", None) == "comparison":
            return "strict side-by-side comparison"
        if getattr(profile, "topic_kind", None) == "current_event":
            return "current-event explainer"
        if getattr(profile, "topic_kind", None) == "brand":
            return "brand thesis"
        return "debate explainer"

    @staticmethod
    def _query_seed(profile, topic: str) -> str:  # noqa: ANN001
        primary_subject = ResearchPlanner._primary_subject(profile, topic)
        if primary_subject:
            return primary_subject
        core_terms = list(getattr(profile, "core_terms", ()) or ())
        if core_terms:
            return " ".join(core_terms[:5])
        tokens = re.findall(r"[a-z0-9]+", topic.lower())
        return " ".join(tokens[:5]) if tokens else topic

    @staticmethod
    def _novelty_hook(topic: str, topic_kind: str, freshness: str) -> str:
        if freshness == "freshness-sensitive":
            return (
                f"The interesting angle is not just what happened in {topic}, but where "
                "official framing, reported facts, expert interpretation, "
                "and public reaction stop lining up."
            )
        if topic_kind == "comparison":
            return (
                "The interesting angle is whether the same comparison still holds once "
                "you define the right standard and expose the tradeoffs."
            )
        if topic_kind == "brand":
            return (
                "The interesting angle is that brand decline usually looks cosmetic "
                "long after the deeper market logic has already shifted."
            )
        return (
            "The interesting angle is to build enough material that the episode can "
            "argue, not just summarize."
        )

    @staticmethod
    def _supportive_case(topic: str, topic_kind: str) -> str:
        if topic_kind == "comparison":
            return (
                "Build the strongest substantive case for each side before judging the comparison."
            )
        if topic_kind in {"current_event", "normative", "brand"}:
            return (
                f"Build the strongest case in favor of the main affirmative framing around {topic}."
            )
        return f"Build the strongest case that {topic} mattered more than people casually assume."

    @staticmethod
    def _critical_case(topic: str, profile) -> str:  # noqa: ANN001
        if (
            profile.topic_kind == "comparison"
            and profile.comparison_subtype == "comparison_product"
        ):
            return (
                "Build the strongest challenge to the comparison itself, including where "
                "different standards of driving feel, sophistication, and ownership make the "
                "result look different."
            )
        if profile.topic_kind == "comparison":
            return (
                "Build the strongest challenge to each side's claim, including where "
                "the comparison itself gets misleading."
            )
        if profile.topic_kind in {"current_event", "normative", "brand"}:
            return f"Build the strongest critical case against the dominant framing of {topic}."
        return (
            f"Build the strongest case that {topic} is overstated, came with real costs, "
            "or is interpreted too neatly."
        )

    @staticmethod
    def _agreement_points(topic: str, profile) -> list[str]:  # noqa: ANN001
        if (
            profile.topic_kind == "comparison"
            and profile.comparison_subtype == "comparison_product"
        ):
            return [
                "What both sides would accept as the factual baseline on specs, "
                "packaging, and performance.",
                "Which tradeoffs are real regardless of whether the listener prefers EV or petrol.",
            ]
        if profile.topic_kind == "comparison":
            return [
                "What both sides would agree counts as a fair comparison baseline.",
                "Which facts about both entities are not seriously disputed.",
            ]
        if profile.topic_kind in {"current_event", "normative", "brand"}:
            return [
                f"Which baseline facts about {topic} serious sources broadly agree on.",
                "Where supporters and critics still overlap on the stakes or mechanism.",
            ]
        return [
            f"Which baseline facts about {topic} are repeated across serious sources.",
            "Where advocates and skeptics still overlap on the mechanism or consequence.",
        ]

    @staticmethod
    def _disagreement_points(topic: str, profile) -> list[str]:  # noqa: ANN001
        if (
            profile.topic_kind == "comparison"
            and profile.comparison_subtype == "comparison_product"
        ):
            return [
                "Where the comparison turns on different definitions of sophistication, "
                "BMW-ness, and daily usability.",
                "Whether engineering progress or emotional driving feel should decide the winner.",
            ]
        if profile.topic_kind == "comparison":
            return [
                (
                    "Where the comparison turns on different definitions of success, "
                    "scale, or visibility."
                ),
                "What the strongest unresolved disagreement is between the two cases.",
            ]
        if profile.topic_kind in {"current_event", "normative", "brand"}:
            return [
                f"Where serious sources most sharply disagree about {topic}.",
                "Which costs, tradeoffs, or incentives create the real fault lines.",
            ]
        return [
            f"Where serious sources disagree about the importance or consequences of {topic}.",
            "Which costs, limits, or unintended consequences complicate the dominant story.",
        ]

    def _with_debate_query_sets(
        self,
        topic: str,
        groups: list[QueryGroup],
        *,
        query_seed: str | None = None,
    ) -> list[QueryGroup]:
        seed = query_seed or topic
        intents = {group.intent for group in groups}
        if "supportive_case" not in intents:
            groups.append(
                QueryGroup(
                    intent="supportive_case",
                    queries=[
                        f"{seed} why it mattered",
                        f"{seed} strongest case for",
                        f"{seed} benefits significance analysis",
                    ],
                    source_families=["analysis", "news", "video"],
                    freshness_intent="supportive",
                )
            )
        if "agreement_consensus" not in intents:
            groups.append(
                QueryGroup(
                    intent="agreement_consensus",
                    queries=[
                        f"{seed} what experts agree on",
                        f"{seed} consensus facts",
                        f"{seed} baseline agreement",
                    ],
                    source_families=["reference", "official", "analysis"],
                    freshness_intent="consensus",
                )
            )
        if "disagreement_faultlines" not in intents:
            groups.append(
                QueryGroup(
                    intent="disagreement_faultlines",
                    queries=[
                        f"{seed} core disagreement",
                        f"{seed} debate fault lines",
                        f"{seed} competing interpretations",
                    ],
                    source_families=["analysis", "news", "video", "social"],
                    freshness_intent="disagreement",
                )
            )
        return groups

    @staticmethod
    def _flatten(items: Iterable[list[str]]) -> list[str]:
        flattened: list[str] = []
        for group in items:
            flattened.extend(group)
        return flattened

    def _model_name(self, mode: str) -> str | None:
        if self.text_provider is None:
            return None
        resolver = getattr(self.text_provider, "_resolve_model_name", None)
        if callable(resolver):
            return str(resolver(mode))
        return None

    @staticmethod
    def _fallback_reason() -> str:
        return "Model planning disabled or unavailable."
