"""Detect "search <something> in <an app on this PC>", and which window of that app the owner means."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

HERE = "here"
NEW = "new"
MAX_QUERY = 120
_EDGES = " \t\"'\u201c\u201d\u2018\u2019.,;:!?"

_FIND = r"(?:search|look\s*up|look|find|check|hunt)"
_NAME = r"(?P<app>[A-Za-z][\w.+&'-]*(?:\s+[\w.+&'-]+){0,3}?)"
_LEAD_IN = r"(?:open|launch|start|go\s+to|switch\s+to|use|bring\s+up|pull\s+up|in|on|inside)"
_PATTERNS = (
    # "open the Microsoft Store and search for Adobe"
    re.compile(
        rf"\b{_LEAD_IN}\s+(?:up\s+)?(?:the\s+|my\s+)?{_NAME}(?:\s+app)?\s*(?:,|\band\b|\bthen\b|\bto\b|\s)+\s*"
        rf"(?:(?:just|please|then|also)\s+)*{_FIND}\s+(?:for\s+|up\s+)*(?P<q>.+)$",
        re.IGNORECASE,
    ),
    # "search the Microsoft Store for Adobe"
    re.compile(
        rf"\b(?:search|look|check)\s+(?:in\s+|on\s+|through\s+|inside\s+)?(?:the\s+|my\s+)?{_NAME}(?:\s+app)?\s+for\s+(?P<q>.+)$",
        re.IGNORECASE,
    ),
    # "search Adobe in the Microsoft Store"
    re.compile(
        rf"\b(?:search|look\s+for|look\s*up|find|hunt)\s+(?:for\s+|up\s+)*(?P<q>.+?)\s+(?:in|on|inside|within|from|using|through|at)\s+"
        rf"(?:the\s+|my\s+)?{_NAME}(?:\s+app)?\s*(?=[.!?,;]|\s+(?:and|then|please|for\s+me|now|right\s+now)\b|$)",
        re.IGNORECASE,
    ),
)
_PLACE = (
    (
        HERE,
        re.compile(
            r"[\s,(]*\b(?:(?:in|on|with|using)\s+)?(?:the\s+)?(?:(?:one|window|tab|page|app|session)\s+(?:that(?:'s|\s+is)\s+)?"
            r"(?:already\s+)?open(?:ed)?(?:\s+(?:already|now))?|(?:already\s+)?(?:open(?:ed)?|current|existing|same)\s+"
            r"(?:one|window|tab|page|app|session))\b\)?",
            re.IGNORECASE,
        ),
    ),
    (
        NEW,
        re.compile(
            r"[\s,(]*\b(?:in\s+|with\s+|open\s+)?(?:an?\s+|another\s+)?(?:brand\s+)?(?:new|separate|fresh|another)\s+"
            r"(?:one|window|tab|page|session|instance)\b\)?",
            re.IGNORECASE,
        ),
    ),
)
# Said around the words to search for, never part of them.
_ROUND = re.compile(
    r"^(?:(?:for|up|me|the\s+app(?:\s+called)?|an?\s+app\s+(?:called|named)|something\s+(?:called|like|named))\s+)+|"
    r"(?:[\s,.]+(?:please|thanks|thank\s+you|sir|void|for\s+me|now|right\s+now|there|in\s+it|on\s+it|in\s+there|"
    r"or\s+(?:something|anything|whatever|so)(?:\s+(?:like\s+(?:that|it)|similar|else))?|and\s+(?:so\s+on|stuff)))+\W*$",
    re.IGNORECASE,
)
_THEN = re.compile(
    r"\s*(?:,|\band\b|\bthen\b)+\s*(?:then\s+)?(?:open|show|tell|download|install|get|play|click|press|pick|"
    r"choose|list|let|give|read|see|start|select|say|check)\b.*$",
    re.IGNORECASE,
)
# "Find laptops and put them in Excel" makes a file. "Look up how to cut in Audacity" is a question.
_MAKES = re.compile(
    r"\b(?:excel|word|power\s*point|publisher|access|notepad|paint|calculator|cursor|code|studio|idle|audacity|clock|"
    r"calendar|camera|terminal|powershell|prompt|docker|git|python|claude|copilot)\b",
    re.IGNORECASE,
)
_NOT_WORDS = re.compile(
    r"^(?:out|how|what|why|when|where|who|which|if|whether)\b|"
    r"\b(?:put|write|save|add|insert|paste|make|create|list|type|send|note)\s+(?:it|them|that|those|these|all|down)\b",
    re.IGNORECASE,
)
_PRONOUN = re.compile(r"^(?:it|that|this|them|something|anything|stuff|things?|one)$", re.IGNORECASE)
# These have their own, older routes: the web, a browser, files, V.O.I.D. itself, and apps with a driver.
_ELSEWHERE = re.compile(
    r"\b(?:web|internet|online|google|chrome|edge|firefox|brave|opera|browser|website|site|youtube|netflix|"
    r"hotstar|memory|memories|chat|chats|files?|folders?|documents?|downloads|desktop|pc|computer|disk|drive|"
    r"void|news|steam|chat\s*gpt|notifications?|settings?|tab|tabs|page|window)\b",
    re.IGNORECASE,
)


# Playing something has its own route, which also checks that it plays.
_PLAY = re.compile(r"\b(?:play|watch|stream|listen)\b", re.IGNORECASE)
# "... and open the first one": the results settle it, no model is needed.
_FIRST = re.compile(
    r"^(?:and\s+|then\s+)*(?:open|show|select|choose|pick|click|press)\s+(?:me\s+)?(?:up\s+)?"
    r"(?:it|the\s+(?:first|top|best)(?:\s+(?:one|result|match|app))?|the\s+(?:app|result))\W*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AppSearch:
    app: str
    """The installed app's own name."""
    queries: tuple[str, ...]
    """What to search for. A second entry is the owner's alternative, tried when the first finds nothing."""
    place: str | None = None
    """HERE for the window that is open, NEW for a fresh one, None when the owner did not say."""
    then: str = ""
    """What to do with the results, in the owner's words."""

    @property
    def opens_first(self) -> bool:
        return bool(_FIRST.match(self.then))


def place_of(text: str) -> str | None:
    """Which window an answer means: the open one, or a new one."""
    return next((place for place, pattern in _PLACE if pattern.search(text)), None)


def _clean(raw: str) -> str:
    said = " ".join(raw.split()).strip(_EDGES)
    before = None
    while said != before:
        before = said
        said = _ROUND.sub("", said).strip(_EDGES)
    return said[:MAX_QUERY].strip()


def _queries(raw: str) -> tuple[str, ...]:
    said = _clean(raw)
    if not said or _PRONOUN.match(said):
        return ()
    parts = [_clean(p) for p in re.split(r"\s+or\s+(?:else\s+|maybe\s+)?", said, flags=re.IGNORECASE)]
    kept = [p for p in parts if p and not _PRONOUN.match(p)]
    # "sign in or sign up app" is one phrase; only short clean choices are alternatives.
    if 1 < len(kept) <= 3 and all(len(p.split()) <= 5 for p in kept):
        return tuple(dict.fromkeys(kept))
    return (said,)


def requested_app_search(text: str, resolve: Callable[[str], str | None]) -> AppSearch | None:
    """The app to search in and the words, or None. `resolve` gives an installed app's name or None."""
    said = " ".join(text.split())
    if len(said) > 400:
        return None
    place = place_of(said)
    for _place, pattern in _PLACE:
        said = pattern.sub(" ", said)
    said = " ".join(said.split())
    then = _THEN.search(said)
    for pattern in _PATTERNS:
        match = pattern.search(said)
        if match is None:
            continue
        name = " ".join(match.group("app").split())
        if _ELSEWHERE.search(name) and not re.search(r"\bstore\b", name, re.IGNORECASE):
            continue
        query = match.group("q")
        if _NOT_WORDS.search(query) or (pattern is _PATTERNS[2] and _MAKES.search(name)):
            continue
        after = _THEN.search(query)
        words = _queries(query[: after.start()] if after else query)
        if not words or any(len(w.split()) > 12 for w in words):
            continue
        app = resolve(name)
        if app is None:
            continue
        next_step = after or then
        tail = next_step.group(0).strip(" ,") if next_step else ""
        if _PLAY.search(tail):
            continue
        return AppSearch(app, words, place, tail)
    return None


def on_this_pc(text: str) -> AppSearch | None:
    """`requested_app_search` with the apps installed on this PC. Blocking the first time."""
    if requested_app_search(text, lambda name: name) is None:
        return None
    from void.control import apps

    names = list(apps.known())

    def resolve(name: str) -> str | None:
        try:
            return apps.match(name, names)
        except apps.CannotOpen:
            return None

    return requested_app_search(text, resolve) if names else None


def shorten(name: str) -> str:
    """The title of a result. Apps put price, rating and category into the same line."""
    first = re.split(r"\s*(?:[,\u2022\u00b7|\n]|\s[-\u2013\u2014]\s)\s*", name.strip(), maxsplit=1)[0]
    short = first if len(first) >= 3 else name.strip()
    return short if len(short) <= 60 else short[:59].rstrip() + "\u2026"


def as_request(found: AppSearch, place: str) -> str:
    """The request in full once the owner chose the window. It reads back to the same AppSearch."""
    where = "in the window that is already open" if place == HERE else "in a new window"
    tail = f" {found.then}" if found.then else ""
    return f"Open {found.app} and search for {' or '.join(found.queries)}{tail} {where}"


_OPEN_RESULT = re.compile(r"^Open \u201c(?P<name>.+)\u201d, which (?P<app>.+) shows on screen$")


def open_request(app: str, name: str) -> str:
    """The owner chose one of the results on screen."""
    return f"Open \u201c{name}\u201d, which {app} shows on screen"


def requested_result(text: str) -> tuple[str, str] | None:
    """The app and the result to open, from `open_request`."""
    match = _OPEN_RESULT.match(text.strip())
    return (match.group("app"), match.group("name")) if match else None
