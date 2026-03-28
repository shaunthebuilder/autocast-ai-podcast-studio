from __future__ import annotations

from typing import Any

import requests

from app.core.fixtures import get_fixture_topic
from app.core.settings import Settings


class WikipediaActionClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.headers = {"User-Agent": "AutoCastPodcastStudio/0.1 (local development)"}
        self.session = requests.Session()
        self.session.headers.update(self.headers)

    def search(self, topic: str, limit: int = 5) -> list[dict[str, Any]]:
        if self.settings.enable_fixture_mode:
            fixture = get_fixture_topic(topic)
            if fixture is None:
                return []
            return [
                {
                    "title": page["title"],
                    "pageid": page["page_id"],
                    "snippet": page["lead"],
                }
                for page in fixture["wikipedia_pages"][:limit]
            ]
        params = {
            "action": "query",
            "list": "search",
            "srsearch": topic,
            "srlimit": limit,
            "format": "json",
        }
        response = self.session.get(self.settings.wikipedia_action_api, params=params, timeout=20)
        response.raise_for_status()
        return response.json()["query"]["search"]

    def get_revision(self, title: str, *, topic_hint: str | None = None) -> dict[str, Any]:
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint)
            if fixture is not None:
                for page in fixture["wikipedia_pages"]:
                    if page["title"] == title:
                        return {
                            "revid": page["revision_id"],
                            "timestamp": page["last_updated_at"],
                            "pageid": page["page_id"],
                        }
        params = {
            "action": "query",
            "prop": "revisions",
            "rvprop": "ids|timestamp",
            "titles": title,
            "format": "json",
        }
        response = self.session.get(self.settings.wikipedia_action_api, params=params, timeout=20)
        response.raise_for_status()
        pages = response.json()["query"]["pages"]
        page = next(iter(pages.values()))
        revision = page["revisions"][0]
        return {
            "revid": revision["revid"],
            "timestamp": revision["timestamp"],
            "pageid": page.get("pageid"),
        }
