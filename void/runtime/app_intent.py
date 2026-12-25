"""Detect when the owner asked to open an installed app, and force that tool if the model stalls."""

from __future__ import annotations

import re

_OPEN_VERB = re.compile(
    r"\b(?:open|launch|start|run|bring\s+up|pull\s+up)\s+(?:the\s+|my\s+|an?\s+)?"
    r"(?P<name>[A-Za-z][\w.+\-]{0,40}?(?:\s+[A-Za-z][\w.+\-]{0,40}){0,3}?)"
    r"(?=\s*[.!,?]|\s+(?:and|i|please|on|in|with|for|to|from)\b|$)",
    re.IGNORECASE,
)
# These must use open_website, not open_app.
_WEBSITE_NAMES = frozenset(
    {
        "youtube",
        "chrome",
        "google chrome",
        "browser",
        "website",
        "web page",
        "webpage",
        "page",
        "link",
        "site",
        "google",
        "youtube music",
    }
)
_SKIP_NAMES = frozenset(
    {
        "it",
        "that",
        "this",
        "them",
        "please",
        "me",
        "up",
        "here",
        "now",
        "something",
        "anything",
        "everything",
        "a",
        "an",
        "the",
        "app",
        "application",
        "program",
        "window",
        "file",
        "folder",
        "video",
        "a video",
        "any video",
    }
)


def requested_app_name(owner_text: str) -> str | None:
    """Installed-app name the owner asked to open, or None for browser/site / non-open asks."""
    for match in _OPEN_VERB.finditer(owner_text):
        name = " ".join(match.group("name").split()).strip(" .")
        name = re.sub(r"\s+for\s+me$", "", name, flags=re.IGNORECASE).strip()
        low = name.casefold()
        if not name or low in _SKIP_NAMES or low in _WEBSITE_NAMES:
            continue
        return name[:60]
    return None
