"""Prepare microphone sound for recognition: keep speech, drop noise, lift quiet voices.

Used before Whisper runs. Does not write anything to disk. Whose voice it is is decided separately.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from void.voice.voiceprint import RATE, speech_only

# Soft speech / low pitch often sits under the old 0.005 floor and was zeroed.
_GATE = 0.0015
_HP_HZ = 70.0
# Bring quiet talk up to a usable level without clipping loud talk.
_TARGET_RMS = 0.12
_MAX_GAIN = 24.0


def high_pass(audio: np.ndarray) -> np.ndarray:
    x = np.asarray(audio, dtype=np.float32)
    if len(x) < 64:
        return x.copy()
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / RATE)
    spectrum[freqs < _HP_HZ] = 0
    return np.asarray(np.fft.irfft(spectrum, n=len(x)), dtype=np.float32)


def gate(audio: np.ndarray, floor: float = _GATE) -> np.ndarray:
    """Zero short quiet stretches so Whisper does not invent words from hiss."""
    if len(audio) == 0:
        return audio
    step = max(1, RATE // 50)
    out = np.array(audio, dtype=np.float32, copy=True)
    for at in range(0, len(out), step):
        piece = out[at : at + step]
        if float(np.sqrt(np.mean(piece * piece))) < floor:
            piece[:] = 0.0
    return out


def level(audio: np.ndarray) -> np.ndarray:
    """Peak normalize, then lift soft speech toward a usable RMS."""
    x = np.asarray(audio, dtype=np.float32)
    if len(x) == 0:
        return x
    peak = float(np.max(np.abs(x)))
    if peak < 1e-5:
        return x.copy()
    x = x * (0.9 / peak)
    rms = float(np.sqrt(np.mean(x * x)))
    if rms < 1e-5:
        return x
    gain = min(_MAX_GAIN, _TARGET_RMS / rms)
    if gain > 1.05:
        x = np.asarray(x * gain, dtype=np.float32)
        peak = float(np.max(np.abs(x)))
        if peak > 0.95:
            x = np.asarray(x * (0.95 / peak), dtype=np.float32)
    return x


def prepare(audio: np.ndarray, profile: Any = None) -> np.ndarray:
    """Speech cleaned for recognition. Soft voices that VAD misses still get a boosted pass."""
    del profile
    if len(audio) == 0:
        return audio.astype(np.float32, copy=False)
    speech = speech_only(audio)
    if len(speech) < RATE // 5:
        # Quiet / low-pitch talk often fails Silero; keep the whole clip and boost it.
        speech = np.asarray(audio, dtype=np.float32)
    cleaned = level(gate(high_pass(speech)))
    if float(np.sqrt(np.mean(cleaned * cleaned))) < _GATE:
        return np.zeros(0, dtype=np.float32)
    return cleaned
