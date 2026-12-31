"""Detect "search / play X on <site>" so the turn drives the real browser until it is done."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from void.control.browser import site_for
from void.personal.profile import names_own_app

_SEARCH = re.compile(r"\b(search|look\s*up|find|look\s+for|write|type)\b", re.IGNORECASE)
_PLAY = re.compile(
    r"\b(play|watch|stream|start\s+(the\s+)?(show|series|movie|episode|video)|put\s+on)\b", re.IGNORECASE
)
# Complaints about a missed play are not a new play request.
_NEGATED_PLAY = re.compile(
    r"\b((did\s+not|didn't|didnt|never|not)\s+play|instead\s+search|failed\s+to\s+play|"
    r"did\s+not\s+start|wasn't\s+playing|was\s+not\s+playing)\b",
    re.IGNORECASE,
)
_DUMP = re.compile(
    r"\b(artifact|webpage|website|create an|designer|formula\s*1|worker log|index \(\d+\)\.html|"
    r"instead searched|did not play|can you create)\b",
    re.IGNORECASE,
)
_BROWSER_ACT = re.compile(
    r"\b(click|press|tap|select|choose|type|scroll|pause|resume|next\s+episode|go\s+back|the\s+first\s+(one|result)|"
    r"open\s+(the\s+)?(first|second|top)\b)",
    re.IGNORECASE,
)
_PRONOUN = re.compile(r"^(it|that|this|them|the\s+(show|series|movie|film|video|song|one))$", re.IGNORECASE)
_QUERY_PATTERNS = (
    re.compile(
        r"\b(?:search|look\s*up|find|look\s+for)\s+(?:for\s+)?(?P<q>.+?)\s+(?:on|in|at)\s+(?:the\s+)?"
        r"(?P<site>[a-z][\w .-]{1,30}?)(?=[.!?,]|\s+and\b|\s+then\b|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:play|watch|stream|put\s+on)\s+(?P<q>.+?)\s+(?:on|in|at)\s+(?:the\s+)?"
        r"(?P<site>[a-z][\w .-]{1,30}?)(?=[.!?,]|\s+and\b|\s+then\b|\s+right\b|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:search|look\s*up|find|look\s+for)\s+(?:for\s+)?(?P<q>.+?)(?=[.!?,]|\s+and\b|\s+then\b|"
        r"\s+right\s+now\b|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:play|watch|stream|put\s+on)\s+(?P<q>.+?)(?=[.!?,]|\s+and\b|\s+then\b|\s+right\s+now\b|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:write|type)\s+(?P<q>.+?)(?=[.!?]|\s+just\b|\s+on\b|\s+in\b|$)",
        re.IGNORECASE,
    ),
)
_LOCAL = re.compile(
    r"\b(tile|microsoft\s+store|"
    r"lighting|dynamic(\s+\w+){0,2}\s+themes?|music\s+sync|warm\s+light|cool\s+light|"
    r"(summer|winter|autumn|spring)\s+theme)\b",
    re.IGNORECASE,
)
# Desktop apps VOID should drive on this PC — not Chrome — unless the owner names the website/browser.
_LOCAL_APPS = re.compile(r"\b(chat\s*gpt|spotify)\b", re.IGNORECASE)
_WEB_OVERRIDE = re.compile(
    r"chatgpt\.com|open\.spotify\.com|spotify\.com|\b(website|browser|chrome|site)\b",
    re.IGNORECASE,
)
_FILLER = re.compile(
    r"\b(please|for me|right now|now|the new|new|basically|again|properly|on it|in it|the platform|"
    r"on the search bar|in the search bar|search bar|the site|the website|google chrome|chrome|"
    r"on it|youtube\s*music|yt\s*music)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SiteAction:
    site: str
    query: str | None
    """None when the owner said "it" and the model must resolve it from the conversation."""
    play: bool


_NEW_TAB = re.compile(r"\b(?:new|another|separate|fresh)\s+(?:tab|window)\b", re.IGNORECASE)
_SAME_TAB = re.compile(
    r"\b(?:same|that|this|open|current|existing)\s+(?:tab|window|one)\b|\balready\s+open\b", re.IGNORECASE
)


def wants_new_tab(text: str) -> bool:
    return bool(_NEW_TAB.search(text))


def tab_question(text: str) -> SiteAction | None:
    """A plain search on a named site that leaves open which tab to use. Playing has its own route and just plays."""
    if len(text) > 300 or _NEW_TAB.search(text) or _SAME_TAB.search(text) or site_for(text) is None:
        return None
    action = requested_site_action(text)
    if action is None or action.play or not action.query or action.site == "music.youtube.com":
        return None
    return action


def _owner_lines(history: list[Any] | None) -> list[str]:
    lines: list[str] = []
    for message in history or []:
        if isinstance(message, dict) and message.get("role") == "user":
            lines.append(str(message.get("content") or ""))
    return lines


def _clean(query: str, site_words: str) -> str:
    q = re.sub(rf"\b{re.escape(site_words)}\b", " ", query, flags=re.IGNORECASE) if site_words else query
    q = _FILLER.sub(" ", q)
    q = re.sub(r"^(the|a|an)\s+", "", " ".join(q.split()), flags=re.IGNORECASE)
    return q.strip(" .,!?")


def looks_like_title(query: str | None) -> bool:
    """A song or show title, not leftover chat pasted into the search box."""
    if not query:
        return False
    words = query.split()
    if len(query) > 80 or len(words) > 12 or len(words) < 1:
        return False
    if _DUMP.search(query):
        return False
    if query.count(".") + query.count("?") + query.count("!") > 1:
        return False
    return True


def _query(text: str) -> str | None:
    written = re.search(r"\b(?:write|type)\s+(.+?)(?=[.!?]|\s+just\b|$)", text, re.IGNORECASE)
    if written:
        q = _clean(written.group(1), "")
        if q and not _PRONOUN.match(q):
            return q[:120]
    for pattern in _QUERY_PATTERNS:
        for m in pattern.finditer(text):
            q = m.group("q")
            site_words = ""
            if "site" in m.groupdict() and m.group("site"):
                if site_for(m.group("site")) is None:
                    continue
                site_words = m.group("site")
            q = _clean(q, site_words)
            # "search for it on hotstar" / "open jio hotstar and search" — nothing concrete yet.
            if not q or _PRONOUN.match(q) or q.lower().startswith(("it ", "that ", "this ")):
                continue
            if site_for(q) and len(q.split()) <= 3:
                continue
            if not looks_like_title(q):
                continue
            return q[:80]
    return None


def _on_this_pc(text: str) -> bool:
    return bool(_LOCAL.search(text)) or names_own_app(text, "lighting", "tile_app")


def _local_app_task(text: str) -> bool:
    """True when the words mean an installed app, not a website in Chrome."""
    return bool(_LOCAL_APPS.search(text)) and not bool(_WEB_OVERRIDE.search(text))


def requested_site_action(owner_text: str, history: list[Any] | None = None) -> SiteAction | None:
    """The site to drive and what to search/play there, or None when this is not a site task."""
    # Lighting or tile work alone is on-PC. Combined with YouTube Music, still drive Music.
    music = bool(re.search(r"\byoutube\s*music\b|\byt\s*music\b", owner_text, re.I))
    if _on_this_pc(owner_text) and not music:
        return None
    # ChatGPT / Spotify mean the installed apps unless the owner names the site or a browser.
    if _local_app_task(owner_text):
        return None
    searching = bool(_SEARCH.search(owner_text))
    playing = bool(_PLAY.search(owner_text)) and not bool(_NEGATED_PLAY.search(owner_text))
    acting = bool(_BROWSER_ACT.search(owner_text))
    # "Did not play music instead searched THIS [pasted chat]" is a complaint, not a new search.
    if _NEGATED_PLAY.search(owner_text) and not playing:
        recovered = None
        for line in reversed(_owner_lines(history)[-6:]):
            recovered = _query(line)
            if recovered:
                break
        site = site_for(owner_text)
        if site is None:
            for line in reversed(_owner_lines(history)[-4:]):
                if site := site_for(line):
                    break
        if site and recovered:
            if site == "music.youtube.com":
                from void.control.browser import normalize_music_query

                recovered = normalize_music_query(recovered)
            return SiteAction(site=site, query=recovered, play=True)
        if not searching:
            return None
    if not (searching or playing or acting):
        return None
    site = site_for(owner_text)
    if site is None:
        # "search for it" / "play it" continues the site from the last few owner turns.
        for line in reversed(_owner_lines(history)[-4:]):
            if (
                _on_this_pc(line) and not re.search(r"\byoutube\s*music\b|\byt\s*music\b", line, re.I)
            ) or _local_app_task(line):
                continue
            if site := site_for(line):
                break
    if site is None:
        return None
    # Never force Chrome for a desktop app site key when the ask itself was local-app wording.
    if site in {"chatgpt.com", "open.spotify.com", "spotify.com"} and not _WEB_OVERRIDE.search(owner_text):
        return None
    query = _query(owner_text) if (searching or playing) else None
    if query is None and playing:
        # "play it" — the title may be in an earlier turn; the model resolves it.
        query = None
    if query and not looks_like_title(query):
        query = None
    if query and site == "music.youtube.com":
        from void.control.browser import normalize_music_query

        query = normalize_music_query(query)
        if not looks_like_title(query):
            query = None
    return SiteAction(site=site, query=query, play=playing)
