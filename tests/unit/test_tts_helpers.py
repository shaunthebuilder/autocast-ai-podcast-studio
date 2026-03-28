from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.services.tts.base import extract_generation_audio


@dataclass
class _FakeGenerationResult:
    audio: np.ndarray
    sample_rate: int = 24_000


def test_extract_generation_audio_handles_single_result() -> None:
    audio, sample_rate = extract_generation_audio(
        _FakeGenerationResult(audio=np.array([0.1, 0.2, 0.3], dtype=np.float32))
    )

    assert sample_rate == 24_000
    assert np.allclose(audio, np.array([0.1, 0.2, 0.3], dtype=np.float32))


def test_extract_generation_audio_concatenates_iterable_results() -> None:
    outputs = (
        _FakeGenerationResult(audio=np.array([0.1, 0.2], dtype=np.float32)),
        _FakeGenerationResult(audio=np.array([0.3], dtype=np.float32)),
    )

    audio, sample_rate = extract_generation_audio(iter(outputs))

    assert sample_rate == 24_000
    assert np.allclose(audio, np.array([0.1, 0.2, 0.3], dtype=np.float32))
