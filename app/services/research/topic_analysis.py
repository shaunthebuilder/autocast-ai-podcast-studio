from __future__ import annotations

import re
from dataclasses import dataclass

_STOPWORDS = {
    "about",
    "against",
    "also",
    "an",
    "and",
    "are",
    "because",
    "been",
    "being",
    "between",
    "but",
    "can",
    "change",
    "changed",
    "car",
    "cars",
    "did",
    "does",
    "fair",
    "from",
    "got",
    "global",
    "have",
    "how",
    "into",
    "its",
    "just",
    "lost",
    "loose",
    "market",
    "not",
    "or",
    "our",
    "out",
    "pulled",
    "should",
    "sheen",
    "that",
    "the",
    "their",
    "them",
    "they",
    "this",
    "was",
    "what",
    "why",
    "who",
}
_NORMATIVE_MARKERS = (
    "is it fair",
    "who is right",
    "should ",
    "was it right",
    "is it justified",
    "did x deserve",
)
_CURRENT_EVENT_MARKERS = (
    "war",
    "conflict",
    "crisis",
    "protest",
    "invasion",
    "election",
    "ceasefire",
    "attack",
)
_MONTH_MARKERS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_RECENT_RELEASE_MARKERS = (
    "release",
    "released",
    "launch",
    "launch notes",
    "update",
    "updates",
    "rollout",
    "announced",
)
_BRAND_MARKERS = (
    "brand",
    "company",
    "market",
    "luxury",
    "product",
    "sales",
    "pricing",
    "design",
)
_COMPARISON_MARKERS = (
    " vs ",
    " versus ",
    " or ",
    " better than ",
    " worse than ",
    " superior to ",
)
_COMPARISON_AXIS_MARKERS = (
    "more famous",
    "bigger star",
    "bigger hits",
    "better actor",
    "more popular",
    "box office",
    "commercial success",
    "recognition",
)
_AUTOMOTIVE_SUPERLATIVE_MARKERS = (
    "best",
    "best yet",
    "most sophisticated",
    "ever made",
    "ever built",
    "over the years",
    "yet",
)
_MECHANISM_MARKERS = (
    "because",
    "therefore",
    "which meant",
    "allowed",
    "forced",
    "made it possible",
    "reduced",
    "increased",
    "shifted",
    "repositioned",
)
_DISTRACTOR_MARKERS = (
    "movie",
    "film",
    "priest",
    "album",
    "song",
    "opera",
    "trailer",
    "character",
    "net worth",
    "lyrics",
    "docker",
    "kubernetes",
    "software container",
    "container home",
    "container homes",
)
_ENTERTAINMENT_CONTEXT_MARKERS = (
    "actor",
    "actors",
    "actress",
    "actresses",
    "movie",
    "movies",
    "film",
    "films",
    "celebrity",
    "celebrities",
    "box office",
    "franchise",
    "hollywood",
)
_GENERIC_ENTITY_WORDS = {
    "Who",
    "What",
    "Why",
    "How",
    "When",
    "Which",
    "Is",
    "Are",
}
_SHORT_KEEPERS = {"gpt", "ai"}
_AUDIENCE_NOUNS = {
    "enthusiast",
    "enthusiasts",
    "fan",
    "fans",
    "investor",
    "investors",
    "critic",
    "critics",
    "driver",
    "drivers",
    "buyer",
    "buyers",
    "owner",
    "owners",
    "audience",
    "viewer",
    "viewers",
}
_GENERIC_PRODUCT_SIDES = {
    "bmw car",
    "bmw cars",
    "car enthusiasts",
    "enthusiasts",
    "drivers",
    "fans",
    "critics",
}


@dataclass(frozen=True)
class TopicProfile:
    raw_topic: str
    normalized_topic: str
    topic_kind: str
    comparison_subtype: str | None
    comparison_mode: str | None
    comparison_side_a: str | None
    comparison_side_b: str | None
    comparison_sides_confident: bool
    debate_goal: str
    intent_signals: tuple[str, ...]
    topic_entities: tuple[str, ...]
    classification_warnings: tuple[str, ...]
    topic_domain: str
    core_terms: tuple[str, ...]
    entity_terms: tuple[str, ...]
    primary_entities: tuple[str, ...]
    comparison_axis: tuple[str, ...]
    tricky_topic: bool
    opposition_frame: str
    research_posture: str


def build_topic_profile(
    topic: str,
    *,
    audience: str | None = None,
    angle: str | None = None,
) -> TopicProfile:
    original = " ".join(topic.split()).strip()
    lowered = original.lower()
    normalized = lowered
    for marker in _NORMATIVE_MARKERS:
        if normalized.startswith(marker):
            normalized = normalized[len(marker) :].strip(" ?")
            break
    normalized = normalized.removeprefix("why did ").removeprefix("why does ").strip(" ?")
    primary_entities_list = _extract_primary_entities(original)
    automotive_product = _extract_product_name(original)
    if automotive_product and automotive_product not in primary_entities_list:
        primary_entities_list.insert(0, automotive_product)
    primary_entities = tuple(primary_entities_list)
    comparison_axis = tuple(_extract_comparison_axis(original))
    comparison_topic = _is_comparison_topic(original, primary_entities, comparison_axis)
    topic_kind = "generic"
    if comparison_topic:
        topic_kind = "comparison"
    elif any(marker in lowered for marker in _NORMATIVE_MARKERS):
        topic_kind = "normative"
    elif any(marker in lowered for marker in _RECENT_RELEASE_MARKERS) and re.search(
        r"\b20\d{2}\b",
        lowered,
    ):
        topic_kind = "current_event"
    elif any(marker in lowered for marker in _CURRENT_EVENT_MARKERS) and re.search(
        r"\b20\d{2}\b",
        lowered,
    ):
        topic_kind = "current_event"
    elif any(marker in lowered for marker in _BRAND_MARKERS) or _has_named_entity(original):
        topic_kind = "brand"
    elif len(_extract_terms(normalized)) >= 3:
        topic_kind = "canonical"
    tricky_topic = topic_kind in {"brand", "current_event", "normative", "comparison"}
    topic_domain = _infer_topic_domain(original, lowered, topic_kind)
    comparison_subtype, comparison_mode = _comparison_shape(
        original,
        lowered,
        topic_domain,
        topic_kind,
    )
    comparison_side_a, comparison_side_b, comparison_sides_confident = _comparison_sides(
        original,
        lowered,
        topic_domain,
        topic_kind,
        comparison_mode,
        primary_entities,
    )
    topic_entities = tuple(
        entity
        for entity in (
            (
                comparison_side_a,
                comparison_side_b,
            )
            if comparison_side_a or comparison_side_b
            else primary_entities
        )
        if entity
    )
    classification_warnings = tuple(
        _classification_warnings(
            topic=original,
            comparison_mode=comparison_mode,
            comparison_side_a=comparison_side_a,
            comparison_side_b=comparison_side_b,
            audience=audience,
            angle=angle,
        )
    )
    comparison_sides_confident = comparison_sides_confident and not classification_warnings
    if not comparison_sides_confident:
        topic_entities = primary_entities
    terms = tuple(_extract_terms(normalized))
    entity_terms = tuple(
        _extract_entity_terms(
            original,
            terms,
            primary_entities,
            comparison_sides=topic_entities,
        )
    )
    debate_goal = _debate_goal(
        original,
        lowered,
        topic_domain,
        topic_kind,
        comparison_mode,
        comparison_side_a,
        comparison_side_b,
    )
    intent_signals = tuple(
        _intent_signals(
            lowered,
            topic_domain,
            topic_kind,
            comparison_mode,
            comparison_side_a,
            comparison_side_b,
        )
    )
    return TopicProfile(
        raw_topic=original,
        normalized_topic=normalized or lowered,
        topic_kind=topic_kind,
        comparison_subtype=comparison_subtype,
        comparison_mode=comparison_mode,
        comparison_side_a=comparison_side_a,
        comparison_side_b=comparison_side_b,
        comparison_sides_confident=comparison_sides_confident,
        debate_goal=debate_goal,
        intent_signals=intent_signals,
        topic_entities=topic_entities,
        classification_warnings=classification_warnings,
        topic_domain=topic_domain,
        core_terms=terms,
        entity_terms=entity_terms,
        primary_entities=primary_entities,
        comparison_axis=comparison_axis,
        tricky_topic=tricky_topic,
        opposition_frame=_opposition_frame(topic_kind),
        research_posture=_research_posture(topic_domain, topic_kind),
    )


def text_term_set(text: str) -> set[str]:
    return set(_extract_terms(text))


def overlap_ratio(left: set[str], right: set[str]) -> float:
    if not left:
        return 0.0
    matches = 0
    for left_term in left:
        if any(
            right_term == left_term
            or right_term.startswith(left_term)
            or left_term.startswith(right_term)
            for right_term in right
        ):
            matches += 1
    return matches / len(left)


def mechanism_signal(text: str) -> float:
    lowered = text.lower()
    matches = sum(1 for marker in _MECHANISM_MARKERS if marker in lowered)
    return min(matches / 2.0, 1.0)


def distractor_penalty(text: str) -> float:
    lowered = text.lower()
    matches = sum(1 for marker in _DISTRACTOR_MARKERS if marker in lowered)
    return min(matches * 0.22, 0.66)


def current_event_focus_score(topic_profile: TopicProfile, text: str) -> float:
    if topic_profile.topic_kind != "current_event":
        return 0.0
    lowered_topic = topic_profile.raw_topic.lower()
    lowered_text = text.lower()
    score = 0.0
    if any(marker in lowered_topic for marker in _RECENT_RELEASE_MARKERS):
        if any(marker in lowered_text for marker in _RECENT_RELEASE_MARKERS):
            score += 0.5
        else:
            score -= 0.18
    years = re.findall(r"\b20\d{2}\b", lowered_topic)
    if years:
        if any(year in lowered_text for year in years):
            score += 0.18
        else:
            score -= 0.05
    months = [month for month in _MONTH_MARKERS if month in lowered_topic]
    if months and any(month in lowered_text for month in months):
        score += 0.12
    entity_mentions = sum(
        1 for entity in topic_profile.primary_entities if entity and entity.lower() in lowered_text
    )
    if entity_mentions:
        score += min(entity_mentions * 0.08, 0.16)
    return max(-0.3, min(score, 1.0))


def comparison_entity_mentions(text: str, entities: tuple[str, ...]) -> tuple[str, ...]:
    lowered = text.lower()
    mentions: list[str] = []
    for entity in entities:
        normalized = entity.lower()
        if normalized == "bmw ix3":
            if "bmw" in lowered and "ix3" in lowered:
                mentions.append(entity)
                continue
        if normalized in {"bmw petrol cars", "bmw ice cars", "bmw diesel cars", "bmw gas cars"}:
            if "bmw" in lowered and any(
                marker in lowered for marker in ("petrol", "gas", "ice", "diesel")
            ):
                mentions.append(entity)
                continue
        entity_terms = [term for term in re.findall(r"[a-z0-9]+", normalized) if term]
        if entity_terms and all(term in lowered for term in entity_terms):
            mentions.append(entity)
            continue
        if len(entity_terms) >= 2 and entity_terms[-1] in lowered:
            mentions.append(entity)
    return tuple(mentions)


def entertainment_context_score(text: str) -> float:
    lowered = text.lower()
    matches = sum(1 for marker in _ENTERTAINMENT_CONTEXT_MARKERS if marker in lowered)
    return min(matches * 0.2, 1.0)


def _extract_terms(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [
        token
        for token in tokens
        if (len(token) >= 4 or token in _SHORT_KEEPERS) and token not in _STOPWORDS
    ]


def _extract_entity_terms(
    original: str,
    core_terms: tuple[str, ...],
    primary_entities: tuple[str, ...],
    *,
    comparison_sides: tuple[str, ...] = (),
) -> list[str]:
    comparison_terms = [
        token
        for entity in comparison_sides
        for token in re.findall(r"[a-z0-9]+", entity.lower())
        if len(token) >= 2 and token not in _STOPWORDS and token not in _AUDIENCE_NOUNS
    ]
    if comparison_terms:
        return list(dict.fromkeys(comparison_terms))[:8]
    if primary_entities:
        primary_terms = [
            token
            for entity in primary_entities
            for token in re.findall(r"[a-z0-9]+", entity.lower())
            if len(token) >= 4 and token not in _STOPWORDS
        ]
        if primary_terms:
            return list(dict.fromkeys(primary_terms))[:6]
    titled = [token.lower() for token in re.findall(r"\b[A-Z][a-zA-Z0-9]+\b", original)]
    filtered = [token for token in titled if len(token) >= 4 and token not in _STOPWORDS]
    if filtered:
        return filtered[:3]
    return list(core_terms[:2])


def _has_named_entity(original: str) -> bool:
    titled_tokens = [
        token
        for token in re.findall(r"\b[A-Z][a-zA-Z0-9]+\b", original)
        if token not in _GENERIC_ENTITY_WORDS
    ]
    return len(titled_tokens) >= 1


def _extract_primary_entities(original: str) -> list[str]:
    candidates = [
        chunk.strip()
        for chunk in re.findall(
            r"\b(?:[A-Z][a-zA-Z'’.-]+(?:\s+[A-Z][a-zA-Z'’.-]+)+)\b",
            original,
        )
    ]
    filtered = [chunk for chunk in candidates if chunk.split()[0] not in _GENERIC_ENTITY_WORDS]
    deduped: list[str] = []
    for chunk in filtered:
        if chunk not in deduped:
            deduped.append(chunk)
    if len(deduped) >= 2:
        return deduped[:4]
    comparison_split = re.split(r"\b(?:vs\.?|versus|or)\b", original)
    for part in comparison_split:
        tokens = [
            token
            for token in re.findall(r"\b[A-Z][a-zA-Z0-9'’.-]+\b", part)
            if token not in _GENERIC_ENTITY_WORDS
        ]
        if tokens:
            candidate = " ".join(tokens[:2]).strip()
            if candidate and candidate not in deduped:
                deduped.append(candidate)
    return deduped[:4]


def _extract_comparison_axis(original: str) -> list[str]:
    lowered = original.lower()
    markers = [marker for marker in _COMPARISON_AXIS_MARKERS if marker in lowered]
    if markers:
        return markers[:4]
    generic_terms = [
        token
        for token in re.findall(r"[a-z0-9]+", lowered)
        if token in {"famous", "star", "hits", "popular", "recognition", "success"}
    ]
    return list(dict.fromkeys(generic_terms))[:4]


def _is_comparison_topic(
    original: str,
    primary_entities: tuple[str, ...],
    comparison_axis: tuple[str, ...],
) -> bool:
    lowered = original.lower()
    automotive_product = _extract_product_name(original)
    has_comparison_marker = any(marker in lowered for marker in _COMPARISON_MARKERS)
    if len(primary_entities) >= 2 and has_comparison_marker:
        return True
    if len(primary_entities) >= 2 and comparison_axis:
        return True
    if automotive_product and any(marker in lowered for marker in _AUTOMOTIVE_SUPERLATIVE_MARKERS):
        return True
    if any(marker in lowered for marker in (" better than ", " worse than ", " than ")) and any(
        marker in lowered
        for marker in (" car", " cars", " ev", " petrol", " ice", " suv", " sedan")
    ):
        return True
    return False


def _opposition_frame(topic_kind: str) -> str:
    if topic_kind == "comparison":
        return "best case for each side, plus where the comparison breaks down"
    if topic_kind in {"current_event", "normative", "brand"}:
        return (
            "supporters versus critics, official framing versus opposition, and best "
            "case versus strongest challenge"
        )
    return (
        "significance versus limits, costs, tradeoffs, unintended consequences, or "
        "competing interpretations"
    )


def _infer_topic_domain(original: str, lowered: str, topic_kind: str) -> str:
    del original
    if any(marker in lowered for marker in ("bmw", "audi", "car", "cars", "automotive", "ev")):
        return "automotive"
    if any(marker in lowered for marker in ("gpt", "ai", "model", "software", "app", "release")):
        return "technology"
    if any(
        marker in lowered
        for marker in ("shipping", "logistics", "supply chain", "trade", "port", "container")
    ):
        return "industry"
    if any(
        marker in lowered
        for marker in ("war", "ceasefire", "diplomacy", "election", "government", "military")
    ):
        return "geopolitics"
    if any(marker in lowered for marker in ("policy", "law", "regulation", "tariff")):
        return "policy"
    if any(
        marker in lowered
        for marker in ("brand", "company", "market", "sales", "pricing", "consumer")
    ):
        return "business"
    if any(
        marker in lowered
        for marker in ("science", "chemistry", "physics", "fertilizer", "nitrogen", "biology")
    ):
        return "science"
    if any(marker in lowered for marker in _ENTERTAINMENT_CONTEXT_MARKERS):
        return "entertainment"
    if topic_kind == "canonical" and any(marker in lowered for marker in ("history", "changed")):
        return "history"
    return "general"


def _research_posture(topic_domain: str, topic_kind: str) -> str:
    if topic_domain == "technology":
        return (
            "Track release facts, product capabilities, official framing, skepticism, "
            "and second-order effects."
        )
    if topic_domain == "industry":
        return (
            "Prioritize mechanism, operating constraints, cost shifts, incentives, and "
            "downstream effects."
        )
    if topic_domain == "geopolitics":
        return (
            "Separate confirmed events from official claims, reporter synthesis, and "
            "contested interpretations."
        )
    if topic_domain in {"business", "automotive"}:
        return (
            "Focus on product shifts, competitive pressure, stakeholder incentives, and "
            "why perception diverged from fundamentals."
        )
    if topic_domain == "science":
        return "Prioritize mechanism, evidence quality, and disputes about interpretation."
    if topic_domain == "entertainment":
        return (
            "Separate measurable reach from reputation, cultural presence, and audience perception."
        )
    if topic_kind == "comparison":
        return "Build fair baselines first, then test each side's strongest case and rebuttal."
    if topic_kind == "current_event":
        return "Anchor the timeline first, then map consensus, disputes, and live unknowns."
    return "Build a relevance-first dossier with mechanisms, tradeoffs, and competing frames."


def _comparison_shape(
    original: str,
    lowered: str,
    topic_domain: str,
    topic_kind: str,
) -> tuple[str | None, str | None]:
    if topic_kind != "comparison":
        return None, None
    if topic_domain == "entertainment":
        return "comparison_entertainment", "entity_vs_entity"
    if topic_domain == "automotive":
        if any(
            marker in lowered
            for marker in (
                " petrol",
                " gas",
                " ice ",
                "diesel",
                "petrol cars",
                "ice cars",
                "gas cars",
            )
        ):
            return "comparison_product", "product_vs_class"
        if _extract_product_name(original) and any(
            marker in lowered for marker in _AUTOMOTIVE_SUPERLATIVE_MARKERS
        ):
            return "comparison_product", "product_vs_class"
        return "comparison_product", "product_vs_product"
    if topic_domain in {"technology", "business"}:
        if any(
            marker in lowered
            for marker in (
                " market",
                " incumbents",
                " legacy",
                " alternatives",
                " competitors",
            )
        ):
            return "comparison_product", "product_vs_class"
        return "comparison_product", "product_vs_product"
    if topic_domain == "geopolitics":
        return "comparison_current_event", "frame_vs_frame"
    return "comparison_generic", "entity_vs_entity"


def _comparison_sides(
    original: str,
    lowered: str,
    topic_domain: str,
    topic_kind: str,
    comparison_mode: str | None,
    primary_entities: tuple[str, ...],
) -> tuple[str | None, str | None, bool]:
    if topic_kind != "comparison":
        return None, None, False
    if topic_domain == "automotive" and comparison_mode == "product_vs_class":
        side_a = _extract_product_name(original) or "the named product"
        side_b = _extract_automotive_comparison_class(lowered)
        valid = side_a != "the named product" and _valid_comparison_side(side_b)
        return side_a, side_b, valid
    if topic_domain == "automotive" and primary_entities:
        unique = list(dict.fromkeys(primary_entities))
        if len(unique) >= 2:
            valid = _valid_comparison_side(unique[0]) and _valid_comparison_side(unique[1])
            return unique[0], unique[1], valid
    if len(primary_entities) >= 2:
        valid = _valid_comparison_side(primary_entities[0]) and _valid_comparison_side(
            primary_entities[1]
        )
        return primary_entities[0], primary_entities[1], valid
    return None, None, False


def _extract_product_name(original: str) -> str | None:
    lowered = original.lower()
    if "bmw" in lowered and "ix3" in lowered:
        return "BMW iX3"
    match = re.search(
        r"\b(BMW(?:'s)?\s+iX3|Audi\s+\w+|Mercedes(?:-Benz)?\s+\w+|Tesla\s+\w+)\b",
        original,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    product = match.group(1)
    normalized = " ".join(product.replace("-", " ").replace("'s", "").split())
    return normalized


def _extract_automotive_comparison_class(lowered: str) -> str:
    if "bmw" in lowered and any(
        marker in lowered
        for marker in (
            "best bmw",
            "best of what we have seen from bmw",
            "ever made",
            "over the years",
            "past bmw",
            "older bmw",
            "legacy bmw",
        )
    ):
        return "BMW petrol cars"
    if "petrol" in lowered:
        return "BMW petrol cars" if "bmw" in lowered else "petrol cars"
    if "ice" in lowered:
        return "BMW ICE cars" if "bmw" in lowered else "ICE cars"
    if "diesel" in lowered:
        return "BMW diesel cars" if "bmw" in lowered else "diesel cars"
    if "gas" in lowered:
        return "BMW gas cars" if "bmw" in lowered else "gas cars"
    if "bmw" in lowered and any(marker in lowered for marker in ("car", "cars", "yet")):
        return "BMW petrol cars"
    return "the comparison class"


def _valid_comparison_side(side: str | None) -> bool:
    if not side:
        return False
    lowered = " ".join(side.lower().split())
    if lowered in _GENERIC_PRODUCT_SIDES:
        return False
    tokens = [token for token in re.findall(r"[a-z0-9]+", lowered) if token]
    if not tokens:
        return False
    if all(token in _AUDIENCE_NOUNS for token in tokens):
        return False
    return True


def _classification_warnings(
    *,
    topic: str,
    comparison_mode: str | None,
    comparison_side_a: str | None,
    comparison_side_b: str | None,
    audience: str | None,
    angle: str | None,
) -> list[str]:
    warnings: list[str] = []
    topic_lower = topic.lower()
    audience_lower = (audience or "").lower()
    angle_lower = (angle or "").lower()
    if comparison_mode and not _valid_comparison_side(comparison_side_a):
        warnings.append("comparison_side_a_invalid")
    if comparison_mode and not _valid_comparison_side(comparison_side_b):
        warnings.append("comparison_side_b_invalid")
    if comparison_side_a and audience_lower and comparison_side_a.lower() in audience_lower:
        warnings.append("comparison_side_audience_leak")
    if comparison_side_b and audience_lower and comparison_side_b.lower() in audience_lower:
        warnings.append("comparison_side_audience_leak")
    if (
        comparison_side_a
        and comparison_side_a.lower() not in topic_lower
        and comparison_side_a.lower() in angle_lower
    ):
        warnings.append("comparison_side_angle_leak")
    if (
        comparison_side_b
        and comparison_side_b.lower() not in topic_lower
        and comparison_side_b.lower() in angle_lower
    ):
        warnings.append("comparison_side_angle_leak")
    return list(dict.fromkeys(warnings))


def _debate_goal(
    original: str,
    lowered: str,
    topic_domain: str,
    topic_kind: str,
    comparison_mode: str | None,
    comparison_side_a: str | None,
    comparison_side_b: str | None,
) -> str:
    del original
    if topic_domain == "automotive" and comparison_mode == "product_vs_class":
        return (
            f"Test whether {comparison_side_a or 'the named EV'} is more sophisticated, more "
            f"BMW-like, or a better ownership proposition than "
            f"{comparison_side_b or 'petrol cars'}."
        )
    if topic_kind == "comparison" and comparison_side_a and comparison_side_b:
        return (
            f"Build the strongest case for {comparison_side_a} and {comparison_side_b}, "
            "then test where the comparison breaks."
        )
    if "better than" in lowered:
        return "Clarify what standard of 'better' the debate is actually using."
    return "Map the strongest case for, the strongest case against, and the real tradeoffs."


def _intent_signals(
    lowered: str,
    topic_domain: str,
    topic_kind: str,
    comparison_mode: str | None,
    comparison_side_a: str | None,
    comparison_side_b: str | None,
) -> list[str]:
    signals: list[str] = []
    if topic_kind == "comparison":
        signals.append("explicit_comparison")
    if "better than" in lowered:
        signals.append("better_than")
    if "most sophisticated" in lowered:
        signals.append("sophistication_judgment")
    if "pure bmw" in lowered or "real bmw" in lowered or "bmw car" in lowered:
        signals.append("brand_identity_tradeoff")
    if any(marker in lowered for marker in ("ev", "electric")) and any(
        marker in lowered for marker in ("petrol", "gas", "ice", "diesel")
    ):
        signals.append("ev_vs_ice")
    if topic_domain == "automotive":
        signals.append("automotive_domain")
    if comparison_mode:
        signals.append(comparison_mode)
    if comparison_side_a and comparison_side_b:
        signals.append("sides_confident")
    return signals
