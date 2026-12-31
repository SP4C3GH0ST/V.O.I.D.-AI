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
# What may come before an order: "VOID, stop", "no, wait", "I said stop". After anything else the word is part of a
# sentence, mostly one that was imagined in what is left of an echo: "by the second stop", "I'll stop running".
_BEFORE_ORDER = frozenset(
    "void avoid boyd voice hey hi hello ok okay no nope yes yeah please now just and then so well oh ah uh um right "
    "alright sir listen thanks thank can could would will you i said say want to really".split()
)
_SIMILAR = 0.72
# What the recognizer makes of a little noise, again and again, and then twice the same. Said by someone, it does not
# ask V.O.I.D. to stop either.
_MADE_UP = frozenset(
    {
        "all right", "alright", "bye", "bye bye", "good", "hmm", "im sorry", "lets go", "mm", "oh", "oh yeah", "ok",
        "okay", "right", "see you", "so", "sorry", "thank you", "thank you for watching", "thank you so much",
        "thank you very much", "thanks", "thanks for watching", "uh", "um", "yeah", "you",
    }
)  # fmt: skip
# How certain the recognizer must be of a short remark, and how long someone else must have been noticed. Its own echo
# is read with 0.55 on average at most, a real remark mostly with more than 0.7.
CERTAIN, NOTICED_S = 0.7, 0.16
LIKELY, NOTICED_LONG_S = 0.5, 0.35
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


def answer_to(text: str, said: str) -> str:
    """The owner's answer to a question that named the choices: "offline" to "online, or offline?".

    An answer repeats the question's words, so only the last words of `said`, heard again at the start and in the
    same order, are an echo. The room holds the end of a sentence, never its middle.
    """
    pieces = [(m.group().lower(), m.end()) for m in re.finditer(r"[A-Za-z0-9']+", text)]
    words, spoken = [w for w, _ in pieces], _plain(said)
    for size in range(min(len(words), len(spoken), 14), 0, -1):
        tail = spoken[-size:]
        same = sum(_matches(w, t) for w, t in zip(words, tail, strict=False))
        if same == size or (size >= 4 and same >= size - 1):
            return text[pieces[size - 1][1] :].lstrip(" .,;:!?-\u2026") if size < len(words) else ""
    return text


class TalkingOver:
    """Adds up how much the room sounds like an allowed person while V.O.I.D. speaks.

    One look is never enough, and no single strong look is needed: a voice under a loud reply shows up as several
    middling ones. Measured on 2026-12-30 in 134 simulated rooms (docs/PROGRESS.md, H17).
    """

    # Below this a sound is certainly V.O.I.D. itself, and what was added up starts again.
    NOT_OWNER = -0.12
    NEUTRAL = 0.15
    MOST = 0.25
    ENOUGH = 0.2
    # One look in the measurements. Looks come at uneven moments, so each counts for the time it covers.
    LOOK_S = 0.12

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._sum = 0.0
        self.noticed_s = 0.0
        """How long ago the first of what is added up was noticed."""

    def look(self, margin: float | None, own: bool | None, elapsed: float) -> bool:
        """`margin`: how much more like an allowed person than like V.O.I.D. True once it is enough to stop for."""
        self.noticed_s += elapsed if self._sum else 0.0
        if margin is None:  # too little speech to judge
            return False
        if margin <= self.NOT_OWNER:
            self.reset()
            return False
        gain = -0.05 if own is True else min(margin, self.MOST) - self.NEUTRAL
        self._sum = max(0.0, self._sum + gain * min(1.5, elapsed / self.LOOK_S))
        if not self._sum:
            self.noticed_s = 0.0
        return own is not True and self._sum >= self.ENOUGH


class Doubt:
    """How sure the ear must be that someone talks over the reply before it is held.

    Holding costs a breath, so it happens on little evidence. In a room that keeps fooling it, it takes more.
    """

    # In multiples of the most its own voice causes in this room.
    NOTICE = 1.15
    MOST = 2.0
    STEP = 0.2
    # A click, or an echo that is late for once, is over sooner than any word.
    LASTS_S = 0.14
    PLAIN = 2.5
    PLAIN_LASTS_S = 0.05

    def __init__(self) -> None:
        self.level = self.NOTICE
        self._not_before = 0.0
        self._since: float | None = None

    def someone(self, suspicion: float, now: float) -> bool:
        if suspicion < self.level or now < self._not_before:
            self._since = None
            return False
        self._since = now if self._since is None else self._since
        lasts = self.PLAIN_LASTS_S if suspicion >= self.PLAIN * self.level else self.LASTS_S
        return now - self._since >= lasts

    def nobody(self, now: float) -> None:
        """It was held for nothing."""
        self.level = min(self.MOST, self.level + self.STEP)
        self._not_before, self._since = now + 1.5, None

    def stranger(self, now: float) -> None:
        """Someone was talking, but nobody it listens to: leave them to it for a while."""
        self.level = min(self.MOST, self.level + self.STEP)
        self._not_before, self._since = now + 6.0, None

    def new_reply(self) -> None:
        self.level = max(self.NOTICE, self.level - self.STEP)
        self._not_before, self._since = 0.0, None


class Ordered:
    """Whether an order that was read over V.O.I.D.'s own voice was given.

    The last moments are read about six times a second. "Stop" is found in what is left of an echo now and then, but
    seldom with certainty, and seldom three times running. Measured in 24 minutes of a story with nobody there: 2
    imagined orders instead of 13; of 48 real ones 45 still count, 0.04 s later on average.
    """

    CERTAIN = 0.6
    NOTICED_S = 0.2
    LASTS_S = 0.3

    def __init__(self) -> None:
        self._since: float | None = None

    def look(self, order: bool, certain: float, noticed_s: float, now: float) -> bool:
        if not order:
            self._since = None
            return False
        self._since = now if self._since is None else self._since
        sure = certain >= self.CERTAIN or noticed_s >= self.NOTICED_S
        return sure or now - self._since >= self.LASTS_S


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


# "Turn it on.", "Tell me what these are.", "Do it, please.": with a full stop these are whole sentences.
_WHOLE = re.compile(
    r"\b(is|are|in|on|that|about|with|for|at|by|to|from|so|then|also|please|open|save|find|get|like|can|could|would|"
    r"should|when|write|research)\.$",
    re.IGNORECASE,
)


def unfinished(text: str) -> bool:
    """Whether the owner probably only stopped to think."""
    said = text.rstrip()
    whole = said.endswith(("?", "!")) or _WHOLE.search(said) is not None
    return bool(_OPEN_END.search(text)) and not whole


def pause_needed(text: str, spoken_s: float) -> float:
    """How long to wait after the last word before answering `text`: a question is over sooner than a thought."""
    said = text.rstrip()
    if unfinished(text):
        return 2.4
    # Long dictation has long breaths in it.
    longer = 0.0 if spoken_s < 8 else 0.25 if spoken_s < 20 else 0.6 if spoken_s < 45 else 1.0
    if said.endswith(("?", "!")):
        return 0.75 + longer
    return (0.95 if said.endswith(".") else 1.5) + longer


_ORDER_START = re.compile(
    r"\b(stop|wait|enough|quiet|pause|cancel|halt|silence|hold on|hang on|shut up|cut it|no[,.!]? (?:no|wait|stop))\b",
    re.IGNORECASE,
)


def from_order(text: str) -> str:
    """`text` from the order in it on: what comes before "stop the recording" was V.O.I.D.'s own voice."""
    found = _ORDER_START.search(text)
    return text if found is None else text[found.start() :]


_TO_VOID = re.compile(
    r"^\W*(?:(?:hey|ok|okay|please|now|just|and)\W+)*(?:void|stop|wait|cancel|pause|hold on|hang on|enough|quit|end|"
    r"finish|no\b|don'?t|do not|actually|never ?mind|forget (?:it|that)|instead|i (?:meant|said|want)|continue|"
    r"go (?:on|back)|close|resume|save it|leave it|listen)\b|\bvoid\b",
    re.IGNORECASE,
)


def meant_for_void(text: str, *, known: bool) -> bool:
    """Whether words said while V.O.I.D. is busy, but silent, are for it.

    From a voice it knows, any sentence is. Otherwise it takes an order, a change of mind, or its name: people also
    talk to each other, and that must not throw away the work it is doing.
    """
    words = _plain(text)
    if not words:
        return False
    return _TO_VOID.search(text) is not None or (known and len(words) >= 3)


def mostly_new(heard: list[Word], said: str) -> bool:
    """Whether a few words can have come from someone else. What is left of its own sentence is misheard, but some of
    it is still in it: "Again. You took that." from "he climbed them again to put it out"."""
    spoken = _plain(said)
    telling = [w for text, *_ in heard for w in _plain(text) if len(w) >= 4]
    return not telling or sum(_echo(w, spoken) for w in telling) * 3 < len(telling)


def agree(one: list[Word], other: list[Word]) -> bool:
    """Whether two readings of the same sound found the same words. What is made up from noise differs each time."""
    a, b = (_plain(" ".join(w for w, *_ in words)) for words in (one, other))
    same = sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return same >= min(2, len(a)) and same * 2 >= max(len(a), len(b)) and bool(a)


def made_up(heard: list[Word]) -> bool:
    """Whether there is nothing but what the recognizer finds in noise: "Thank you.", "Bye. Bye."."""
    text = " ".join(w.strip() for w, *_ in heard).lower().replace("-", " ").replace("'", "")
    return all(part in _MADE_UP for p in re.split(r"[.!?,\u2026]+", text) if (part := " ".join(_plain(p))))


def someone_else(one: list[Word], other: list[Word], said: str, *, certain: float, noticed_s: float) -> bool:
    """Whether a remark that was over before V.O.I.D.'s own voice had died away came from someone else.

    `one` and `other` are two readings of it, `certain` how sure the recognizer is of the less certain one, and
    `noticed_s` how long something was heard that V.O.I.D. did not play.
    """
    if made_up(one) or not agree(one, other):
        return False
    if certain >= CERTAIN and noticed_s >= NOTICED_S:
        # Read as clearly as this, an echo would be what was said, word for word.
        words, spoken = _plain(" ".join(w for w, *_ in one)), _plain(said)
        new = [w for w in words if not _same(w, spoken)]
        if any(w in _COMMANDS for w in new):
            return True
        return len(new) * 2 >= len(words) and any(len(w) >= 3 or w == "no" for w in new)
    if certain < LIKELY or noticed_s < NOTICED_LONG_S:
        return False
    return interruption(one, said) is not None and mostly_new(one, said)


def order_given(heard: list[Word], said: str, *, certain: float, noticed_s: float) -> bool:
    """Whether an order is there now that V.O.I.D. is quiet. "Stop it." can be imagined twice, but not certainly."""
    hit = interruption(heard, said)
    return hit is not None and hit[1] and (certain >= CERTAIN or noticed_s >= NOTICED_S)


def _same(word: str, said: list[str]) -> bool:
    return any(
        word == s or (min(len(word), len(s)) >= 4 and SequenceMatcher(None, word, s).ratio() >= 0.8)
        for s in said
    )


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
    # An order only counts when V.O.I.D. was not itself saying something that sounds like it ("stock", "top"). Unless
    # it goes on with words that were not said at all: "stop the recording" is no echo of "steps to light the lamp".
    more = any(len(w) >= 5 and w not in _COMMANDS and not _sounds_said(w, spoken) for w in plains)
    first = next((i for i, w in enumerate(plains) if w not in _BEFORE_ORDER), len(plains))
    order = (
        new[first][1]
        if first < len(plains)
        and plains[first] in _COMMANDS
        and (more or not _sounds_said(plains[first], spoken))
        else None
    )
    if order is not None and short:
        return order, True
    # Any clear non-echo speech is a barge-in — including short talk-overs while VOID is speaking.
    if len(new) >= 2 and len(new) * 2 >= len(words):
        return new[0][1], False
    if len(new) == 1 and len(words) == 1 and len(new[0][0]) >= 3:
        return new[0][1], False
    return None
