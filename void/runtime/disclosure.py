"""Plain-language notes the owner should see in chat before a project runs."""

from __future__ import annotations

import re

CITED_REPORT = (
    "What this project can access: public web pages and news, plus the notes its agents write.\n"
    "What it can change: after you approve in chat, it saves one report in your VOID downloads folder.\n"
    "What it will not touch: your monitors, speakers, other files, apps, or VOID's own database.\n"
    "You can run it, approve it, or deny it from this chat."
)

_PC_CONTROL = re.compile(
    r"\b(brightness|brighter|dimmer|monitor brightness|speaker volume|microphone|"
    r"second monitor|vertical monitor)\b",
    re.I,
)


def is_pc_control_topic(text: str) -> bool:
    """True when the words are about controlling this PC, not researching a report."""
    asked = text or ""
    if _PC_CONTROL.search(asked):
        return True
    from void.personal.profile import personal_words

    names = "|".join(re.escape(word) for word in personal_words()["displays"])
    return bool(names and re.search(rf"\b(?:{names})\s+(?:monitor|screen|display)\b", asked, re.I))


def with_access(message: str) -> str:
    body = (message or "").rstrip()
    if "What this project can access:" in body:
        return body
    return f"{body}\n\n{CITED_REPORT}" if body else CITED_REPORT
