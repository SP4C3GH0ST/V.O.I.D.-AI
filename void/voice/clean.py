"""Prepare microphone sound for recognition: keep speech, drop noise, lift quiet voices.

Used before Whisper runs. Does not write anything to disk. Whose voice it is is decided separately.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from void.voice.voiceprint import RATE, speech_only

# Soft / low-pitch speech sits under higher floors and was zeroed — keep deep voices.
_GATE = 0.0009
_HP_HZ = 50.0
# Bring quiet talk up to a usable level without clipping loud talk.
_TARGET_RMS = 0.14
_MAX_GAIN = 28.0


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


def keep_owner(audio: np.ndarray, profile: Any) -> np.ndarray:
    """Keep only spans that sound like an allowed person. VOID's own TTS must never reach Whisper."""
    from void.voice.voiceprint import speech_spans

    if profile is None or len(audio) == 0:
        return audio
    spans = speech_spans(audio)
    if not spans:
        return audio
    kept: list[np.ndarray] = []
    for start, end in spans:
        chunk = audio[start:end]
        try:
            margin = profile.margin(chunk)
        except Exception:
            # Too short to score (e.g. "Stop") — keep; whole-turn ID still applies.
            kept.append(chunk)
            continue
        # Positive margin only: soft-negative was VOID echo leaking through as "yeah" / "sorry".
        if margin is None:
            kept.append(chunk)
        elif margin > 0.0:
            kept.append(chunk)
    if not kept:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(kept)


def prepare(audio: np.ndarray, profile: Any = None) -> np.ndarray:
    """Speech cleaned for recognition. Soft / low / high pitch all get a boosted pass."""
    if len(audio) == 0:
        return audio.astype(np.float32, copy=False)
    raw = np.asarray(audio, dtype=np.float32)
    # With a profile: never fall back to raw echo. Empty means "that was VOID / noise — ignore".
    if profile is not None:
        source = keep_owner(raw, profile)
        if len(source) < RATE // 4:
            return np.zeros(0, dtype=np.float32)
    else:
        source = raw
    speech = speech_only(source)
    if len(speech) < RATE // 5:
        # Quiet / low-pitch talk often fails Silero; keep the whole clip and boost it —
        # but not pure hiss that was never speech.
        if float(np.sqrt(np.mean(np.asarray(source, dtype=np.float32) ** 2))) < _GATE:
            return np.zeros(0, dtype=np.float32)
        speech = np.asarray(source, dtype=np.float32)
    cleaned = level(gate(high_pass(speech)))
    if float(np.sqrt(np.mean(cleaned * cleaned))) < _GATE:
        # Last resort: level the raw clip without gating (deep quiet voices).
        cleaned = level(high_pass(source))
        if float(np.sqrt(np.mean(cleaned * cleaned))) < _GATE:
            return np.zeros(0, dtype=np.float32)
    return cleaned
