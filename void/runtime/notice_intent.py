"""Detect when the owner wants notification *text* — including short follow-ups like 'yeah, tell me'."""

from __future__ import annotations

import re
from typing import Any

_ABOUT = re.compile(
    r"\b(notifications?|messages?|whats\s?app|telegram|discord|alerts?|toasts?|pinged)\b",
    re.IGNORECASE,
)
_WANT_TEXT = re.compile(
    r"\b(read|who|whom|whose|sender|from|says?|said|contents?|details?|wrote|aloud|out\s+loud)\b",
    re.IGNORECASE,
)
# Follow-ups after VOID already listed notification counts.
_FOLLOWUP = re.compile(
    r"\b("
    r"(yeah|yes|yep|sure|ok|okay|alright|please)[,.]?\s*"
    r"(tell\s+me|read(\s+it|\s+them|\s+that)?|go\s+on|go\s+ahead|do\s+it|what\s+(is|are)\s+they)?|"
    r"tell\s+me(\s+(what|more|them|it|everything|the\s+rest))?|"
    r"read\s+(it|them|that|those)(\s+out)?|"
    r"read\s+(it|them)\s+out|"
    r"read\s+them\s+aloud|"
    r"what\s+(does|do)\s+(it|they)\s+say|"
    r"who\s+(is|was)\s+it\s+from|"
    r"give\s+me\s+the\s+(text|details|contents|messages?)|"
    r"read\s+the\s+(notifications?|messages?|alerts?|texts?)|"
    r"what\s+do\s+they\s+say"
    r")\b",
    re.IGNORECASE,
)
_PRIOR_HINT = re.compile(
    r"\b(notification|notifications|alert|alerts|whatsapp|telegram|cursor|onedrive|phone\s+link)\b",
    re.IGNORECASE,
)


def _history_blob(history: list[Any]) -> str:
    parts: list[str] = []
    for msg in history[-10:]:
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
    return "\n".join(parts)


def wants_notice_text(owner_text: str, history: list[Any] | None = None) -> bool:
    """True when this turn must read notification bodies (not just counts)."""
    text = owner_text or ""
    if _ABOUT.search(text) and _WANT_TEXT.search(text):
        return True
    if not _FOLLOWUP.search(text):
        return False
    prior = _history_blob(history or [])
    return bool(_PRIOR_HINT.search(prior) or _ABOUT.search(prior))


def wants_notifications(owner_text: str, history: list[Any] | None = None) -> bool:
    """True when check_notifications should be offered / forced."""
    text = owner_text or ""
    if _ABOUT.search(text):
        return True
    return wants_notice_text(text, history)
