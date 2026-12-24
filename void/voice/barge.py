"""Telling the owner's voice from V.O.I.D.'s own, which the microphone also hears through the speakers.

The words heard are compared with the words being spoken. Anything that is not an echo came from the owner.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

Word = tuple[str, float, float]
"""Text, start and end in seconds."""

_COMMANDS = {
    "stop",
    "wait",
    "enough",
    "quiet",
    "pause",
    "shush",
    "cancel",
    "halt",
    "silence",
    "hold",
}
# Multi-word cut-ins heard as separate tokens.
_COMMAND_PHRASES = (("shut", "up"), ("hold", "on"), ("hang", "on"), ("cut", "it"))
_SIMILAR = 0.72


def _plain(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _echo(word: str, said: list[str]) -> bool:
    # Recognition of an echo is often off by a sound or splits a word in two.
    return any(
        word == s or (len(word) > 2 and (word in s or SequenceMatcher(None, word, s).ratio() >= _SIMILAR))
        for s in said
    )


def _matches(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) > 2 and SequenceMatcher(None, a, b).ratio() >= _SIMILAR)


def without_echo(text: str, said: str) -> str:
    """What the owner said in `text`, when it may begin with the end of what V.O.I.D. was saying.

    Only three or more words in the same order as `said` count, so the owner can still answer "continue" to "shall
    I continue?".
    """
    spoken = _plain(said)
    pieces = [(m.group(), m.end()) for m in re.finditer(r"[A-Za-z0-9']+", text)]
    words = [w.lower() for w, _ in pieces]
    if not words or not spoken:
        return text
    best = 0
    for start in range(len(spoken)):
        at, matched, misses, end = start, 0, 0, 0
        for i, word in enumerate(words):
            # The echo is often misheard: allow one wrong word between right ones.
            if at < len(spoken) and _matches(word, spoken[at]):
                matched, misses, end = matched + 1, 0, i + 1
            elif misses or not matched:
                break
            else:
                misses = 1
            at += 1
        if matched >= 3 and matched * 4 >= end * 3:
            best = max(best, end)
    if best < len(words):
        # Misheard all through: still an echo when most words are there, in order.
        same = sum(m.size for m in SequenceMatcher(None, words, spoken, autojunk=False).get_matching_blocks())
        if same >= 4 and same * 10 >= len(words) * 7:
            return ""
    if not best:
        return text
    return text[pieces[best - 1][1] :].lstrip(" .,;:!?-\u2026") if best < len(words) else ""


_OPEN_END = re.compile(
    r"(\.\.\.|\u2026|,|-|\b(and|or|but|so|because|to|the|a|an|of|for|with|about|in|on|my|your|if|when|that|which|"
    r"like|is|are|um|uh|also|then|please|make|create|write|find|get|tell|give|can|could|would|should|"
    r"research|open|save|into|from|as|at|by|into))\W*$",
    re.IGNORECASE,
)


def unfinished(text: str) -> bool:
    """Whether the owner probably only stopped to think."""
    return bool(_OPEN_END.search(text)) and not text.rstrip().endswith(("?", "!"))


def interruption(heard: list[Word], said: str) -> tuple[float, bool] | None:
    """When the owner started talking over `said`, and whether it was an order to stop. None for an echo."""
    spoken = _plain(said)
    # Numbers are said as words but heard as digits, so they tell nothing.
    words = [(plain, start) for text, start, _ in heard for plain in _plain(text) if not plain.isdigit()]
    new = [(word, start) for word, start in words if not _echo(word, spoken)]
    plains = [w for w, _ in new]
    for a, b in _COMMAND_PHRASES:
        for i in range(len(plains) - 1):
            if plains[i] == a and plains[i + 1] == b:
                return new[i][1], True
    if order := next((start for word, start in new if word in _COMMANDS), None):
        return order, True
    # A single clear "stop" sometimes arrives alone.
    if len(new) == 1 and new[0][0] in _COMMANDS:
        return new[0][1], True
    if (len(new) >= 3 and len(new) * 2 >= len(words)) or (len(new) == 2 and len(words) == 2):
        return new[0][1], False
    return None
