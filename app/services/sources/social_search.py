from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import feedparser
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


class RedditClient:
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
        limit = max_results or self.settings.research_social_max_results_per_query
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint) or {}
            return [dict(item) for item in fixture.get("reddit_posts", [])[:limit]]
        try:
            response = self.session.get(
                f"{self.settings.reddit_base_url.rstrip('/')}/search.json",
                params={"q": query, "sort": "relevance", "t": "month", "limit": limit},
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return []
        normalized: list[dict[str, Any]] = []
        for child in payload.get("data", {}).get("children", [])[:limit]:
            data = child.get("data", {})
            permalink = str(data.get("permalink") or "")
            normalized.append(
                {
                    "title": str(data.get("title") or ""),
                    "url": f"{self.settings.reddit_base_url.rstrip('/')}{permalink}",
                    "text": str(data.get("selftext") or ""),
                    "domain": "reddit.com",
                    "author": str(data.get("author") or "") or None,
                    "published_at": datetime.fromtimestamp(
                        float(data.get("created_utc") or 0),
                        tz=UTC,
                    ),
                    "platform": "reddit",
                    "source_family": "social",
                    "reliability_tier": "D",
                    "discovery_channel": "reddit",
                    "discovery_query": query,
                    "social_metrics": {
                        "score": int(data.get("score") or 0),
                        "comments": int(data.get("num_comments") or 0),
                    },
                }
            )
        return normalized

    def search_rss(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        feed = feedparser.parse(f"{self.settings.reddit_base_url.rstrip('/')}/search.rss?q={query}")
        return [
            {
                "title": entry.get("title", ""),
                "url": entry.get("link", ""),
                "text": entry.get("summary", ""),
                "domain": "reddit.com",
                "author": entry.get("author"),
                "published_at": _parse_datetime(entry.get("published")),
                "platform": "reddit",
                "source_family": "social",
                "reliability_tier": "D",
                "discovery_channel": "reddit_rss",
                "discovery_query": query,
                "social_metrics": {},
            }
            for entry in feed.entries[:limit]
        ]


class BlueskyClient:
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
        limit = max_results or self.settings.research_social_max_results_per_query
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint) or {}
            return [dict(item) for item in fixture.get("bluesky_posts", [])[:limit]]
        try:
            response = self.session.get(
                f"{self.settings.bluesky_public_api.rstrip('/')}/xrpc/app.bsky.feed.searchPosts",
                params={"q": query, "limit": limit},
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return []
        normalized: list[dict[str, Any]] = []
        for item in payload.get("posts", [])[:limit]:
            author = item.get("author", {})
            uri = str(item.get("uri") or "")
            normalized.append(
                {
                    "title": str(item.get("record", {}).get("text") or "")[:140],
                    "url": uri,
                    "text": str(item.get("record", {}).get("text") or ""),
                    "domain": "bsky.app",
                    "author": str(author.get("displayName") or author.get("handle") or "") or None,
                    "published_at": _parse_datetime(item.get("indexedAt")),
                    "platform": "bluesky",
                    "source_family": "social",
                    "reliability_tier": "D",
                    "discovery_channel": "bluesky",
                    "discovery_query": query,
                    "social_metrics": {
                        "likes": int(item.get("likeCount") or 0),
                        "reposts": int(item.get("repostCount") or 0),
                        "replies": int(item.get("replyCount") or 0),
                    },
                }
            )
        return normalized


class MastodonClient:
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
        limit = max_results or self.settings.research_social_max_results_per_query
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint) or {}
            return [dict(item) for item in fixture.get("mastodon_posts", [])[:limit]]
        try:
            response = self.session.get(
                f"{self.settings.mastodon_base_url.rstrip('/')}/api/v2/search",
                params={"q": query, "type": "statuses", "limit": limit},
                timeout=15,
            )
            response.raise_for_status()
            statuses = response.json().get("statuses", [])
        except Exception:
            statuses = []
        normalized: list[dict[str, Any]] = []
        for item in statuses[:limit]:
            account = item.get("account", {})
            url = str(item.get("url") or "")
            normalized.append(
                {
                    "title": str(item.get("content") or "")[:140],
                    "url": url,
                    "text": str(item.get("content") or ""),
                    "domain": urlparse(url).netloc.lower().removeprefix("www.")
                    or "mastodon.social",
                    "author": str(account.get("display_name") or account.get("acct") or "") or None,
                    "published_at": _parse_datetime(item.get("created_at")),
                    "platform": "mastodon",
                    "source_family": "social",
                    "reliability_tier": "D",
                    "discovery_channel": "mastodon",
                    "discovery_query": query,
                    "social_metrics": {
                        "reblogs": int(item.get("reblogs_count") or 0),
                        "favourites": int(item.get("favourites_count") or 0),
                        "replies": int(item.get("replies_count") or 0),
                    },
                }
            )
        return normalized
