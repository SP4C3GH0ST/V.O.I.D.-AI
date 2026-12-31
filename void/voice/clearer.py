"""Lets words be understood that are said while V.O.I.D. itself is talking.

The echo canceller in `echo.py` leaves little of V.O.I.D.'s own voice, but under a loud speaker it takes most of the
other voice with it. Here the echo is removed in two gentler steps: a filter that learns the room subtracts what it
can predict, and a small network (DTLN-aec, see models/LICENSE.txt) separates the rest from whoever else is talking.

Measured in simulated rooms with the speaker 12 dB louder at the microphone than the person, share of words read
correctly: 9% after the canceller, 69% after these two steps (docs/PROGRESS.md, H19).
"""

from __future__ import annotations

import logging
import time
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger("void.voice")

BLOCK = 320
_MODEL = Path(__file__).parent / "models" / "echo.onnx"
_FRAME = 512
_HOP = 128
_UNITS = 256
LATE = _FRAME - _HOP + _HOP // 2
"""The network needs to hear this many samples more before a moment is finished: 28 ms."""
_PARTS = 14  # the filter reaches back 280 ms, about as long as a living room rings
_FORGET = 0.9995
# Of the 20 ms each block lasts. A PC that needs longer than this goes without, or sound would be lost.
_MOST_MS = 11.0
_JUDGED = 250


@cache
def _session() -> Any:
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.log_severity_level = 3
    return onnxruntime.InferenceSession(str(_MODEL), options, providers=["CPUExecutionProvider"])


class RoomFilter:
    """Learns how the room changes V.O.I.D.'s voice on its way to the microphone, and subtracts it.

    A frequency-domain Kalman filter in parts of one block each: it learns fast, and holds still while someone else
    is talking.
    """

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        """Sound comes back at another moment than before, so what was learned is wrong."""
        bins = BLOCK + 1
        self._weights = np.zeros((_PARTS, bins), dtype=complex)
        self._unsure = np.ones((_PARTS, bins))
        self._played = np.zeros((_PARTS, bins), dtype=complex)
        self._rest = np.full(bins, 1e-3)
        self._last = np.zeros(BLOCK)

    def reset(self) -> None:
        """The microphone was opened again. The room is the same."""
        self._played[:] = 0
        self._last = np.zeros(BLOCK)

    def step(self, near: np.ndarray, far: np.ndarray) -> np.ndarray:
        self._played = np.roll(self._played, 1, axis=0)
        self._played[0] = np.fft.rfft(np.concatenate([self._last, far]))
        self._last = np.asarray(far, dtype=float)
        power = np.abs(self._played) ** 2
        if not power.any():
            return near
        echo = np.fft.irfft((self._weights * self._played).sum(axis=0))[BLOCK:]
        left = near - echo
        error = np.fft.rfft(np.concatenate([np.zeros(BLOCK), left]))
        self._rest = 0.6 * self._rest + 0.4 * np.abs(error) ** 2
        gain = self._unsure / ((power * self._unsure).sum(axis=0) + 2 * self._rest + 1e-6)
        change = np.fft.irfft(gain * np.conj(self._played) * error, axis=1)
        change[:, BLOCK:] = 0
        self._weights = _FORGET * (self._weights + np.fft.rfft(change, axis=1))
        self._unsure = (
            _FORGET**2 * (1 - 0.5 * gain * power) * self._unsure
            + (1 - _FORGET**2) * np.abs(self._weights) ** 2
        )
        return np.asarray(left, dtype=np.float32)


class Separator:
    """The network. Runs on one processor core, and only while V.O.I.D. can be heard."""

    def __init__(self) -> None:
        self._run = _session().run
        # Kept from one reply to the next: it takes the network four seconds to get used to a room.
        self._states = np.zeros((8, 1, _UNITS), dtype=np.float32)
        self.reset()

    def reset(self) -> None:
        self._near = np.zeros((1, _FRAME), dtype=np.float32)
        self._far = np.zeros((1, _FRAME), dtype=np.float32)
        self._rest()

    def _rest(self) -> None:
        self._sum = np.zeros((1, _FRAME), dtype=np.float32)
        self._hops = 0

    def step(self, near: np.ndarray, far: np.ndarray, awake: bool) -> np.ndarray:
        """Takes the next samples, a multiple of 8 ms, and returns as many: those that are finished by now."""
        plain = np.concatenate([self._near[0], near])
        done = plain[_HOP : _HOP + len(near)]
        if not awake:
            self._near = plain[None, -_FRAME:]
            self._far = np.concatenate([self._far[0], far])[None, -_FRAME:]
            if self._hops:
                self._rest()
            return done
        found, self._near, self._far, self._sum, self._states = self._run(
            None,
            {
                "near": near.reshape(-1, _HOP),
                "far": far.reshape(-1, _HOP),
                "near_frame": self._near,
                "far_frame": self._far,
                "sum": self._sum,
                "states": self._states,
            },
        )
        # The first ones are not complete: each moment is the sum of four looks at it.
        skip = max(0, _FRAME // _HOP - 1 - self._hops) * _HOP
        self._hops += len(near) // _HOP
        return np.concatenate([done[:skip], found.reshape(-1)[skip:]])


class Clearer:
    """Both steps, fed the blocks of the microphone. What comes out is `LATE` samples behind."""

    def __init__(self) -> None:
        self.room = RoomFilter()
        self._network: Separator | None = None
        self._resting: Separator | None = None
        try:
            self._network = Separator()
        except Exception:
            log.exception("cannot separate voices on this PC; using the echo canceller alone")
        self._spent = 0.0
        self._judged = 0
        self.reset()

    @property
    def works(self) -> bool:
        return self._network is not None

    def reset(self) -> None:
        self.room.reset()
        # The PC may only have been busy. A conversation later it gets another try.
        self._network, self._resting = self._network or self._resting, None
        if self._network is not None:
            self._network.reset()
        self._waiting = [np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float32)]
        self._ready = np.zeros(LATE - (_FRAME - _HOP), dtype=np.float32)

    def look(self, near: np.ndarray, far: np.ndarray, awake: bool) -> tuple[np.ndarray, np.ndarray | None]:
        """One block, after the filter and after the network. `awake`: V.O.I.D. can still be heard in the room."""
        rest = self.room.step(near, far) if awake else near
        network = self._network
        if network is None:
            return rest, None
        began = time.thread_time()
        near_, far_ = (
            np.concatenate([left, np.asarray(new, dtype=np.float32)])
            for left, new in zip(self._waiting, (rest, far), strict=True)
        )
        whole = len(near_) // _HOP * _HOP
        self._waiting = [near_[whole:], far_[whole:]]
        ready = np.concatenate([self._ready, network.step(near_[:whole], far_[:whole], awake)])
        self._ready = ready[len(near) :]
        if awake:
            self._judge(time.thread_time() - began)
        return rest, ready[: len(near)]

    def _judge(self, took: float) -> None:
        self._spent += took
        self._judged += 1
        if self._judged < _JUDGED:
            return
        ms, self._spent, self._judged = self._spent / self._judged * 1000, 0.0, 0
        if ms > _MOST_MS:
            log.warning(
                "separating voices takes %.0f ms of every 20 ms now; going on without it for a while", ms
            )
            self._network, self._resting = None, self._network
