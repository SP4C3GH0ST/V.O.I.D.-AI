"""Notices that someone in the room is talking while V.O.I.D. talks too, without knowing anybody's voice.

Removing the echo leaves a distorted rest when the speaker is loud, and that rest sounds like speech. So it is learned,
pitch by pitch, how much of V.O.I.D.'s own voice comes back, how late, and how much that varies. Sound that this
cannot explain, at many pitches at once and for longer than a click, was made by someone else.

What is learned belongs to the room and the speaker, not to a person, and it goes on being learned with every reply.
This only raises the suspicion: V.O.I.D. then holds its breath for a moment and listens without its own voice.
"""

from __future__ import annotations

from collections import deque

import numpy as np

RATE = 16_000
STEP = 320
"""One look: 20 ms, the size of a microphone block."""
AHEAD = 5
"""The reference is read this many looks early, because the echo is not always as late as it was a moment ago."""
_SIZE = 640
_LOW_HZ, _HIGH_HZ = 180.0, 6000.0
_BANDS = 32
# An echo is explained by what was played up to a third of a second before it.
_TAPS = 16
_SPREAD = 4  # the speaker's own distortion follows the loudness of the whole voice, more coarsely
_KEPT = 600  # looks learned from: twelve seconds of its own voice
_ENOUGH = 140
_WINDOW = 16  # a third of a second: longer than a click, shorter than two words
_MOST = 4.0
_UNIT_DB = 3.0
_RARE = 0.92
_USUAL_KEPT = 3000
# Never trusts a room to be better than this, however quiet it was so far.
_LEAST = 0.09
_LONG = 75
_SETTLED = 1250  # looks after which it is sure of a room: 25 seconds of its own voice
_OFTEN = 0.985
_ROOM = 1.2
_KNOWN = 100
# The echo canceller needs a moment to get used to each reply, and more of the voice is left meanwhile. So those looks
# are judged by themselves, and do not make it deaf for the rest.
_EARLY = 200


def _edges() -> np.ndarray:
    hz = np.geomspace(_LOW_HZ, _HIGH_HZ, _BANDS + 1)
    return np.asarray(np.unique(np.round(hz * _SIZE / RATE).astype(int)))


_EDGES = _edges()
_COUNT = len(_EDGES) - 1
_WIDTH = np.diff(_EDGES)
_HANN = np.hanning(_SIZE).astype(np.float32)
_TERMS = _TAPS + AHEAD
_ALL = _TERMS + len(range(0, _TERMS, _SPREAD))


def _power(sound: np.ndarray) -> np.ndarray:
    spectrum = np.abs(np.fft.rfft(sound * _HANN)) ** 2 / _SIZE**2
    return np.asarray(np.add.reduceat(spectrum, _EDGES, axis=-1)[..., :_COUNT] / _WIDTH)


def _explain(played: np.ndarray, heard: np.ndarray) -> np.ndarray:
    """How much of `heard` each earlier moment of `played` accounts for. Never less than nothing."""
    weight = (heard + np.quantile(heard, 0.1) + 1e-13) ** -0.75
    rows, want = played * weight[:, None], heard * weight
    square = rows.T @ rows
    square += (1e-3 * np.trace(square) / len(square) + 1e-12) * np.eye(len(square))
    right = rows.T @ want
    found = np.maximum(np.linalg.solve(square, right), 0)
    size = float(np.linalg.norm(square, 2)) or 1.0
    for _ in range(25):
        found = np.maximum(found - (square @ found - right) / size, 0)
    return np.asarray(found)


class Played:
    """What was played lately, pitch by pitch, for the ears that share it."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.rows = np.zeros((_ALL, _COUNT))
        self.sounding = False
        self._ring = np.zeros((_TERMS, _COUNT))

    def look(self, recent: np.ndarray) -> None:
        """The reference from the block before this one to AHEAD blocks after it, as far as it is known already.

        A wired speaker plays a sound almost as soon as it is known, so the newest moments are read again each time.
        """
        frames = np.lib.stride_tricks.sliding_window_view(recent, _SIZE)[::STEP]
        newest = _power(frames)[::-1]
        self._ring = np.concatenate([newest, self._ring[AHEAD:-1]])
        whole = self._ring.mean(axis=1)
        self.sounding = float(whole.max()) > 1e-9
        self.rows = np.concatenate([self._ring, np.repeat(whole[::_SPREAD, None], _COUNT, axis=1)])


class NearTalk:
    """Fed every microphone block. `suspicion` is 1 at the most that V.O.I.D.'s own voice causes."""

    def __init__(self) -> None:
        self._played = np.zeros((_KEPT, _ALL, _COUNT))
        self._heard = np.zeros((_KEPT, _COUNT))
        self._good = np.zeros(_KEPT, dtype=bool)
        self._at = 0
        self._weights = np.zeros((_COUNT, _ALL))
        self._floor = np.full(_COUNT, 1e-9)
        self._most_usual = np.zeros(_COUNT)
        self._ready = False
        self._turn = 0
        self._usual = np.zeros((2, _USUAL_KEPT))
        self._usual_at = [0, 0]
        self._learned = 0
        self._most = [0.0, 0.0]
        self.reset()

    def reset(self) -> None:
        """The microphone was opened again. What was learned about the room is kept."""
        self._near = np.zeros(_SIZE, dtype=np.float32)
        self._scores = np.zeros(_LONG)
        self._looks = 0
        self._recent: deque[tuple[int, float, int]] = deque()
        self._sounded = 0

    @property
    def knows_room(self) -> bool:
        return self._learned >= _KNOWN

    @property
    def _limit(self) -> float:
        # In a room it has only just begun to hear, nothing is certain yet.
        most = max(self._most) if self._sounded < _EARLY else self._most[1] or self._most[0]
        return max(_LEAST, most) * (1.0 + 0.8 * max(0.0, 1.0 - self._learned / _SETTLED))

    @property
    def suspicion(self) -> float:
        return float(self._scores[-_WINDOW:].mean()) / self._limit if self.knows_room else 0.0

    @property
    def heard_s(self) -> float:
        """Seconds of the last 1.5 in which someone else was heard. A knock is short, two words are not."""
        loud = np.count_nonzero(self._scores > 1.5 * self._limit) if self.knows_room else 0
        return int(loud) * STEP / RATE

    @property
    def began_s(self) -> float:
        """How long ago the voice that is heard now, or was a moment ago, began."""
        quiet = first = 0
        for ago, score in enumerate(self._scores[::-1], 1):
            if score > self._limit:
                first, quiet = ago, 0
            else:
                quiet += 1
                if quiet > 12:
                    break
        return first * STEP / RATE

    def nobody(self) -> None:
        """Nobody was talking after all: what sounded like it is part of this room."""
        while self._recent:
            self._learn(*self._recent.popleft())

    def someone(self) -> None:
        """Someone was talking, so the last moments say nothing about the room."""
        self._recent.clear()

    def _learn(self, at: int, level: float, late: int, *, sure: bool = True) -> None:
        if not sure and level > self._limit:
            # Perhaps someone it did not notice. Unheard words must not make it a little more deaf each time, so this
            # counts as no more than usual until it was looked into (`nobody`).
            level = self._most[late] / _ROOM
        else:
            self._good[at] = True
        self._usual[late, self._usual_at[late] % _USUAL_KEPT] = level
        self._usual_at[late] += 1
        self._learned += 1
        if self._usual_at[late] % 25 == 0:
            # Not the very most: one door that slammed must not make it deaf for a minute.
            known = self._usual[late, : min(self._usual_at[late], _USUAL_KEPT)]
            self._most[late] = _ROOM * float(np.quantile(known, _OFTEN))

    def look(self, near: np.ndarray, played: Played) -> float:
        """One block of microphone sound, once `played` has looked too. Returns this block's score."""
        self._near = np.concatenate([self._near[len(near) :], near])
        heard = _power(self._near)
        score = 0.0
        self._looks += 1
        # What was played before the microphone was opened may still be in the room.
        if self._ready and self._looks > _TERMS:
            own = np.einsum("bt,tb->b", self._weights, played.rows) + self._floor
            above = 10 * np.log10(heard / own + 1e-9) - self._most_usual
            score = float(np.clip(above / _UNIT_DB, 0.0, _MOST).mean())
        self._scores = np.concatenate([self._scores[1:], [score]])
        if played.sounding and self._looks > _TERMS:
            self._keep(played.rows, heard)
        return score

    def _keep(self, rows: np.ndarray, heard: np.ndarray) -> None:
        self._sounded += 1
        at = self._at % _KEPT
        self._played[at], self._heard[at], self._at = rows, heard, self._at + 1
        # Learned from a little later, in case it turns out that someone was talking.
        self._good[at] = not self._ready
        if self._ready:
            self._recent.append((at, float(self._scores[-_WINDOW:].mean()), int(self._sounded >= _EARLY)))
            if len(self._recent) > _LONG:
                self._learn(*self._recent.popleft(), sure=self._learned < _SETTLED // 3)
        if self._at < _ENOUGH:
            return
        if self._ready:
            self._fit(self._turn)
            self._turn = (self._turn + 1) % _COUNT
        else:
            for pitch in range(_COUNT):
                self._fit(pitch)
            self._ready = True

    def _fit(self, pitch: int) -> None:
        good = np.flatnonzero(self._good[: min(self._at, _KEPT)])
        if len(good) < _ENOUGH // 2:
            return
        played, heard = self._played[good, :, pitch], self._heard[good, pitch]
        floor = float(np.quantile(heard, 0.02)) * 1.5 + 1e-12
        weights = _explain(played, np.maximum(heard - floor, 0))
        above = 10 * np.log10(heard / (played @ weights + floor) + 1e-9)
        self._weights[pitch], self._floor[pitch] = weights, floor
        # What is left of an echo comes and goes, so only what is loud even for that counts.
        self._most_usual[pitch] = max(3.0, float(np.quantile(above, _RARE)))
