"""Noise is dropped before Whisper sees the sound."""

from __future__ import annotations

import numpy as np
import pytest

from void.voice import clean
from void.voice.asr import TARGET_RATE


def test_prepare_keeps_speech_and_kills_hiss(monkeypatch: pytest.MonkeyPatch) -> None:
    t = np.arange(TARGET_RATE * 2, dtype=np.float32) / TARGET_RATE
    speech = 0.4 * np.sin(2 * np.pi * 180 * t)
    hiss = 0.002 * np.random.default_rng(0).standard_normal(TARGET_RATE).astype(np.float32)
    audio = np.concatenate([np.zeros(TARGET_RATE, dtype=np.float32), speech, hiss])
    # Prepare calls speech_only (Silero VAD); a pure sine is not speech, so stub it.
    monkeypatch.setattr(clean, "speech_only", lambda a: a[TARGET_RATE : TARGET_RATE * 3])
    cleaned = clean.prepare(audio)
    assert len(cleaned) > TARGET_RATE
    assert float(np.max(np.abs(cleaned))) <= 0.91
    monkeypatch.setattr(clean, "speech_only", lambda _a: np.zeros(0, dtype=np.float32))
    faint = 0.0002 * np.random.default_rng(1).standard_normal(TARGET_RATE).astype(np.float32)
    assert len(clean.prepare(faint)) == 0


def test_high_pass_and_level_are_stable() -> None:
    quiet = 0.05 * np.sin(2 * np.pi * np.arange(TARGET_RATE) / TARGET_RATE * 200).astype(np.float32)
    # Peak-normalize then lift soft speech; final peak stays under 1.
    assert float(np.max(np.abs(clean.level(quiet)))) <= 0.96
    rumble = np.sin(2 * np.pi * np.arange(TARGET_RATE) / TARGET_RATE * 30).astype(np.float32)
    assert float(np.mean(np.abs(clean.high_pass(rumble)))) < float(np.mean(np.abs(rumble)))
    assert float(np.sqrt(np.mean(clean.gate(0.0005 * rumble) ** 2))) == 0.0
