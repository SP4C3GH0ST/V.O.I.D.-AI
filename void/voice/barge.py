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
# Stricter for orders: an echo of "stock" must not be taken for "stop".
_ORDER_ECHO = 0.6


def _plain(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _echo(word: str, said: list[str]) -> bool:
    # Recognition of an echo is often off by a sound or splits a word in two.
    return any(
        word == s or (len(word) > 2 and (word in s or SequenceMatcher(None, word, s).ratio() >= _SIMILAR))
        for s in said
    )


def _sounds_said(word: str, said: list[str]) -> bool:
    return any(
        word == s or (len(s) > 2 and SequenceMatcher(None, word, s).ratio() >= _ORDER_ECHO) for s in said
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
        # Misheard all through: still an echo when almost every word matches and little is left.
        same = sum(m.size for m in SequenceMatcher(None, words, spoken, autojunk=False).get_matching_blocks())
        leftover = len(words) - same
        if same >= 4 and same * 10 >= len(words) * 7 and leftover <= 1:
            return ""
    if not best:
        # Paraphrased / mangled echo of the TTS line (e.g. "Leave a block check" for "Leave a comment").
        if len(words) >= 3:
            tail = spoken[-len(words) :] if len(spoken) >= len(words) else spoken
            if SequenceMatcher(None, words, tail).ratio() >= 0.7:
                return ""
            if SequenceMatcher(None, words, spoken).ratio() >= 0.75:
                return ""
        # Short courtesy echoes: "thank you" after VOID said welcome / thank / pleasure.
        if (
            len(words) <= 3
            and words[0] in {"thank", "thanks"}
            and any(s in {"thank", "thanks", "welcome", "pleasure", "service", "sir"} for s in spoken)
        ):
            return ""
        # One or few mangled content words from the reply ("Microcomputing" from "computers" / "computing").
        if _content_echo(words, spoken):
            return ""
        return text
    return text[pieces[best - 1][1] :].lstrip(" .,;:!?-\u2026") if best < len(words) else ""


def _content_echo(words: list[str], spoken: list[str]) -> bool:
    """True when a short transcript is just mangled pieces of what VOID just said."""
    if not words or len(words) > 4:
        return False
    content = [s for s in spoken if len(s) >= 5]
    if not content:
        return False
    long_words = [w for w in words if len(w) >= 4]
    if not long_words:
        return False
    # Exact single-word reuse ("continue" after "Shall I continue?") is the owner answering.
    if len(long_words) == 1 and long_words[0] in content:
        return False
    hits = 0
    for w in long_words:
        if any(
            _matches(w, s) or (len(w) >= 6 and len(s) >= 5 and (w[:5] in s or s[:5] in w or w in s or s in w))
            for s in content
        ):
            hits += 1
    return hits >= len(long_words)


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
    # An order is a short cut-in. A long sentence that merely contains "enough" or "stop" is V.O.I.D.'s own
    # echo misheard, or the owner talking — not a command. (Measured: "I think it's enough to show up…".)
    short = len(words) <= 4
    for a, b in _COMMAND_PHRASES:
        for i in range(len(plains) - 1):
            if short and plains[i] == a and plains[i + 1] == b and not _sounds_said(a + b, spoken):
                return new[i][1], True
    # An order only counts when V.O.I.D. was not itself saying something that sounds like it ("stock", "top").
    order = next((start for word, start in new if word in _COMMANDS and not _sounds_said(word, spoken)), None)
    if order is not None and short:
        return order, True
    # Any clear non-echo speech is a barge-in — including short talk-overs while VOID is speaking.
    if len(new) >= 2 and len(new) * 2 >= len(words):
        return new[0][1], False
    if len(new) == 1 and len(words) == 1 and len(new[0][0]) >= 3:
        return new[0][1], False
    return None
