"""Prepare microphone sound for recognition: keep speech, drop noise, even out the level.

Used before Whisper runs. Does not write anything to disk. Whose voice it is is decided separately
(voiceprints), so this path never chops words by speaker — that was dropping real speech mid-reply.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from void.voice.voiceprint import RATE, speech_only

# Below this, a block is treated as silence and zeroed. Soft speech still passes.
_GATE = 0.005
# Cut rumble and fan noise that steals Whisper's attention.
_HP_HZ = 80.0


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
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak < 1e-4:
        return audio.astype(np.float32, copy=False)
    return np.asarray(audio * (0.9 / peak), dtype=np.float32)


def prepare(audio: np.ndarray, profile: Any = None) -> np.ndarray:
    """Speech only, cleaned for recognition. `profile` is ignored (kept for call-site compatibility)."""
    del profile
    if len(audio) == 0:
        return audio.astype(np.float32, copy=False)
    speech = speech_only(audio)
    if len(speech) == 0:
        return np.zeros(0, dtype=np.float32)
    return level(gate(high_pass(speech)))
