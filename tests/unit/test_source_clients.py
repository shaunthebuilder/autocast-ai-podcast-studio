from __future__ import annotations

import pytest

from app.core.settings import Settings
from app.services.sources.wikipedia_rest_client import WikipediaRestClient
from app.services.sources.youtube_transcripts import YouTubeTranscriptClient
from app.services.sources.ytdlp_options import build_ytdlp_options


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url.endswith("/search/page"):
            return _FakeResponse(
                {
                    "pages": [
                        {
                            "id": 50387,
                            "key": "Containerization",
                            "title": "Containerization",
                            "description": "Intermodal freight transport system",
                        }
                    ]
                }
            )
        return _FakeResponse(
            {
                "id": 50387,
                "title": "Containerization",
                "latest": {"id": 1334008782, "timestamp": "2026-01-21T01:02:42Z"},
                "html": (
                    "<html><body><p>Containerization is the movement of freight in containers.</p>"
                    "<h2>History</h2><p>It scaled global trade.</p></body></html>"
                ),
            }
        )


def test_wikipedia_rest_client_uses_with_html_endpoint():
    settings = Settings(enable_fixture_mode=False)
    client = WikipediaRestClient(settings)
    fake_session = _FakeSession()
    client.session = fake_session

    page = client.get_page("Containerization")
    sections = client.get_sections("Containerization")
    search = client.search_pages("Containerization", limit=1)

    assert page["lead"].startswith("Containerization is the movement")
    assert sections["History"] == "It scaled global trade."
    assert search[0]["title"] == "Containerization"
    assert any(url.endswith("/page/Containerization/with_html") for url in fake_session.calls)
    assert not any("/page/summary/" in url for url in fake_session.calls)


def test_ytdlp_options_include_node_and_remote_components():
    settings = Settings(
        enable_fixture_mode=False,
        ytdlp_js_runtime="node",
        ytdlp_js_runtime_path="/opt/homebrew/bin/node",
        ytdlp_remote_components="ejs:github",
    )
    options = build_ytdlp_options(settings)
    assert options["js_runtimes"] == {"node": {"path": "/opt/homebrew/bin/node"}}
    assert options["remote_components"] == ["ejs:github"]


def test_youtube_transcript_client_skips_age_gated_subtitle_errors(monkeypatch: pytest.MonkeyPatch):
    settings = Settings(enable_fixture_mode=False)
    client = YouTubeTranscriptClient(settings)

    def _raise_age_gate(video_id: str, opts: dict[str, object]):  # noqa: ARG001
        raise RuntimeError("age gate")

    monkeypatch.setattr(client, "_extract_subtitle_info", _raise_age_gate)

    assert client._subtitle_fallback("EvknN89JoWo") is None
