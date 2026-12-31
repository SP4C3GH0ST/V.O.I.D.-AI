"""Removes V.O.I.D.'s own voice from what the microphone hears.

The speaker registers every sentence with the moment it becomes audible; the recorder passes each block of
microphone sound through WebRTC's echo canceller together with whatever was playing at that moment.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

import numpy as np
from pywebrtc_audio import AudioProcessor

from void.voice.clearer import LATE, Clearer
from void.voice.nearby import AHEAD, NearTalk, Played

RATE = 16_000
BLOCK = 320
"""Microphone sound arrives in blocks of 20 ms: the canceller works in steps of 10 ms."""
# An echo can only be found after its reference, so the reference is placed slightly early.
LEAD_S = 0.06
# A Bluetooth speaker plays later than Windows reports.
TAIL_S = 0.8
_RESYNC_S = 0.06
# How late the sound really comes back is measured from the sound itself, once a second.
_LOOK_S = 3
_MAX_LATE_S = 1.2
_SURE = 9.0
# A room rings on after the last sound.
_RINGS_S = 1.0
# What is left of an echo is much quieter than what came in. The owner's voice is not.
# Leftover below this fraction of input while TTS is playing is treated as echo and zeroed.
_LEFTOVER = 0.08
# Below this the end of a sentence is only its pause.
_SILENT = 0.01
# After AEC, residual above this fraction of the mic input means someone else is talking (the owner).
# Tuned near the AEC unit test (~0.30 kept for owner); 0.58 blocked real talk-over with a loud speaker.
_OWNER_RESIDUAL = 0.28


def lateness(near: np.ndarray, far: np.ndarray) -> float | None:
    """Seconds from `far` to its echo in `near`, or None when no echo stands out."""
    size = 1 << (len(near) + int(_MAX_LATE_S * RATE)).bit_length()
    cross = np.fft.rfft(near, size) * np.conj(np.fft.rfft(far, size))
    low, high = int(200 * size / RATE), int(4000 * size / RATE)
    cross[:low] = cross[high:] = 0
    peaks = np.abs(np.fft.irfft(cross / (np.abs(cross) + 1e-9), size))[: int(_MAX_LATE_S * RATE)]
    at = int(peaks.argmax())
    return at / RATE if peaks[at] > _SURE * float(np.sqrt(np.mean(peaks**2))) else None


def to_reference(samples: np.ndarray, rate: int) -> np.ndarray:
    """A whole sentence at 16 kHz. Done in one piece, so nothing above 8 kHz folds back into it."""
    if rate == RATE or len(samples) == 0:
        return np.asarray(samples, dtype=np.float32)
    count = round(len(samples) * RATE / rate)
    spectrum = np.fft.rfft(samples)
    return np.asarray(
        np.fft.irfft(spectrum[: count // 2 + 1], count) * (count / len(samples)), dtype=np.float32
    )


class EchoPath:
    """What is playing and when, shared by the speaker and the microphone. All times are `clock()` seconds."""

    clock = staticmethod(time.perf_counter)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._played: list[tuple[int, np.ndarray]] = []
        self._cleaner = AudioProcessor(sample_rate=RATE, echo_cancellation=True, noise_suppression=True)
        self._next: float | None = None
        self._late = 0.0
        self._late_known = False
        self._last_sound = 0
        self._recent: deque[tuple[np.ndarray, np.ndarray]] = deque(maxlen=_LOOK_S * RATE // BLOCK)
        self._since_look = 0
        self._loud_in = self._loud_out = 0.0
        self._before = self._after = 0.0
        self._counted = 0
        self._clearer = Clearer()
        self._delayed = np.zeros(LATE, dtype=np.float32)
        # One listens to the microphone as it is, one after the echo was removed. Which of them hears more depends
        # on how well this speaker's echo can be removed.
        self._others = (NearTalk(), NearTalk())
        self._sounded = Played()
        self.last_levels: tuple[float, float] | None = None
        """The levels last measured, also when the log took them first."""

    def played(self, samples: np.ndarray, rate: int, at: float) -> None:
        reference = to_reference(samples, rate)
        start = int((at - LEAD_S) * RATE)
        loud = np.flatnonzero(np.abs(reference) > _SILENT)
        with self._lock:
            self._played.append((start, reference))
            if len(loud):
                self._last_sound = max(self._last_sound, start + int(loud[-1]))

    def cut(self, at: float) -> None:
        """Playback was stopped: nothing registered after `at` is heard."""
        end = int((at - LEAD_S) * RATE)
        with self._lock:
            self._played = [(s, part[: max(0, end - s)]) for s, part in self._played if s < end]
            self._last_sound = min(self._last_sound, end)

    def start(self) -> None:
        """The microphone was opened."""
        with self._lock:
            self._next = None
            self._recent.clear()
            self._loud_in = self._loud_out = 0.0
            self._sounded.reset()
            for other in self._others:
                other.reset()
            self._cleaner.reset()
            self._clearer.reset()
            self._delayed = np.zeros(LATE, dtype=np.float32)

    def clean(self, block: np.ndarray, now: float) -> np.ndarray:
        """One block that ended at `now`, without the echo."""
        return self.clean_both(block, now)[0]

    def clean_both(self, block: np.ndarray, now: float) -> tuple[np.ndarray, np.ndarray]:
        """The block without the echo: gated (quiet leftovers zeroed while V.O.I.D. talks) and soft (not gated).

        The gate also silences an owner who talks more quietly than the speaker, so listening during a reply uses
        the soft stream, in which another voice stays clear (`clearer.py`). It is 28 ms behind.
        """
        with self._lock:
            began = now - len(block) / RATE
            # Counting samples is steadier than the arrival times, which jitter.
            if self._next is None or abs(began - self._next) > _RESYNC_S:
                self._next = began
            first = int(self._next * RATE)
            self._next += len(block) / RATE
            keep = first - int((_MAX_LATE_S + TAIL_S) * RATE)
            self._played = [(s, p) for s, p in self._played if s + len(p) > keep]
            near = np.ascontiguousarray(block, dtype=np.float32)
            self._measure(near, self._far(first, len(block)))
            far = self._far(first - int(self._late * RATE), len(block))
            result = np.asarray(self._cleaner.process(near, far), dtype=np.float32)
            soft = self._soft(near, far, result, first)
            if self._late_known and len(block) == BLOCK:
                self._sounded.look(self._far(first - int(self._late * RATE) - BLOCK, (AHEAD + 2) * BLOCK))
                for other, sound in zip(self._others, (near, soft), strict=True):
                    other.look(sound, self._sounded)
            loud_in, loud_out = float(np.dot(near, near)), float(np.dot(result, result))
            # About a tenth of a second of memory: shorter than a word, longer than a gap in one.
            self._loud_in = 0.8 * self._loud_in + loud_in
            self._loud_out = 0.8 * self._loud_out + loud_out
            if self._played:
                if self._loud_out < _LEFTOVER * self._loud_in:
                    result = np.zeros_like(result)
                    loud_out = 0.0
                self._before += loud_in
                self._after += loud_out
                self._counted += len(block)
            return result, soft

    def _soft(self, near: np.ndarray, far: np.ndarray, cancelled: np.ndarray, first: int) -> np.ndarray:
        """This block with V.O.I.D.'s voice taken out and every other voice left in."""
        if not self._clearer.works or len(near) != BLOCK:
            return cancelled.copy()
        heard_until = self._last_sound + int((self._late + _RINGS_S) * RATE)
        awake = self._late_known and bool(self._played) and first < heard_until
        clear = self._clearer.look(near, far, awake)[1]
        waiting = np.concatenate([self._delayed, cancelled])
        self._delayed = waiting[len(near) :]
        return waiting[: len(near)] if clear is None or not awake else clear

    def _far(self, first: int, count: int) -> np.ndarray:
        far = np.zeros(count, dtype=np.float32)
        for start, part in self._played:
            low, high = max(first, start), min(first + count, start + len(part))
            if low < high:
                far[low - first : high - first] += part[low - start : high - start]
        return far

    def _measure(self, near: np.ndarray, far: np.ndarray) -> None:
        self._recent.append((near, far))
        self._since_look += len(near)
        if self._since_look < RATE or len(self._recent) < RATE // BLOCK:
            return
        self._since_look = 0
        fars = np.concatenate([f for _, f in self._recent])
        if np.count_nonzero(fars) < RATE // 2:
            return
        found = lateness(np.concatenate([n for n, _ in self._recent]), fars)
        self._late_known = self._late_known or found is not None
        # The canceller follows small changes itself, and moving the reference makes it start over.
        if found is not None and abs(max(0.0, found - LEAD_S) - self._late) > 0.05:
            self._late = max(0.0, found - LEAD_S)
            self._clearer.room.forget()

    def clear_for(self) -> float | None:
        """Seconds of the newest microphone sound that V.O.I.D.'s own voice can no longer be in.

        None while it is not known how late the voice comes back in this room.
        """
        with self._lock:
            if not self._late_known or self._next is None:
                return None
            return max(0.0, self._next - self._last_sound / RATE - LEAD_S - self._late)

    def owner_talking(self) -> bool:
        """True when the mic still has strong speech after echo removal — that is the owner, not TTS.

        Works without a voice profile. Pure echo collapses under `_LEFTOVER`; the owner's voice does not.
        When no playback reference was registered (e.g. SAPI fallback), do not hard-block barge-in.
        """
        with self._lock:
            if self._loud_in < 1e-8:
                return False
            if not self._played:
                return True
            return self._loud_out >= _OWNER_RESIDUAL * self._loud_in

    def suspicion(self) -> float:
        """How much of the last moments cannot be V.O.I.D.'s own voice: 1 is the most it ever causes by itself."""
        with self._lock:
            return max(other.suspicion for other in self._others)

    def others_for(self) -> float:
        """Seconds of the last 1.5 in which something was heard that V.O.I.D. did not play."""
        with self._lock:
            return max(other.heard_s for other in self._others)

    def others_since(self) -> float:
        """How many seconds ago that began."""
        with self._lock:
            return max(other.began_s for other in self._others)

    def knows_room(self) -> bool:
        with self._lock:
            return any(other.knows_room for other in self._others)

    def was_someone(self, talking: bool) -> None:
        """Whether there really was someone, so that it learns from its own voice only."""
        with self._lock:
            for other in self._others:
                other.someone() if talking else other.nobody()

    def levels(self) -> tuple[float, float] | None:
        """Microphone level while V.O.I.D. spoke, and what was left after echo removal, in dB. Resets the count."""
        with self._lock:
            before, after, count = self._before, self._after, self._counted
            self._before = self._after = 0.0
            self._counted = 0
        if count < RATE // 2:
            return None
        found = 10 * math.log10(before / count + 1e-10), 10 * math.log10(after / count + 1e-10)
        self.last_levels = found
        return found

    def report(self) -> str | None:
        """How much was removed since the last report, for the log. Levels only, never sound."""
        found = self.levels()
        if found is None:
            return None
        level, left = found
        late = self._late * 1000
        return (
            f"microphone {level:.0f} dB while speaking, {left:.0f} dB after echo removal, {late:.0f} ms late"
        )
