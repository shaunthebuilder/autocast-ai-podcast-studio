from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import requests

from app.core.settings import Settings

MIN_EXTRACTED_WORDS = 20


class WebArticleFetcher:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.settings.web_user_agent})

    def fetch(self, url: str) -> dict[str, Any]:
        response = self.session.get(url, timeout=10, allow_redirects=True)
        response.raise_for_status()
        return {
            "url": url,
            "final_url": str(response.url),
            "domain": urlparse(str(response.url)).netloc.lower().removeprefix("www."),
            "html": response.text,
            "content_type": response.headers.get("content-type", ""),
        }


class TrafilaturaExtractor:
    def extract(self, html: str, url: str) -> dict[str, Any] | None:
        try:
            import trafilatura
            from trafilatura.metadata import extract_metadata
        except ImportError:
            return None
        text = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=False,
            favor_precision=True,
            output_format="txt",
        )
        if not text or len(text.split()) < MIN_EXTRACTED_WORDS:
            return None
        metadata = extract_metadata(html, default_url=url)
        return {
            "title": metadata.title if metadata else None,
            "author": metadata.author if metadata else None,
            "date": getattr(metadata, "date", None) if metadata else None,
            "canonical_url": getattr(metadata, "url", None) if metadata else url,
            "text": text.strip(),
            "extraction_method": "trafilatura",
        }


class PlaywrightExtractor:
    def extract(self, url: str) -> dict[str, Any] | None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return None
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                page.goto(url, wait_until="networkidle", timeout=12000)
                title = page.title()
                html = page.content()
                browser.close()
        except Exception:
            return None
        return {
            "title": title or None,
            "html": html,
            "canonical_url": url,
            "extraction_method": "playwright",
        }
