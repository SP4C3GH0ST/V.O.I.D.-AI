"""Mouth shapes measured from speech audio, so the face moves with the sound that is actually played."""

from __future__ import annotations

import numpy as np

MOUTH_FPS = 40
_WINDOW_S = 0.04


def mouth_track(samples: np.ndarray, rate: int) -> list[list[int]]:
    """One [open, wide] pair per 1/MOUTH_FPS s, each 0 to 100. Wide runs from rounded (oo) to spread (ee).

    Opening follows loudness and the first formant (high for "ah", low for "oo" and "ee"); width follows the
    second formant. Hiss such as "s" is made with the teeth nearly closed.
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

    return np.rint(np.stack([smooth(opening), smooth(wide)], axis=1) * 100).astype(int).tolist()  # type: ignore[no-any-return]
