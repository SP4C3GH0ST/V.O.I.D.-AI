"""Mouth shapes measured from speech audio, so the face moves with the sound that is actually played."""

from __future__ import annotations

import numpy as np

MOUTH_FPS = 40
_WINDOW_S = 0.04

# How loud (in the middle band) and how hissy each kind of sound is.
_CLOSED, _TEETH, _PAUSE = "mbp", "fv", " .,;:!?—…"
_VOWEL, _SONORANT = (0.9, 0.0), (0.55, 0.05)
_SOUNDS: dict[str, tuple[float, float]] = {
    **dict.fromkeys("ɑɐaæʌəɚɛeɜɪiɔoɒʊuᵻ", _VOWEL),  # noqa: RUF001
    **dict.fromkeys("lrɹɾjwnŋðɡ", _SONORANT),  # noqa: RUF001
    **dict.fromkeys("mv", (0.35, 0.05)),
    **dict.fromkeys("pbtdkg", (0.1, 0.1)),
    **dict.fromkeys("szʃʒθf", (0.25, 0.9)),
    "h": (0.35, 0.3),
    **dict.fromkeys(_PAUSE, (0.0, 0.0)),
}
_LENGTH = {_VOWEL: 1.5, _SONORANT: 0.8}


def _align(phonemes: str, middle: np.ndarray, hissing: np.ndarray) -> list[str]:
    """The sound being made in each frame: the best in-order fit of `phonemes` to the measured audio."""
    sounds = [" ", *(p for p in phonemes if p in _SOUNDS), " "]
    count = len(middle)
    if len(sounds) < 3 or len(sounds) > count:
        return [" "] * count
    want = np.array([_SOUNDS[s] for s in sounds])
    length = np.array([0.4 if s in _PAUSE else _LENGTH.get(_SOUNDS[s], 1.0) for s in sounds])
    centre = (np.cumsum(length) - length / 2) / length.sum()
    active = np.flatnonzero(middle > 0.15)
    first, last = (active[0], active[-1]) if len(active) else (0, count - 1)
    place = (np.arange(count) - first) / max(1, last - first)
    cost = (
        (middle[:, None] - want[:, 0]) ** 2
        + (hissing[:, None] - want[:, 1]) ** 2
        + 12 * (place[:, None] - centre) ** 2
    )
    total = np.full(len(sounds), np.inf)
    total[0] = cost[0, 0]
    advanced = np.zeros((count, len(sounds)), dtype=bool)
    for frame in range(1, count):
        before = np.concatenate([[np.inf], total[:-1]])
        advanced[frame] = before < total
        total = np.minimum(before, total) + cost[frame]
    at, path = len(sounds) - 1, []
    for frame in range(count - 1, -1, -1):
        path.append(sounds[at])
        at -= int(advanced[frame, at])
    return path[::-1]


def mouth_track(samples: np.ndarray, rate: int, phonemes: str = "") -> list[list[int]]:
    """One [open, wide, closed, teeth] row per 1/MOUTH_FPS s, each 0 to 100. Wide runs from rounded (oo) to spread (ee).

    Opening follows loudness and the first formant (high for "ah", low for "oo" and "ee"); width follows the
    second formant. Hiss such as "s" is made with the teeth nearly closed. With
    `phonemes` the lips also meet for m, b and p, and touch the teeth for f and v.
    """
    hop, size = rate // MOUTH_FPS, int(rate * _WINDOW_S)
    count = -(-len(samples) // hop)
    if count == 0:
        return []
    padded = np.concatenate([np.zeros(size // 2), samples, np.zeros(size + hop)])
    frames = np.stack([padded[i * hop : i * hop + size] for i in range(count)]) * np.hanning(size)
    power = np.abs(np.fft.rfft(frames)) ** 2
    hz = np.fft.rfftfreq(size, 1 / rate)

    def band(low: float, high: float) -> tuple[np.ndarray, np.ndarray]:
        inside = (hz >= low) & (hz < high)
        energy = power[:, inside].sum(axis=1)
        return energy, (power[:, inside] * hz[inside]).sum(axis=1) / (energy + 1e-9)

    voiced, first = band(200, 850)
    _, second = band(800, 2800)
    hiss, _ = band(3500, 9000)
    level = 10 * np.log10(voiced + 1e-9)
    loud = np.clip((level - (np.percentile(level, 95) - 26)) / 24, 0, 1)
    if np.max(np.abs(samples)) < 1e-3:
        loud = np.zeros(count)
    opening = loud * (0.35 + 0.65 * np.clip((first - 330) / 330, 0, 1))
    wide = np.clip((second - 1050) / 900, 0, 1)
    hissing = hiss > voiced * 1.5
    opening = np.where(hissing, np.minimum(opening, 0.15), opening)
    wide = np.where(hissing, 0.7, wide)
    wide = 0.5 + (wide - 0.5) * np.clip(loud * 2, 0, 1)  # at rest between words

    def smooth(x: np.ndarray) -> np.ndarray:
        return np.convolve(np.pad(x, 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")

    middle, _ = band(500, 3000)
    height = 10 * np.log10(middle + 1e-9)
    middle_loud = np.clip((height - (np.percentile(height, 95) - 26)) / 24, 0, 1) * (loud.max() > 0)
    made = _align(phonemes, middle_loud, hissing.astype(float) * (loud.max() > 0))
    closed = np.array([sound in _CLOSED for sound in made], dtype=float)
    teeth = np.array([sound in _TEETH for sound in made], dtype=float)
    shape = [smooth(opening), smooth(wide), smooth(closed), smooth(teeth)]
    return np.rint(np.stack(shape, axis=1) * 100).astype(int).tolist()  # type: ignore[no-any-return]
