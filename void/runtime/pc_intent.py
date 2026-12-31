"""Detect PC assessment asks, and clear close/search requests VOID can carry out itself."""

from __future__ import annotations

import re

_ASSESS = re.compile(
    r"\b(pc\s+spec|system\s+spec|hardware|peripherals?|inventory|full\s+assessment|"
    r"detailed\s+assessment|every\s+pc\s+spec|what('?s| is)\s+on\s+this\s+(pc|computer|machine)|"
    r"specs?\b|cpu\b|gpu\b|ram\b|motherboard|monitors?|usb\s+devices?|"
    # V.O.I.D. has a memory too: "remember this in your memory" is not about the hardware.
    r"(?:how\s+much|total|free|installed|available|pc|computer|system|gigabytes?\s+of|gb\s+of)\s+memory|"
    r"memory\s+(?:sticks?|modules?|usage|speed|size)|"
    r"attached\s+to\s+(it|this)|everything\s+attached)\b",
    re.IGNORECASE,
)
_FULL = re.compile(
    r"\b(full\s+assessment|detailed\s+assessment|every\s+pc\s+spec|everything\s+attached|"
    r"complete\s+assessment|whole\s+(pc|system))\b",
    re.IGNORECASE,
)
_WINDOWS = re.compile(
    r"\b(open\s+windows?|list\s+windows?|what('?s| is)\s+open|visible\s+windows?|running\s+windows?)\b",
    re.IGNORECASE,
)
_NOTICES = re.compile(r"\b(notifications?|alerts?|toasts?)\b", re.IGNORECASE)
_RUNNING = re.compile(r"\b(running\s+apps?|what('?s| is)\s+running|processes?)\b", re.IGNORECASE)

_CLOSE = re.compile(
    r"\b(?:close|quit)\s+(?:the\s+)?(?P<name>[A-Za-z][\w .+-]{1,40}?)"
    r"(?:\s+app|\s+window)?(?:\s+that\s+is\s+open)?\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_EDGE = re.compile(r"\b(?:microsoft\s+)?edge\b", re.IGNORECASE)
_EDGE_QUERY = re.compile(
    r"\bsearch\s+(?:for\s+)?(?P<q>.+?)\s*$",
    re.IGNORECASE,
)


def is_pc_assessment(text: str) -> bool:
    return bool(_ASSESS.search(text))


_BRIGHT = re.compile(r"\b(brightness|brighter|dimmer|brighten|dim)\b", re.I)
_BRIGHT_CHANGE = re.compile(
    r"\b(increase|raise|lower|decrease|reduce|set|brighter|dimmer|brighten|dim|up|down|percent|%)\b",
    re.I,
)
_MIC = re.compile(r"\b(microphone|mic)\b", re.I)
_REVERT = re.compile(r"\b(revert|undo|put (it|that|them) back)\b", re.I)
_PERIPH_READ = re.compile(
    r"\b(peripherals?|what('?s| is) the (brightness|volume)|brightness of|how bright)\b",
    re.I,
)


def is_peripheral_ask(text: str) -> bool:
    """Brightness, speakers, microphone, or undo of those changes."""
    return bool(
        _BRIGHT.search(text)
        or _MIC.search(text)
        or (
            _REVERT.search(text)
            and re.search(r"\b(brightness|volume|sound|speaker|microphone|mic|peripheral)\b", text, re.I)
        )
        or _PERIPH_READ.search(text)
        or re.search(r"\b(volume|louder|quieter|mute|unmute)\b", text, re.I)
    )


def requested_pc_tools(owner_text: str) -> list[str]:
    """PC tools this turn must call before answering (order preserved)."""
    from void.runtime.intent import wants_memory_write

    out: list[str] = []
    # "Remember that you should use open windows" is something to keep, not something to look up.
    keep = wants_memory_write(owner_text) and not _FULL.search(owner_text)
    if _REVERT.search(owner_text) and (
        _BRIGHT.search(owner_text)
        or _MIC.search(owner_text)
        or re.search(r"\b(volume|sound|speaker|brightness|peripheral)\b", owner_text, re.I)
    ):
        out.append("revert_peripheral")
    elif _BRIGHT.search(owner_text) and _BRIGHT_CHANGE.search(owner_text):
        out.append("set_brightness")
    elif _BRIGHT.search(owner_text) or _PERIPH_READ.search(owner_text):
        out.append("read_peripherals")
    if _MIC.search(owner_text) and re.search(
        r"\b(mute|unmute|set|raise|lower|increase|decrease|volume|percent|%)\b", owner_text, re.I
    ):
        out.append("set_microphone")
    elif _MIC.search(owner_text):
        out.append("read_peripherals")
    assess = is_pc_assessment(owner_text) and not keep
    full = bool(_FULL.search(owner_text))
    if full or (_WINDOWS.search(owner_text) and not keep):
        out.append("list_windows")
    if full or _NOTICES.search(owner_text):
        out.append("check_notifications")
    if full or (_RUNNING.search(owner_text) and not keep):
        out.append("running_apps")
    if assess:
        out.append("pc_inventory")
    seen: set[str] = set()
    ordered: list[str] = []
    for tool in out:
        if tool not in seen:
            seen.add(tool)
            ordered.append(tool)
    return ordered


def requested_close(text: str) -> str | None:
    """The app or window to close, or None."""
    match = _CLOSE.search(text.strip())
    if not match:
        return None
    name = " ".join(match.group("name").split())
    name = re.sub(r"^(the|my)\s+", "", name, flags=re.IGNORECASE).strip()
    if not name or name.casefold() in {"it", "that", "this", "app", "window"}:
        return None
    return name


def requested_edge_search(text: str) -> str | None:
    """The words to search in Microsoft Edge, or None."""
    if not _EDGE.search(text):
        return None
    match = _EDGE_QUERY.search(text.strip())
    if not match:
        return None
    query = " ".join(match.group("q").split()).strip(" .?!")
    query = re.sub(r"\b(on it|in it|please|for me)\b", " ", query, flags=re.IGNORECASE)
    query = " ".join(query.split())
    return query or None
