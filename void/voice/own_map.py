"""Live map of VOID's own voice as the room hears it through the speakers.

While TTS plays, confirmed echo (after AEC collapse) is folded into a running voiceprint.
Anything that matches this signature is never treated as the owner — during barge-in or after.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from void.voice.voiceprint import MIN_VOICE_S, RATE, speech_only, voiceprint

_LONGEST_S = 4.0
# How close to the live VOID print counts as "that's me" (stricter = fewer owner STOPs vetoed).
_SELF_SIM = 0.50
# Prefer VOID over owner by at least this much when both prints exist.
_SELF_MARGIN = 0.03


class OwnMap:
    """Session voice signature for VOID, updated from room echo while speaking."""

    def __init__(self, model: Path) -> None:
        self._model = model
        self._print: np.ndarray | None = None
        self._n = 0

    @property
    def ready(self) -> bool:
        return self._print is not None and self._n >= 2

    def seed(self, print_: np.ndarray | None) -> None:
        """Start from the profile's stored VOID print when voice setup was completed."""
        if print_ is None:
            return
        self._print = np.asarray(print_, dtype=np.float32)
        self._n = max(self._n, 3)

    def note_echo(self, audio: np.ndarray) -> None:
        """Fold a mic clip that is already known to be leftover TTS (not the owner)."""
        if not self._model.is_file() or len(audio) < int(MIN_VOICE_S * RATE):
            return
        speech = speech_only(np.asarray(audio, dtype=np.float32))
        if len(speech) < int(MIN_VOICE_S * RATE):
            return
        found = voiceprint(speech[-int(_LONGEST_S * RATE) :], self._model)
        if self._print is None:
            self._print = found
            self._n = 1
            return
        # Slow blend so one bad frame cannot overwrite the map.
        w = min(0.22, 1.0 / (self._n + 2))
        mixed = (1.0 - w) * self._print + w * found
        self._print = np.asarray(mixed / (np.linalg.norm(mixed) + 1e-9), dtype=np.float32)
        self._n += 1

    def is_self(
        self,
        audio: np.ndarray,
        *,
        owner: np.ndarray | None = None,
    ) -> bool | None:
        """True when this sounds like VOID. None when the clip is too short to judge."""
        if self._print is None or not self._model.is_file():
            return None
        speech = speech_only(np.asarray(audio, dtype=np.float32))
        if len(speech) < int(MIN_VOICE_S * RATE):
            return None
        found = voiceprint(speech[-int(_LONGEST_S * RATE) :], self._model)
        to_own = float(found @ self._print)
        if owner is not None:
            to_owner = float(found @ owner)
            # Owner wins ties — never treat the enrolled voice as VOID.
            if to_owner >= to_own:
                return False
            if to_own - to_owner >= _SELF_MARGIN:
                return True
        if to_own >= _SELF_SIM:
            return True
        return False
