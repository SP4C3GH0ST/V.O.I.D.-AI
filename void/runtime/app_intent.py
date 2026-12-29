"""Detect when the owner asked to open an installed app, and force that tool if the model stalls."""

from __future__ import annotations

import re

_OPEN_VERB = re.compile(
    r"\b(?:open|launch|start|run|bring\s+up|pull\s+up)\s+(?:the\s+|my\s+|an?\s+)?"
    r"(?P<name>[A-Za-z][\w.+\-]{0,40}?(?:\s+[A-Za-z][\w.+\-]{0,40}){0,3}?)"
    r"(?=\s*[.!,?]|\s+(?:and|i|please|on|in|with|for|to|from)\b|$)",
    re.IGNORECASE,
)
# "search/play … on Spotify" — drive the installed app, not open.spotify.com in Chrome.
_APP_MEDIA = re.compile(
    r"\b(?:(?:search|look\s*up|find|look\s+for|play|put\s+on|stream).{0,80}?\bon\s+(?:the\s+)?"
    r"(?P<on>spotify|chat\s*gpt|youtube\s*music|yt\s*music)"
    r"|(?P<named>spotify|chat\s*gpt|youtube\s*music|yt\s*music).{0,40}?\b(?:search|look\s*up|find|play|put\s+on))\b",
    re.IGNORECASE,
)
_APP_MEDIA_NAMES = {
    "spotify": "Spotify",
    "chatgpt": "ChatGPT",
    "chat gpt": "ChatGPT",
    "youtube music": "YouTube Music",
    "youtubemusic": "YouTube Music",
    "yt music": "YouTube Music",
}
# These must use open_website, not open_app. YouTube Music is an installed app when present.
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
        "github",
        "jio hotstar",
        "hotstar",
        "netflix",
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
        "windows",
        "file",
        "folder",
        "video",
        "a video",
        "any video",
        "pc",
        "computer",
        "machine",
        "assessment",
        "full assessment",
        "pc assessment",
        "full pc assessment",
        "system",
        "settings",
        "notification",
        "notifications",
        "net",
        "internet",
        "web",
        "source",
        "open source",
        "it here",
        "it right here",
        "this here",
        "that here",
        "right here",
        "here in chat",
        "in chat",
        "the artifact",
        "artifact",
    }
)
_ASSESSMENT = re.compile(
    r"\b(assessment|inventory|specs?|hardware|peripherals?|pc\s+spec|what('?s| is)\s+open)\b",
    re.IGNORECASE,
)


def _wants_web_not_app(owner_text: str) -> bool:
    """True when Spotify/ChatGPT should stay in the browser, not the installed app."""
    return bool(
        re.search(r"\b(spotify|chat\s*gpt)\b", owner_text, re.IGNORECASE)
        and re.search(
            r"chatgpt\.com|open\.spotify\.com|\bspotify\.com\b|\b(website|browser|chrome|site)\b",
            owner_text,
            re.IGNORECASE,
        )
    )


def requested_app_name(owner_text: str) -> str | None:
    """Installed-app name the owner asked to open, or None for browser/site / non-open asks."""
    from void.runtime.file_intent import wants_page

    # "Run it right here" on a webpage/artifact ask is not an installed app.
    if wants_page(owner_text):
        return None
    # "list/open windows" and PC assessments must never force open_app("windows").
    if _ASSESSMENT.search(owner_text) and not re.search(
        r"\b(open|launch|start)\s+(?:the\s+|my\s+)?(?!windows\b)[A-Za-z]",
        owner_text,
        re.IGNORECASE,
    ):
        return None
    web_app = _wants_web_not_app(owner_text)
    for match in _OPEN_VERB.finditer(owner_text):
        name = " ".join(match.group("name").split()).strip(" .")
        name = re.sub(r"\s+for\s+me$", "", name, flags=re.IGNORECASE).strip()
        low = name.casefold()
        if not name or low in _SKIP_NAMES or low in _WEBSITE_NAMES or "tile" in low:
            continue
        if low.startswith("it ") or low.endswith(" here") or "right here" in low:
            continue
        if "assessment" in low or low.startswith("full ") or "windows" == low:
            continue
        if web_app and low in {"spotify", "chatgpt", "chat gpt"}:
            continue
        return name[:60]
    if not web_app:
        media = _APP_MEDIA.search(owner_text)
        if media:
            key = re.sub(r"\s+", " ", (media.group("on") or media.group("named") or "").casefold()).strip()
            if known := _APP_MEDIA_NAMES.get(key) or _APP_MEDIA_NAMES.get(key.replace(" ", "")):
                return known
    return None
