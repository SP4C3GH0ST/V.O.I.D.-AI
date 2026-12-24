"""Telling the owner's voice from V.O.I.D.'s own, which the microphone also hears through the speakers.

The words heard are compared with the words being spoken. Anything that is not an echo came from the owner.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

Word = tuple[str, float, float]
"""Text, start and end in seconds."""

_COMMANDS = {"stop", "wait", "enough", "quiet", "pause", "shush"}
_SIMILAR = 0.72


def _plain(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _echo(word: str, said: list[str]) -> bool:
    # Recognition of an echo is often off by a sound or splits a word in two.
    return any(
        word == s or (len(word) > 2 and (word in s or SequenceMatcher(None, word, s).ratio() >= _SIMILAR))
        for s in said
    )


def interruption(heard: list[Word], said: str) -> tuple[float, bool] | None:
    """When the owner started talking over `said`, and whether it was an order to stop. None for an echo."""
    spoken = _plain(said)
    # Numbers are said as words but heard as digits, so they tell nothing.
    words = [(plain, start) for text, start, _ in heard for plain in _plain(text) if not plain.isdigit()]
    new = [(word, start) for word, start in words if not _echo(word, spoken)]
    if order := next((start for word, start in new if word in _COMMANDS), None):
        return order, True
    if (len(new) >= 3 and len(new) * 2 >= len(words)) or (len(new) == 2 and len(words) == 2):
        return new[0][1], False
    return None
