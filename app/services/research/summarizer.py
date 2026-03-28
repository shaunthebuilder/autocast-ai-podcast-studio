from __future__ import annotations

import re
from collections import defaultdict

from app.schemas.research import ResearchPlan, ResearchSubtopic, SourceDocument
from app.services.research.topic_analysis import (
    build_topic_profile,
    current_event_focus_score,
    distractor_penalty,
    mechanism_signal,
    overlap_ratio,
    text_term_set,
)

_STOPWORDS = {
    "about",
    "after",
    "also",
    "because",
    "before",
    "being",
    "changed",
    "explain",
    "explains",
    "history",
    "listener",
    "shipping",
    "should",
    "their",
    "there",
    "these",
    "those",
    "through",
    "topic",
    "trade",
    "which",
}
_SPONSOR_MARKERS = ("curiositystream", "subscribe", "thanks for watching", "made possible by")
_ARTIFACT_MARKERS = (
    "mw-parser-output",
    "navbox",
    "hatnote",
    "hlist",
    "@media",
    "display:inline",
    "font-style",
    "body.skin",
    "v t e",
)
_CITATION_RE = re.compile(r"\[\s*[0-9a-zA-Z,.\- ]+\s*\]")
_MECHANISM_MARKERS = (
    "because",
    "therefore",
    "which meant",
    "forced",
    "allowed",
    "made it possible",
    "reduced",
    "increased",
    "changed how",
)
_TENSION_MARKERS = (
    "but",
    "however",
    "instead",
    "rather than",
    "despite",
    "misconception",
    "counterintuitive",
    "not just",
)


def _normalize_snippet(text: str) -> str:
    lowered = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return " ".join(lowered.split())


def _clean_candidate(text: str) -> str:
    cleaned = _CITATION_RE.sub(" ", text.replace("\n", " "))
    return " ".join(cleaned.split()).strip()


def _is_clean_snippet(text: str) -> bool:
    lowered = text.lower()
    if not text:
        return False
    if any(marker in lowered for marker in _SPONSOR_MARKERS):
        return False
    if any(marker in lowered for marker in _ARTIFACT_MARKERS):
        return False
    if "{" in text or "}" in text:
        return False
    if text.count("|") >= 3:
        return False
    if sum(character.isalpha() for character in text) < max(24, len(text) // 3):
        return False
    return True


def _split_sentences(text: str) -> list[str]:
    cleaned = _clean_candidate(text)
    if not cleaned:
        return []
    if "." not in cleaned and "?" not in cleaned and "!" not in cleaned:
        rough_chunks = re.split(r"\s{2,}", cleaned)
    else:
        rough_chunks = re.split(r"(?<=[.!?])\s+", cleaned)
    sentences: list[str] = []
    for chunk in rough_chunks:
        candidate = _clean_candidate(chunk)
        if not candidate:
            continue
        if len(candidate) < 48:
            continue
        if not _is_clean_snippet(candidate):
            continue
        if len(candidate) > 280:
            candidate = " ".join(candidate.split()[:42]).rstrip(",") + "."
        sentences.append(candidate.rstrip(".") + ".")
    return sentences


def summarize_source(source: SourceDocument) -> str:
    snippets = source.transcript_segments or _split_sentences(source.cleaned_text or source.summary)
    if not snippets:
        return source.summary
    return " ".join(snippets[:2]).strip()


def _keyword_tokens(subtopic: ResearchSubtopic) -> set[str]:
    haystack = " ".join([subtopic.name, *subtopic.core_questions]).lower()
    tokens = {
        token
        for token in re.findall(r"[a-z0-9]+", haystack)
        if len(token) >= 4 and token not in _STOPWORDS
    }
    return tokens


def _source_snippets(source: SourceDocument) -> list[str]:
    if source.transcript_segments:
        snippets = [_clean_candidate(segment) for segment in source.transcript_segments]
    else:
        snippets = _split_sentences(source.cleaned_text or source.summary)
    deduped: list[str] = []
    seen: set[str] = set()
    for snippet in snippets:
        if not _is_clean_snippet(snippet):
            continue
        normalized = _normalize_snippet(snippet)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(snippet.rstrip(".") + ".")
    return deduped


class ResearchSummarizer:
    def build_subtopic_syntheses(
        self,
        plan: ResearchPlan,
        sources: list[SourceDocument],
        *,
        topic: str,
    ) -> tuple[dict[str, str], dict[str, list[str]]]:
        topic_profile = build_topic_profile(topic)
        assignments: dict[str, list[tuple[int, SourceDocument, str]]] = defaultdict(list)
        for source in sources:
            snippets = _source_snippets(source)
            for subtopic in plan.subtopics:
                keywords = _keyword_tokens(subtopic)
                if not keywords:
                    continue
                for snippet in snippets:
                    score = self._score_match(
                        keywords,
                        source.title,
                        snippet,
                        topic_profile=topic_profile,
                    )
                    if score <= 0:
                        continue
                    assignments[subtopic.name].append((score, source, snippet))

        syntheses: dict[str, str] = {}
        source_refs: dict[str, list[str]] = {}
        fallback_snippets = [
            snippet for source in sources[:3] for snippet in _source_snippets(source)[:2]
        ]
        for subtopic in plan.subtopics:
            ranked = sorted(
                assignments.get(subtopic.name, []),
                key=lambda item: (
                    item[0],
                    item[1].platform == "wikipedia",
                    item[1].quality_score,
                ),
                reverse=True,
            )
            selected_snippets: list[str] = []
            selected_sources: list[str] = []
            selected_platforms: set[str] = set()
            seen_snippets: set[str] = set()
            for score, source, snippet in ranked:
                normalized = _normalize_snippet(snippet)
                if normalized in seen_snippets:
                    continue
                if score <= 0:
                    continue
                if source.source_id in selected_sources and len(selected_snippets) >= 2:
                    continue
                seen_snippets.add(normalized)
                selected_snippets.append(snippet)
                if source.source_id not in selected_sources:
                    selected_sources.append(source.source_id)
                selected_platforms.add(source.platform)
                if len(selected_snippets) >= 3:
                    break
            if len(selected_platforms) < 2:
                for score, source, snippet in ranked:
                    if score <= 0 or source.platform in selected_platforms:
                        continue
                    normalized = _normalize_snippet(snippet)
                    if normalized in seen_snippets:
                        continue
                    selected_snippets.append(snippet)
                    selected_sources.append(source.source_id)
                    selected_platforms.add(source.platform)
                    if len(selected_snippets) >= 3:
                        break
            if not selected_snippets:
                selected_snippets = fallback_snippets[:2] or [subtopic.name + "."]
                selected_sources = [source.source_id for source in sources[:2]]
            syntheses[subtopic.name] = " ".join(selected_snippets).strip()
            source_refs[subtopic.name] = selected_sources[:3]
        return syntheses, source_refs

    @staticmethod
    def _score_match(
        keywords: set[str],
        title: str,
        snippet: str,
        *,
        topic_profile,
    ) -> int:
        title_lower = title.lower()
        snippet_lower = snippet.lower()
        snippet_terms = text_term_set(snippet)
        topic_terms = set(topic_profile.core_terms)
        entity_terms = set(topic_profile.entity_terms)
        score = 0
        for keyword in keywords:
            if keyword in snippet_lower:
                score += 3
            elif keyword in title_lower:
                score += 1
        score += int(overlap_ratio(topic_terms, snippet_terms) * 6)
        score += int(overlap_ratio(entity_terms, snippet_terms | text_term_set(title)) * 7)
        word_count = len(snippet.split())
        if 12 <= word_count <= 36:
            score += 2
        if snippet.endswith("?"):
            score -= 1
        if any(marker in snippet_lower for marker in _MECHANISM_MARKERS):
            score += 3
        if any(marker in snippet_lower for marker in _TENSION_MARKERS):
            score += 2
        score += int(mechanism_signal(snippet) * 2)
        event_focus = current_event_focus_score(topic_profile, f"{title} {snippet}")
        score += int(max(0.0, event_focus) * 8)
        if event_focus < -0.05:
            score -= 4
        score -= int(distractor_penalty(f"{title} {snippet}") * 8)
        return score
