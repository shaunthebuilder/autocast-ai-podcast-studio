from __future__ import annotations

import queue
import re
import threading
import time
from typing import Any

import httpx

from app.core.fixtures import get_fixture_topic
from app.core.settings import Settings
from app.services.sources.ytdlp_options import build_ytdlp_options


class YouTubeTranscriptClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._cache: dict[str, dict[str, Any] | None] = {}
        self._subtitle_fallback_blocked_until = 0.0

    def fetch_transcript(
        self,
        video_id: str,
        *,
        topic_hint: str | None = None,
    ) -> dict[str, Any] | None:
        if video_id in self._cache:
            return self._cache[video_id]
        if self.settings.enable_fixture_mode and topic_hint:
            fixture = get_fixture_topic(topic_hint)
            if fixture is not None:
                for video in fixture["youtube_videos"]:
                    if video["video_id"] == video_id:
                        if not video["transcript_segments"]:
                            self._cache[video_id] = None
                            return None
                        normalized = self._normalize_segments(
                            [
                                {"text": text, "start": index * 8.0, "duration": 7.5}
                                for index, text in enumerate(video["transcript_segments"])
                            ]
                        )
                        result = {
                            "quality": video["transcript_quality"],
                            "segments": normalized,
                        }
                        self._cache[video_id] = result
                        return result
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
        except ImportError as exc:
            raise RuntimeError("youtube-transcript-api is not installed.") from exc

        api = YouTubeTranscriptApi()
        for languages in (["en"], ["en-US", "en-GB"]):
            try:
                transcript = _call_with_timeout(
                    6,
                    lambda languages=languages: api.fetch(video_id, languages=languages),
                )
            except Exception:  # noqa: BLE001
                continue
            result = {
                "quality": "api",
                "segments": self._normalize_segments(
                    [
                        {"text": item.text, "start": item.start, "duration": item.duration}
                        for item in transcript
                    ]
                ),
            }
            self._cache[video_id] = result
            return result
        fallback = self._subtitle_fallback(video_id)
        self._cache[video_id] = fallback
        if fallback is not None:
            return fallback
        return None

    def _subtitle_fallback(self, video_id: str) -> dict[str, Any] | None:
        if self._subtitle_fallback_blocked_until > time.monotonic():
            return None
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            return None
        opts = build_ytdlp_options(self.settings)
        try:
            info = _call_with_timeout(
                8,
                lambda: self._extract_subtitle_info(video_id, opts),
            )
        except Exception:  # noqa: BLE001
            return None
        subtitle_map = info.get("subtitles") or info.get("automatic_captions") or {}
        english_tracks = (
            subtitle_map.get("en") or subtitle_map.get("en-US") or subtitle_map.get("en-GB") or []
        )
        if not english_tracks:
            return None
        url = english_tracks[0].get("url")
        if not url:
            return None
        try:
            with httpx.Client(timeout=6) as client:
                response = client.get(url)
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                self._subtitle_fallback_blocked_until = time.monotonic() + 300.0
            return None
        except httpx.HTTPError:
            return None
        text = response.text
        segments = self._parse_vtt(text)
        if not segments:
            return None
        return {"quality": "subtitle_fallback", "segments": segments}

    @classmethod
    def _normalize_segments(cls, segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        buffer: list[str] = []
        current_start: float | None = None
        current_end = 0.0
        seen: set[str] = set()
        for raw in segments:
            text = cls._clean_segment_text(str(raw.get("text") or ""))
            if not text:
                continue
            start = float(raw.get("start") or 0.0)
            duration = float(raw.get("duration") or 0.0)
            end = start + max(duration, 0.5)
            if current_start is None:
                current_start = start
            buffer.append(text)
            current_end = max(current_end, end)
            merged = " ".join(buffer).strip()
            word_count = len(merged.split())
            if (
                text.endswith((".", "!", "?"))
                or word_count >= 26
                or (current_end - current_start) >= 16.0
            ):
                sentence = cls._finalize_segment_text(merged)
                if sentence and sentence not in seen:
                    seen.add(sentence)
                    normalized.append(
                        {
                            "text": sentence,
                            "start": current_start,
                            "duration": max(current_end - current_start, 0.5),
                        }
                    )
                buffer = []
                current_start = None
                current_end = 0.0
        if buffer and current_start is not None:
            sentence = cls._finalize_segment_text(" ".join(buffer))
            if sentence and sentence not in seen:
                normalized.append(
                    {
                        "text": sentence,
                        "start": current_start,
                        "duration": max(current_end - current_start, 0.5),
                    }
                )
        return normalized

    @staticmethod
    def _clean_segment_text(text: str) -> str:
        cleaned = text.replace("\n", " ")
        cleaned = re.sub(r"\[[^\]]+\]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -")
        if len(cleaned) < 3:
            return ""
        lowered = cleaned.lower()
        if any(
            marker in lowered for marker in ("subscribe", "curiositystream", "thanks for watching")
        ):
            return ""
        return cleaned

    @staticmethod
    def _finalize_segment_text(text: str) -> str:
        cleaned = re.sub(r"\s+", " ", text).strip(" -")
        if len(cleaned.split()) < 8:
            return ""
        if cleaned[0].islower():
            cleaned = cleaned[0].upper() + cleaned[1:]
        if not cleaned.endswith((".", "!", "?")):
            cleaned += "."
        return cleaned

    @staticmethod
    def _parse_vtt(text: str) -> list[dict[str, Any]]:
        blocks = re.split(r"\n\s*\n", text)
        segments: list[dict[str, Any]] = []
        for block in blocks:
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if len(lines) < 2 or "-->" not in lines[0]:
                continue
            times = lines[0].split("-->")
            start = YouTubeTranscriptClient._to_seconds(times[0].strip())
            end = YouTubeTranscriptClient._to_seconds(times[1].strip())
            body = " ".join(lines[1:])
            if body:
                segments.append({"text": body, "start": start, "duration": max(end - start, 0.5)})
        return segments

    @staticmethod
    def _to_seconds(timestamp: str) -> float:
        value = timestamp.replace(",", ".")
        hours, minutes, seconds = value.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    @staticmethod
    def _extract_subtitle_info(video_id: str, opts: dict[str, Any]) -> dict[str, Any]:
        from yt_dlp import YoutubeDL

        with YoutubeDL(opts) as ydl:
            return ydl.extract_info(
                f"https://www.youtube.com/watch?v={video_id}",
                download=False,
            )


def _call_with_timeout(seconds: int, func):
    result_queue: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

    def _runner() -> None:
        try:
            result_queue.put((True, func()))
        except Exception as exc:  # noqa: BLE001
            result_queue.put((False, exc))

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    try:
        success, payload = result_queue.get(timeout=seconds)
    except queue.Empty as exc:
        raise TimeoutError(f"Timed out after {seconds} seconds.") from exc
    if success:
        return payload
    raise payload
