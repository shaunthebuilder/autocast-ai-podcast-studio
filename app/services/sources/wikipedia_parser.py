from __future__ import annotations

import re
from collections import OrderedDict
from html import unescape
from html.parser import HTMLParser

SPACE_RE = re.compile(r"\s+")
CITATION_RE = re.compile(r"\[\s*[0-9a-zA-Z,.\- ]+\s*\]")
TAG_RE = re.compile(r"<[^>]+>")
BAD_TEXT_MARKERS = (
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
IGNORED_SECTIONS = {
    "see also",
    "references",
    "external links",
    "notes",
    "bibliography",
    "further reading",
}


def normalize_text(text: str) -> str:
    text = unescape(text).replace("\xa0", " ")
    text = CITATION_RE.sub(" ", text)
    return SPACE_RE.sub(" ", text).strip()


def clean_html_to_text(html: str) -> str:
    if "<" not in html:
        return normalize_text(html)
    parser = _WikipediaHTMLExtractor()
    parser.feed(html)
    parser.close()
    paragraphs = [paragraph for section in parser.sections.values() for paragraph in section]
    if paragraphs:
        return normalize_text(" ".join(paragraphs))
    stripped = TAG_RE.sub(" ", html)
    return normalize_text(stripped)


def extract_lead_text(html: str) -> str:
    parser = _WikipediaHTMLExtractor()
    parser.feed(html)
    parser.close()
    overview = parser.sections.get("Overview", [])
    if overview:
        return overview[0]
    for paragraphs in parser.sections.values():
        if paragraphs:
            return paragraphs[0]
    return clean_html_to_text(html)


def extract_sections_from_html(html: str) -> dict[str, str]:
    parser = _WikipediaHTMLExtractor()
    parser.feed(html)
    parser.close()
    sections = OrderedDict(
        (title, " ".join(paragraphs)) for title, paragraphs in parser.sections.items() if paragraphs
    )
    if sections:
        return dict(sections)
    text = clean_html_to_text(html)
    return {"Overview": text} if text else {}


class _WikipediaHTMLExtractor(HTMLParser):
    _BLOCKED_TAGS = {
        "style",
        "script",
        "table",
        "figure",
        "math",
        "sup",
        "ol",
        "ul",
        "dl",
        "nav",
        "aside",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sections: OrderedDict[str, list[str]] = OrderedDict([("Overview", [])])
        self._blocked_depth = 0
        self._current_section = "Overview"
        self._current_heading: list[str] = []
        self._current_paragraph: list[str] = []
        self._in_heading = False
        self._in_paragraph = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in self._BLOCKED_TAGS:
            self._blocked_depth += 1
            return
        if self._blocked_depth:
            return
        if tag in {"h2", "h3", "h4", "h5", "h6"}:
            self._flush_paragraph()
            self._in_heading = True
            self._current_heading = []
            return
        if tag == "p":
            self._flush_paragraph()
            self._in_paragraph = True
            self._current_paragraph = []

    def handle_endtag(self, tag: str) -> None:
        if tag in self._BLOCKED_TAGS:
            self._blocked_depth = max(0, self._blocked_depth - 1)
            return
        if self._blocked_depth:
            return
        if tag in {"h2", "h3", "h4", "h5", "h6"} and self._in_heading:
            heading = _normalize_heading(" ".join(self._current_heading))
            self._in_heading = False
            self._current_heading = []
            if not heading:
                return
            if heading.lower() in IGNORED_SECTIONS:
                self._current_section = heading
                self.sections.setdefault(heading, [])
                return
            self._current_section = heading
            self.sections.setdefault(heading, [])
            return
        if tag == "p":
            self._flush_paragraph()

    def handle_data(self, data: str) -> None:
        if self._blocked_depth:
            return
        if self._in_heading:
            self._current_heading.append(data)
            return
        if self._in_paragraph:
            self._current_paragraph.append(data)

    def close(self) -> None:
        self._flush_paragraph()
        super().close()

    def _flush_paragraph(self) -> None:
        if not self._in_paragraph and not self._current_paragraph:
            return
        paragraph = _normalize_paragraph(" ".join(self._current_paragraph))
        self._current_paragraph = []
        self._in_paragraph = False
        if not paragraph:
            return
        if self._current_section.lower() in IGNORED_SECTIONS:
            return
        self.sections.setdefault(self._current_section, []).append(paragraph)


def _normalize_paragraph(text: str) -> str:
    cleaned = normalize_text(text)
    lowered = cleaned.lower()
    if len(cleaned) < 20:
        return ""
    if any(marker in lowered for marker in BAD_TEXT_MARKERS):
        return ""
    if "{" in cleaned or "}" in cleaned:
        return ""
    if cleaned.count("|") >= 3:
        return ""
    if cleaned.startswith("This article is about"):
        return ""
    return cleaned.rstrip(".") + "."


def _normalize_heading(text: str) -> str:
    cleaned = normalize_text(text)
    lowered = cleaned.lower()
    if not cleaned:
        return ""
    if any(marker in lowered for marker in BAD_TEXT_MARKERS):
        return ""
    return cleaned
