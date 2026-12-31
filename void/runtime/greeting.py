"""The first words when a chat or a voice conversation opens, and the short ones that close it. Pure functions."""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from datetime import datetime

MORNING, AFTERNOON, EVENING, NIGHT = "morning", "afternoon", "evening", "night"

# Nobody is greeted with "good night"; that is how one leaves.
_HELLO = {
    MORNING: "Good morning",
    AFTERNOON: "Good afternoon",
    EVENING: "Good evening",
    NIGHT: "Good evening",
}
_HEADING = {
    MORNING: "What's on your mind this morning?",
    AFTERNOON: "What's on your mind this afternoon?",
    EVENING: "What's on your mind this evening?",
    NIGHT: "What's on your mind tonight?",
}
# Nothing here claims that something happened: only a fact passed in may do that.
_LINES = {
    MORNING: (
        "A clean slate, and for once nobody has written on it.",
        "The coffee is your department. The rest is mine.",
        "Where shall we cause progress first?",
        "The day is young and suspiciously cooperative.",
        "I suggest the difficult thing first, while it still looks easy.",
        "You bring the ideas, I shall bring the objections.",
        "Early enough to be impressive, late enough to be sensible.",
        "Shall we get ahead of the day, or merely keep pace with it?",
    ),
    AFTERNOON: (
        "The better half of the day, if we are quick about it.",
        "Still time to make today look intentional.",
        "Whatever survived the morning, send it my way.",
        "Shall we work, or shall we plan to?",
        "The hour when good ideas compete with good lunches.",
        "I trust the morning was only a rehearsal.",
        "Point me at something worth the electricity.",
        "Plenty of daylight left for a small triumph.",
    ),
    EVENING: (
        "The day is winding down. You, I suspect, are not.",
        "An excellent hour for good ideas and poor bedtimes.",
        "Shall we finish something, or start something we should not?",
        "The sensible people have stopped. I assume we continue.",
        "Quieter now, which suits serious work and mischief alike.",
        "One more good thing before the day closes?",
        "The interruptions have gone home. Your move.",
        "Let us give the day a proper ending.",
    ),
    NIGHT: (
        "It is late, so naturally this must be important.",
        "The world is asleep, which makes it an excellent time to think.",
        "Sleep was an option, I note for the record.",
        "The quiet hours. Nobody left to overrule us.",
        "Later than advisable, exactly as expected.",
        "I keep no hours. You, I am told, should.",
        "Night work, then. I do appreciate the company.",
        "Whatever it is, it could not wait for daylight. Good.",
    ),
}
_FAREWELL = (
    "Very good{sir}.",
    "As you wish{sir}. I am here when you need me.",
    "Understood{sir}. Standing by.",
    "Then I shall leave you to it{sir}.",
    "Consider it settled{sir}.",
)

_SOFT = (
    r"(?:(?:ok|okay|alright|right|great|good|perfect|cool|nice|thanks|thank\s+you|cheers|no|nope|well|fine|yes|"
    r"yeah)[\s,.!]+)*"
)
_NAMED = (
    r"(?:[\s,]+(?:sir|void|v\.?o\.?i\.?d\.?|jarvis|thanks|thank\s+you|for\s+(?:now|today|tonight)|then|now|"
    r"please))*"
)
_CLOSING = re.compile(
    rf"^\W*{_SOFT}(?:that(?:'?s|\s+is|\s+will\s+be|'?ll\s+be|\s+would\s+be)\s+(?:all|it|everything|enough)|"
    r"that(?:'?ll|\s+will)\s+do|"
    r"(?:i(?:'?m|\s+am)|we(?:'?re|\s+are))\s+(?:done|finished|good|all\s+set)(?:\s+here)?|nothing(?:\s+(?:else|more|further))?|"
    r"no[\s,]+(?:thanks|thank\s+you|need)|never\s*mind|"
    r"all\s+done|no\s+more\s+questions|you\s+can\s+(?:stop|rest|go)(?:\s+now)?|stop(?:\s+(?:it|now|talking))?|enough|"
    r"shut\s+up|be\s+quiet|quiet|hush|leave\s+it\s+(?:there|at\s+that)|dismissed|"
    r"(?:end|stop)\s+(?:the\s+|this\s+)?(?:chat|conversation)|good\s*bye|bye(?:\s+bye)?|good\s*night|"
    rf"(?:talk|speak|see)\s+(?:to\s+)?you\s+(?:later|soon|tomorrow)){_NAMED}\W*$",
    re.IGNORECASE,
)


def day_part(now: datetime) -> str:
    if 5 <= now.hour < 12:
        return MORNING
    if 12 <= now.hour < 17:
        return AFTERNOON
    return EVENING if 17 <= now.hour < 21 else NIGHT


def heading(now: datetime) -> str:
    return _HEADING[day_part(now)]


def hello(now: datetime, address: str = "") -> str:
    """ "Good morning, sir." with whatever the owner asked to be called."""
    return f"{_HELLO[day_part(now)]}{f', {address}' if address else ''}."


def line(now: datetime, recent: Sequence[str] = (), rng: random.Random | None = None) -> str:
    """A short remark that was not used lately."""
    choices = _LINES[day_part(now)]
    fresh = [c for c in choices if c not in recent] or list(choices)
    return (rng or random.Random()).choice(fresh)  # noqa: S311


def closing(text: str) -> bool:
    """The owner says the conversation is over: "that will be all", "stop", "we're done, thanks"."""
    return len(text) <= 80 and bool(_CLOSING.match(text))


def farewell(address: str = "", rng: random.Random | None = None) -> str:
    said = (rng or random.Random()).choice(_FAREWELL)  # noqa: S311
    return said.format(sir=f", {address}" if address else "")
