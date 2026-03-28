from __future__ import annotations

from typing import Any
from urllib.parse import quote

import requests

from app.core.fixtures import get_fixture_topic
from app.core.settings import Settings
from app.services.sources.wikipedia_parser import extract_lead_text, extract_sections_from_html


class WikipediaRestClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.headers = {"User-Agent": "AutoCastPodcastStudio/0.1 (local development)"}
        self.session = requests.Session()
        self.session.headers.update(self.headers)

    def search_pages(
        self,
        query: str,
        limit: int = 5,
        *,
        topic_hint: str | None = None,
    ) -> list[dict[str, Any]]:
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint)
            if fixture is None:
                return []
            return [
                {
                    "id": page["page_id"],
                    "key": page["title"].replace(" ", "_"),
                    "title": page["title"],
                    "description": page["lead"],
                }
                for page in fixture["wikipedia_pages"][:limit]
            ]
        search_url = f"{self.settings.wikipedia_rest_api}/search/page"
        response = self.session.get(
            search_url,
            params={"q": query, "limit": limit},
            timeout=20,
        )
        response.raise_for_status()
        return response.json().get("pages", [])

    def get_page(self, title: str, *, topic_hint: str | None = None) -> dict[str, Any]:
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint)
            if fixture is not None:
                for page in fixture["wikipedia_pages"]:
                    if page["title"] == title:
                        return page
        normalized_title = quote(title.replace(" ", "_"), safe="")
        detail_url = f"{self.settings.wikipedia_rest_api}/page/{normalized_title}/with_html"
        response = self.session.get(detail_url, timeout=20)
        response.raise_for_status()
        payload = response.json()
        html = payload.get("html", "")
        return {
            "title": payload.get("title", title),
            "page_id": payload.get("id"),
            "revision_id": payload.get("latest", {}).get("id"),
            "last_updated_at": payload.get("latest", {}).get("timestamp"),
            "url": f"https://en.wikipedia.org/wiki/{normalized_title}",
            "lead": extract_lead_text(html),
            "html": html,
        }

    def get_sections(self, title: str, *, topic_hint: str | None = None) -> dict[str, str]:
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint)
            if fixture is not None:
                for page in fixture["wikipedia_pages"]:
                    if page["title"] == title:
                        return dict(page["sections"])
        html = self.get_page(title, topic_hint=topic_hint).get("html", "")
        sections = extract_sections_from_html(html)
        return sections or {"Body": extract_lead_text(html)}
