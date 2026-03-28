from __future__ import annotations

from app.core.json_utils import extract_json_object


def test_extract_json_object_ignores_wrapper_text() -> None:
    raw = 'Here you go:\n{"alpha": 1, "beta": {"nested": true}}\nThanks.'
    assert extract_json_object(raw) == '{"alpha": 1, "beta": {"nested": true}}'


def test_extract_json_object_reads_fenced_json() -> None:
    raw = '```json\n{"topic": "shipping", "ok": true}\n```'
    assert extract_json_object(raw) == '{"topic": "shipping", "ok": true}'
