"""Synthesized speech should start on the first phoneme, not a soft lead-in."""

import numpy as np

from void.voice.tts import _crisp


def test_crisp_strips_leading_silence_and_keeps_onset() -> None:
    rate = 24_000
    lead = np.zeros(rate // 5, dtype=np.float32)  # 200 ms of silence
    tone = 0.4 * np.sin(2 * np.pi * 440 * np.arange(rate // 10) / rate).astype(np.float32)
    out = _crisp(np.concatenate([lead, tone]), rate)
    assert len(out) < len(lead) + len(tone)
    assert float(np.max(np.abs(out))) > 0.5
    # First meaningful sample arrives quickly (under ~15 ms of near-silence).
    assert np.argmax(np.abs(out) > 0.05) < rate // 60


def test_crisp_empty_stays_empty() -> None:
    assert len(_crisp(np.zeros(0, dtype=np.float32), 24_000)) == 0
