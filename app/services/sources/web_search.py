from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests

from app.core.fixtures import get_fixture_topic
from app.core.settings import Settings


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _normalize_domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _tier_for_domain(domain: str, *, official: bool = False) -> str:
    if official:
        return "A"
    if any(
        marker in domain
        for marker in (
            "reuters.com",
            "apnews.com",
            "bbc.com",
            "nytimes.com",
            "ft.com",
            "bloomberg.com",
            "wsj.com",
            "theguardian.com",
            "npr.org",
            "msn.com",
            "theverge.com",
            "arstechnica.com",
            "wired.com",
            "venturebeat.com",
            "techcrunch.com",
            "semafor.com",
            "axios.com",
            "business-standard.com",
            "economictimes.indiatimes.com",
            "thehindubusinessline.com",
            "financialexpress.com",
            "moneycontrol.com",
            "businesstoday.in",
            "deccanherald.com",
            "gulfnews.com",
            "ciol.com",
            "yahoo.com",
        )
    ):
        return "B"
    if any(marker in domain for marker in ("substack.com", "medium.com")):
        return "C"
    return "C"


class SearxngSearchClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.settings.web_user_agent})

    def search(
        self,
        query: str,
        *,
        topic_hint: str | None = None,
        max_results: int | None = None,
    ) -> list[dict[str, Any]]:
        limit = max_results or self.settings.research_web_max_results_per_query
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint) or {}
            combined = list(fixture.get("web_articles", []))
            if any(
                marker in query.lower()
                for marker in ("official", "release notes", "launch notes", "statement", "report")
            ):
                combined = list(fixture.get("official_documents", [])) + combined
            return [dict(item) for item in combined[:limit]]
        if not self.settings.searxng_base_url:
            return _bing_news_rss_search(self.session, query, limit=limit)
        try:
            response = self.session.get(
                f"{self.settings.searxng_base_url.rstrip('/')}/search",
                params={
                    "q": query,
                    "format": "json",
                    "categories": "general,news",
                    "language": "en",
                },
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return _bing_news_rss_search(self.session, query, limit=limit)
        normalized: list[dict[str, Any]] = []
        for item in payload.get("results", [])[:limit]:
            url = str(item.get("url") or "")
            if not url:
                continue
            domain = _normalize_domain(url)
            normalized.append(
                {
                    "title": str(item.get("title") or url),
                    "url": url,
                    "snippet": str(item.get("content") or item.get("snippet") or ""),
                    "domain": domain,
                    "author": str(item.get("author") or "") or None,
                    "published_at": _parse_datetime(item.get("publishedDate")),
                    "source_family": "news",
                    "platform": "web",
                    "reliability_tier": _tier_for_domain(domain),
                    "discovery_channel": "searxng",
                    "discovery_query": query,
                }
            )
        return normalized or _bing_news_rss_search(self.session, query, limit=limit)


class GdeltDocClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.settings.web_user_agent})

    def search(
        self,
        query: str,
        *,
        topic_hint: str | None = None,
        max_results: int | None = None,
    ) -> list[dict[str, Any]]:
        limit = max_results or self.settings.research_web_max_results_per_query
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint) or {}
            return [dict(item) for item in fixture.get("news_articles", [])[:limit]]
        try:
            response = self.session.get(
                self.settings.gdelt_doc_api,
                params={
                    "query": query,
                    "mode": "artlist",
                    "format": "json",
                    "maxrecords": limit,
                    "sort": "datedesc",
                },
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return _bing_news_rss_search(self.session, query, limit=limit)
        normalized: list[dict[str, Any]] = []
        for item in payload.get("articles", [])[:limit]:
            url = str(item.get("url") or "")
            if not url:
                continue
            domain = _normalize_domain(url)
            normalized.append(
                {
                    "title": str(item.get("title") or url),
                    "url": url,
                    "snippet": str(item.get("seendate") or ""),
                    "domain": domain,
                    "author": None,
                    "published_at": _parse_datetime(item.get("seendate")),
                    "source_family": "news",
                    "platform": "web",
                    "reliability_tier": _tier_for_domain(domain),
                    "discovery_channel": "gdelt",
                    "discovery_query": query,
                }
            )
        return normalized or _bing_news_rss_search(self.session, query, limit=limit)


def _bing_news_rss_search(
    session: requests.Session,
    query: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    try:
        response = session.get(
            "https://www.bing.com/news/search",
            params={"q": query, "format": "rss"},
            timeout=15,
        )
        response.raise_for_status()
        root = ET.fromstring(response.text)
    except Exception:
        return []
    normalized: list[dict[str, Any]] = []
    for item in root.findall("./channel/item")[:limit]:
        raw_link = item.findtext("link") or ""
        url = _unwrap_bing_url(raw_link)
        if not url:
            continue
        domain = _normalize_domain(url)
        normalized.append(
            {
                "title": item.findtext("title") or url,
                "url": url,
                "snippet": item.findtext("description") or "",
                "domain": domain,
                "author": _find_bing_source(item),
                "published_at": _parse_rfc822_datetime(item.findtext("pubDate")),
                "source_family": "official" if _looks_official_domain(domain) else "news",
                "platform": "web",
                "reliability_tier": _tier_for_domain(
                    domain,
                    official=_looks_official_domain(domain),
                ),
                "discovery_channel": "bing_news_rss",
                "discovery_query": query,
            }
        )
    return normalized


def _unwrap_bing_url(url: str) -> str:
    parsed = urlparse(url)
    if "bing.com" not in parsed.netloc:
        return url
    target = parse_qs(parsed.query).get("url", [""])[0]
    return target or url


def _parse_rfc822_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.strptime(value, "%a, %d %b %Y %H:%M:%S GMT")
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC)


def _find_bing_source(item: ET.Element) -> str | None:
    for child in item:
        if child.tag.endswith("Source") and child.text:
            return child.text.strip()
    return None


def _looks_official_domain(domain: str) -> bool:
    return (
        domain.endswith(".gov")
        or domain.endswith(".mil")
        or domain.endswith(".edu")
        or any(
            marker in domain
            for marker in (
                "openai.com",
                "anthropic.com",
                "worldbank.org",
                "unctad.org",
                "imo.org",
                "oecd.org",
                "imf.org",
                "europa.eu",
                "un.org",
            )
        )
    )
