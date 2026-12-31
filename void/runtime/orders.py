"""Orders such as "open Audacity and start recording" or "stop the recording", which need no model.

They must work at once: a recording that only stops after half a minute of thinking has not been stopped. The words
say what to do; which button does it is read from the app's own window (`void.control.transport`).
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass

RECORD, STOP, PAUSE, RESUME, PLAY = "record", "stop", "pause", "resume", "play"
ACTS = (RECORD, STOP, PAUSE, RESUME, PLAY)
_DAY_S = 86_400.0

_LEAD = re.compile(
    r"^(?:\W*(?:ok(?:ay)?|hey|listen|void|sir|please|now|so|and|then|just|well|yes|yeah|yep|no|alright|right|"
    r"can\s+you|could\s+you|would\s+you|will\s+you|you\s+can|i\s+want\s+you\s+to|i\s+need\s+you\s+to|"
    r"i(?:'d|\s+would)\s+like\s+you\s+to|go\s+ahead\s+and|let'?s|quickly|immediately)\b[\s,.!]*)+",
    re.IGNORECASE,
)
_ONE = r"(?:(?:a|an|the|that|this|my|your|our|me|to|on|new|another|some|quick|short|current)\s+)*"
_KIND = r"(?:(?:voice|audio|sound|screen|track|microphone|mic|music)\s+)*"
# Speech recognition drops a letter now and then: "recoding", "recordig".
_REC = r"rec(?:or|ro|o)d\w*"
_THING = r"(?:track|voice|audio|sound|song|note|memo|take|something|myself|me|it|now|here)"
_ACTS = {
    RECORD: rf"(?:(?:start|begin|make|do|take|hit|press|click)\s+{_ONE}{_KIND}{_REC}|record)"
    rf"(?:\s+(?:of\s+)?{_ONE}{_KIND}{_THING}\b)*",
    STOP: rf"(?:stop|end|finish|halt|cut|quit|turn\s+off)\s+{_ONE}{_KIND}(?:{_REC}|playback|timer|stopwatch|track)"
    rf"(?:\s+(?:me|it|now|here)\b)*",
    PAUSE: rf"pause\s+{_ONE}{_KIND}(?:{_REC}|playback|timer|stopwatch|track)",
    RESUME: rf"(?:resume|continue|unpause|carry\s+on(?:\s+with)?|go\s+on(?:\s+with)?)\s+{_ONE}{_KIND}"
    rf"(?:{_REC}|playback|timer|stopwatch|track)",
    PLAY: rf"(?:play\s+(?:back\s+)?{_ONE}{_KIND}{_REC}(?:\s+back)?|play\s+(?:it|that|the\s+track)\s+back)",
}
_NAME = r"[A-Za-z][\w.+&'-]*(?:\s+[\w.+&'-]+){0,3}?"
_WHERE = rf"(?:\s+(?:in|on|with|using|inside|from|through)\s+(?:the\s+|my\s+)?(?P<app>{_NAME})(?:\s+app)?)?"
_TAIL = (
    r"(?:[\s,]+(?:please|now|right\s+now|for\s+me|sir|void|thanks|thank\s+you|again|immediately))*"
    r"(?:\s*[.!?]*\s*$|\s*(?:[.!,;]|\band\b|\bthen\b)+\s*(?:and\s+|then\s+)*(?P<then>\S.*)$)"
)
_OPEN = (
    rf"(?:open|launch|start|run|go\s+to|switch\s+to|use|bring\s+up|pull\s+up)\s+(?:up\s+)?(?:the\s+|my\s+)?"
    rf"(?P<app>{_NAME})(?:\s+app)?\s*(?:[,.]|\band\b|\bthen\b|\bto\b|\s)+\s*"
    r"(?:(?:in|on|with|inside)\s+(?:it|there|that)\b[\s,]*)?(?:(?:then|please|also|just|and)\s+)*"
)
_PRONOUN = re.compile(r"^(?:it|that|this|there|here|the\s+app|my\s+(?:pc|computer))$", re.IGNORECASE)
_DIRECT = {act: re.compile(rf"^{words}{_WHERE}{_TAIL}", re.IGNORECASE) for act, words in _ACTS.items()}
_OPENING = {act: re.compile(rf"^{_OPEN}{words}{_TAIL}", re.IGNORECASE) for act, words in _ACTS.items()}


@dataclass(frozen=True)
class Order:
    act: str
    app: str = ""
    """The installed app's own name. Empty when the owner named none and none is known."""
    opens: bool = False
    then: str = ""
    """What else was asked, in the owner's words."""
    answer: str = ""
    """The owner's answer to a question the app shows first."""


_ANSWERED = re.compile(r"^Press \u201c(?P<answer>.+?)\u201d in (?P<app>.+?), then: (?P<act>\w+)$")


def answered(order_app: str, choice: str, act: str) -> str:
    """The order again, with the owner's answer to the question that was in the way. `on_this_pc` reads it back."""
    return f"Press \u201c{choice}\u201d in {order_app}, then: {act}"


def requested_order(text: str, resolve: Callable[[str], str | None]) -> Order | None:
    """What to press and where, or None. `resolve` gives an installed app's name or None."""
    said = _LEAD.sub("", " ".join(text.split()))
    if not said or len(said) > 300:
        return None
    for act in ACTS:
        for opens, pattern in ((False, _DIRECT[act]), (True, _OPENING[act])):
            match = pattern.match(said)
            if match is None:
                continue
            name = " ".join((match.group("app") or "").split())
            app = "" if not name or _PRONOUN.match(name) else resolve(name)
            if app is None or (opens and not app):
                continue
            return Order(
                act, app, opens or (act == RECORD and bool(app)), (match.group("then") or "").strip(" ,.")
            )
    return None


def _program(use_pid: int, process: str) -> str:
    from void.control import apps, target

    for name in apps.known(_DAY_S):
        if any(w.is_of(use_pid, process) for w in target.windows_of(name)):
            return name
    return ""


def _recorder() -> str:
    """The app that records at this moment, whoever started it. V.O.I.D.'s own listening does not count."""
    from void.control import sound

    for use in sound.recording():
        if use.pid == os.getpid() or use.process.casefold().startswith(("void", "python")):
            continue
        if name := _program(use.pid, use.process):
            return name
    return ""


def on_this_pc(text: str) -> Order | None:
    """`requested_order` with the apps of this PC, and with the app that is meant when none is named. Blocking."""
    if (match := _ANSWERED.match(text.strip())) and match.group("act") in ACTS:
        return Order(match.group("act"), match.group("app"), answer=match.group("answer"))
    if requested_order(text, lambda name: name) is None:
        return None
    from void.control import apps, target

    names = list(apps.known())

    def resolve(name: str) -> str | None:
        try:
            return apps.match(name, names)
        except apps.CannotOpen:
            return None

    order = requested_order(text, resolve)
    if order is None or order.app:
        return order
    recording = re.search(_REC, text, re.IGNORECASE) is not None
    if order.act == RECORD and re.search(r"\bscreen\b", text, re.IGNORECASE):
        return None  # Which program films the screen is for the owner to say.
    meant = (_recorder() if recording and order.act in (STOP, PAUSE) else "") or target.worked_in() or ""
    if not meant and not (recording and order.act == STOP):
        return None
    return Order(order.act, meant, False, order.then)
