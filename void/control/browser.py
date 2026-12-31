"""Drive the owner's own Chrome through Windows UI Automation: tabs, address bar and the controls on the page.

This is the owner's signed-in browser, not a separate profile: nothing is injected into pages and no debugging
port is opened. Every step is checked by reading the page back. Controls that spend money, delete things or sign
the owner out are never pressed.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, quote_plus, urlsplit

import psutil

_LOCK = threading.RLock()
_DESCENDANTS = 4  # UIA TreeScope_Descendants

# Never pressed, whatever the page or the model says.
_RISKY = re.compile(
    r"\b(pay|payment|buy|purchase|checkout|check\s*out|place\s+order|order\s+now|subscribe|upgrade|renew|"
    r"delete|remove|sign\s*out|log\s*out|logout|unsubscribe|send|transfer|donate|confirm\s+payment|"
    r"add\s+card|password|uninstall|format|reset)\b",
    re.IGNORECASE,
)
_PLAY_NAME = re.compile(
    r"^(play|play\s+now|watch|watch\s+now|watch\s+(the\s+)?(first|latest)\s+episode|watch\s+episode\s*\d*|"
    r"watch\s+(trailer|free|latest)|start\s+watching|resume|continue\s+watching|play\s+episode\s*\d*|"
    r"play\s+all|shuffle|play\s+video|watch\s+s\d+\s*e\d+.*|play\s+\(k\)|play\s+\(space\))\b",
    re.IGNORECASE,
)
_PLAYING = re.compile(r"(audio playing|playing audio|^pause\b|pause \(k\)|pause \(space\))", re.IGNORECASE)
_SEARCH_NAME = re.compile(
    r"search|find|look\s*up|what do you want to watch|movies,\s*shows|chat with|message|ask anything",
    re.IGNORECASE,
)
_STOP_WORDS = {
    "the",
    "a",
    "an",
    "and",
    "of",
    "on",
    "in",
    "for",
    "to",
    "tv",
    "series",
    "show",
    "movie",
    "film",
    "new",
    "season",
    "episode",
    "watch",
    "play",
    "official",
    "full",
}

# The site's own search results page, used only when no search box can be found on the page.
SEARCH_URL = {
    "youtube.com": "https://www.youtube.com/results?search_query={q}",
    "music.youtube.com": "https://music.youtube.com/search?q={q}",
    "hotstar.com": "https://www.hotstar.com/in/explore?search_query={q}",
    "netflix.com": "https://www.netflix.com/search?q={q}",
    "primevideo.com": "https://www.primevideo.com/search/ref=atv_nb_sug?phrase={q}",
    "open.spotify.com": "https://open.spotify.com/search/{p}",
    "google.com": "https://www.google.com/search?q={q}",
    "bing.com": "https://www.bing.com/search?q={q}",
    "duckduckgo.com": "https://duckduckgo.com/?q={q}",
    "wikipedia.org": "https://en.wikipedia.org/w/index.php?search={q}",
    "github.com": "https://github.com/search?q={q}",
    "reddit.com": "https://www.reddit.com/search/?q={q}",
    "twitch.tv": "https://www.twitch.tv/search?term={q}",
    "imdb.com": "https://www.imdb.com/find/?q={q}",
    "amazon.in": "https://www.amazon.in/s?k={q}",
    "amazon.com": "https://www.amazon.com/s?k={q}",
    "flipkart.com": "https://www.flipkart.com/search?q={q}",
    "x.com": "https://x.com/search?q={q}",
    "stackoverflow.com": "https://stackoverflow.com/search?q={q}",
}
HOME_URL = {
    "hotstar.com": "https://www.hotstar.com/in/home",
    "music.youtube.com": "https://music.youtube.com/",
    "open.spotify.com": "https://open.spotify.com/",
    "wikipedia.org": "https://en.wikipedia.org/",
    "chatgpt.com": "https://chatgpt.com/",
}
# Spoken names → the site. Longest first so "youtube music" wins over "youtube".
SITES: list[tuple[str, str]] = sorted(
    [
        ("jio hotstar", "hotstar.com"),
        ("jiohotstar", "hotstar.com"),
        ("jio cinema", "hotstar.com"),
        ("hotstar", "hotstar.com"),
        ("disney plus", "hotstar.com"),
        ("youtube music", "music.youtube.com"),
        ("yt music", "music.youtube.com"),
        ("youtube", "youtube.com"),
        ("netflix", "netflix.com"),
        ("prime video", "primevideo.com"),
        ("amazon prime", "primevideo.com"),
        ("spotify", "open.spotify.com"),
        ("google", "google.com"),
        ("bing", "bing.com"),
        ("duckduckgo", "duckduckgo.com"),
        ("wikipedia", "wikipedia.org"),
        ("github", "github.com"),
        ("reddit", "reddit.com"),
        ("twitch", "twitch.tv"),
        ("imdb", "imdb.com"),
        ("amazon", "amazon.in"),
        ("flipkart", "flipkart.com"),
        ("twitter", "x.com"),
        ("stack overflow", "stackoverflow.com"),
        ("chat gpt", "chatgpt.com"),
        ("chatgpt", "chatgpt.com"),
    ],
    key=lambda pair: -len(pair[0]),
)
# Words that identify a site's tabs by title.
TAB_WORDS = {
    "hotstar.com": ("hotstar", "jiohotstar", "jio hotstar"),
    "music.youtube.com": ("youtube music", "music.youtube"),
    "youtube.com": ("youtube",),
    "open.spotify.com": ("spotify",),
    "primevideo.com": ("prime video",),
    "google.com": ("google search", "- google"),
    "chatgpt.com": ("chatgpt",),
}


class BrowserError(RuntimeError):
    """Safe to show to the owner."""


@dataclass
class Item:
    index: int
    role: str
    name: str
    control: Any = field(repr=False)


@dataclass
class Page:
    title: str
    url: str
    items: list[Item]
    tabs: list[str]


def site_for(text: str) -> str | None:
    """The site the owner named, as a host key of SEARCH_URL, or None."""
    low = " " + re.sub(r"[^a-z0-9.]+", " ", text.lower()) + " "
    for spoken, host in SITES:
        if f" {spoken} " in low:
            return host
    # Subdomains first so open.spotify.com is not truncated to spotify.com.
    if re.search(r"\bopen\.spotify\.com\b", low):
        return "open.spotify.com"
    m = re.search(r"\b([a-z0-9-]+\.(?:com|in|org|net|tv|io|co))\b", low)
    if not m:
        return None
    host = m.group(1).removeprefix("www.")
    if host == "spotify.com":
        return "open.spotify.com"
    return host


def search_url(site: str, query: str) -> str | None:
    template = SEARCH_URL.get(site)
    if template is None:
        return None
    return template.format(q=quote_plus(query.strip()), p=quote(query.strip()))


def home_url(site: str) -> str:
    if site in HOME_URL:
        return HOME_URL[site]
    return f"https://www.{site}/" if site.count(".") == 1 else f"https://{site}/"


def _fold(text: str) -> str:
    """Drop accents so RÜFÜS and Rufus compare as the same word."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _tokens(text: str) -> list[str]:
    folded = _fold(text).lower()
    folded = re.sub(r"innerbloom", "inner bloom", folded)
    return [t for t in re.findall(r"[a-z0-9]+", folded) if len(t) >= 2 and t not in _STOP_WORDS]


_MUSIC_QUERY_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bdussault'?s?\b", re.I), "Du Sol"),
    (re.compile(r"\bdussol\b", re.I), "Du Sol"),
    (re.compile(r"\bdu\s*sol\b", re.I), "Du Sol"),
    (re.compile(r"\binner\s*bloom\b", re.I), "Innerbloom"),
    (re.compile(r"\bkiva\s*nuka'?s?\b", re.I), "Kiwanuka"),
    (re.compile(r"\bkiwanuka'?s\b", re.I), "Kiwanuka"),
)
_ALT_CUT = re.compile(
    r"\b(remix|live|hour|lyrics|cover|karaoke|nightcore|slowed|sped|acoustic|radio edit|8d)\b",
    re.I,
)


def normalize_music_query(query: str) -> str:
    """Repair speech-to-text slips in a YouTube Music title before search/play."""
    fixed = " ".join(query.split())
    for pattern, repl in _MUSIC_QUERY_FIXES:
        fixed = pattern.sub(repl, fixed)
    return " ".join(fixed.split())[:80]


def _covers(query: str, name: str) -> bool:
    want = _tokens(query)
    have = set(_tokens(name))
    return bool(want) and all(word in have for word in want)


def best_music_target(page: Page, query: str) -> Item | None:
    """The song row Play control (or title) that contains every word of the request."""
    hits = [
        item
        for item in page.items
        if item.role in ("button", "link") and _covers(query, item.name) and not _RISKY.search(item.name)
    ]
    if not hits:
        # Speech-to-text can split a name (Kiva Nuka / Kiwanuka); keep the same near-match used for the player bar.
        hits = [
            item
            for item in page.items
            if item.role in ("button", "link")
            and _player_title_ok(query, item.name)
            and not _RISKY.search(item.name)
        ]
    if not hits:
        return None
    asked_alt = bool(_ALT_CUT.search(query))
    songs = [
        item for item in hits if not re.search(r"\b(video|official video|music video)\b", item.name, re.I)
    ]
    if songs:
        hits = songs

    def score(item: Item) -> tuple[int, int]:
        play = 2 if item.role == "button" and item.name.lower().startswith("play ") else 0
        alt = 0 if asked_alt or not _ALT_CUT.search(item.name) else -3
        song = 3 if re.search(r"\bsong\b", item.name, re.I) else 0
        video = -6 if re.search(r"\b(video|official video|music video)\b", item.name, re.I) else 0
        return (play + alt + song + video, -len(item.name))

    hits.sort(key=score, reverse=True)
    return hits[0]


def player_track(page: Page) -> str:
    """Artist + title from the YouTube Music player bar, or empty."""
    names = [(item.role, item.name) for item in page.items]
    for index, (role, name) in enumerate(names):
        if role == "button" and name.lower() == "next":
            links = [label for kind, label in names[index + 1 : index + 6] if kind == "link"]
            if len(links) >= 2:
                return f"{links[0]} {links[1]}"
            if links:
                return links[0]
    return ""


def _paused_row(page: Page, query: str) -> bool:
    """The result row flipped from Play to Pause for this track."""
    return any(
        item.role in ("button", "link")
        and item.name.lower().startswith("pause ")
        and _covers(query, item.name)
        for item in page.items
    )


def _player_title_ok(query: str, track: str) -> bool:
    if _covers(query, track):
        return True
    want = _tokens(query)
    have_list = _tokens(track)
    have = set(have_list)
    if not want or not have:
        return False
    shared = [word for word in want if word in have]
    missing = [word for word in want if word not in have]
    if len(shared) < max(2, len(want) - 2):
        return False
    compact_want = "".join(want)
    joined_missing = "".join(missing)
    # Player bar may show Bloom while the request is Innerbloom.
    return any(
        (joined_missing + token) in compact_want or (token + joined_missing) in compact_want for token in have
    )


def music_playing(page: Page, query: str) -> bool:
    """True only when the player bar is on the requested track and audio is actually running."""
    if _paused_row(page, query):
        return True
    track = player_track(page)
    title_ok = _player_title_ok(query, track) or _covers(query, page.title)
    if not title_ok:
        return False
    pause = any(item.role == "button" and re.search(r"^pause\b", item.name, re.I) for item in page.items)
    audio = any("audio playing" in tab.lower() or "playing audio" in tab.lower() for tab in page.tabs)
    player_play = any(item.role == "button" and item.name.lower() == "play" for item in page.items[-16:])
    if player_play and not pause:
        return False
    return pause or audio


@contextmanager
def _uia() -> Iterator[Any]:
    import uiautomation as auto

    with _LOCK, auto.UIAutomationInitializerInThread():
        auto.SetGlobalSearchTimeout(2.0)
        yield auto


def _chrome_windows(auto: Any) -> list[Any]:
    found = []
    for w in auto.GetRootControl().GetChildren():
        if w.ClassName != "Chrome_WidgetWin_1" or not w.Name:
            continue
        try:
            if psutil.Process(w.ProcessId).name().lower() == "chrome.exe":
                found.append(w)
        except psutil.Error:
            continue
    return found


def _chrome_tabs(auto: Any, window: Any) -> list[Any]:
    """Tab strip items, not tabs drawn inside a page."""
    tabs: list[Any] = []

    def walk(control: Any, depth: int) -> None:
        if depth > 14:
            return
        for child in control.GetChildren():
            kind = child.ControlType
            if kind == auto.ControlType.DocumentControl:
                continue
            if kind == auto.ControlType.TabItemControl:
                tabs.append(child)
            else:
                walk(child, depth + 1)

    walk(window, 0)
    return tabs


def _selected(tab: Any) -> bool:
    try:
        return bool(tab.GetSelectionItemPattern().IsSelected)
    except Exception:
        return False


def _address_bar(auto: Any, window: Any) -> Any | None:
    bar = window.EditControl(searchDepth=14, Name="Address and search bar")
    if bar.Exists(0.3, 0.1):
        return bar
    # Localized Chrome: the first edit in the toolbar (outside any page).
    for control, _depth in auto.WalkControl(window, maxDepth=14):
        if control.ControlType == auto.ControlType.DocumentControl:
            break
        if control.ControlType == auto.ControlType.EditControl:
            return control
    return None


def _url(auto: Any, window: Any) -> str:
    bar = _address_bar(auto, window)
    if bar is None:
        return ""
    try:
        value = str(bar.GetValuePattern().Value or "")
    except Exception:
        return ""
    if value and "://" not in value:
        value = "https://" + value
    return value


def _document(auto: Any, window: Any) -> Any | None:
    best, most = None, -1
    for control, _depth in auto.WalkControl(window, maxDepth=14):
        if control.ControlType != auto.ControlType.DocumentControl or not control.Name:
            continue
        try:
            if control.IsOffscreen:
                continue
        except Exception:  # noqa: S110
            pass
        count = len(control.GetChildren())
        if count > most:
            best, most = control, count
    return best


def _elements(auto: Any, doc: Any, limit: int = 400, *, text: bool = False) -> list[tuple[str, str, Any]]:
    """Visible interactive elements in page order: (role, name, control). One cross-process query.

    With `text`, plain text is listed too.
    """
    kinds = [
        auto.ControlType.EditControl,
        auto.ControlType.ComboBoxControl,
        auto.ControlType.ButtonControl,
        auto.ControlType.HyperlinkControl,
        auto.ControlType.ListItemControl,
        auto.ControlType.MenuItemControl,
        auto.ControlType.TabItemControl,
        auto.ControlType.CheckBoxControl,
        *([auto.ControlType.TextControl] if text else []),
    ]
    from uiautomation import uiautomation as core

    uia = core._AutomationClient.instance().IUIAutomation
    condition = uia.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, kinds[0])
    for kind in kinds[1:]:
        condition = uia.CreateOrCondition(
            condition, uia.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, kind)
        )
    cache = uia.CreateCacheRequest()
    for prop in (
        auto.PropertyId.NameProperty,
        auto.PropertyId.ControlTypeProperty,
        auto.PropertyId.IsOffscreenProperty,
    ):
        cache.AddProperty(prop)
    found = doc.Element.FindAllBuildCache(_DESCENDANTS, condition, cache)
    out: list[tuple[str, str, Any]] = []
    names = {
        auto.ControlType.EditControl: "input",
        auto.ControlType.ComboBoxControl: "input",
        auto.ControlType.ButtonControl: "button",
        auto.ControlType.HyperlinkControl: "link",
        auto.ControlType.ListItemControl: "item",
        auto.ControlType.MenuItemControl: "menu",
        auto.ControlType.TabItemControl: "tab",
        auto.ControlType.CheckBoxControl: "checkbox",
        auto.ControlType.TextControl: "text",
    }
    for i in range(found.Length if found else 0):
        element = found.GetElement(i)
        try:
            if element.CachedIsOffscreen:
                continue
            name = " ".join(str(element.CachedName or "").split())
            role = names.get(int(element.CachedControlType), "other")
        except Exception:  # noqa: S112
            continue
        if not name and role not in ("input",):
            continue
        out.append((role, name[:140], auto.Control.CreateControlFromElement(element)))
        if len(out) >= limit:
            break
    return out


def _pick_window(auto: Any, site: str | None) -> tuple[Any, Any | None]:
    """A Chrome window and, when `site` is given, the tab already showing that site (selected)."""
    windows = _chrome_windows(auto)
    if not windows:
        raise BrowserError("Chrome is not open")
    words = TAB_WORDS.get(site or "", ()) or ((site.split(".")[0],) if site else ())
    host_key = (site or "").lower()
    if words or host_key:
        for window in windows:
            win_title = (getattr(window, "Name", None) or "").lower()
            # YouTube Music PWA window title often includes "YouTube Music".
            if host_key == "music.youtube.com" and "youtube music" in win_title:
                return window, None
            for tab in _chrome_tabs(auto, window):
                title = (tab.Name or "").lower()
                title_hit = bool(words) and any(w in title for w in words)
                # Prefer a Music tab over a plain YouTube tab when driving music.youtube.com.
                if host_key == "music.youtube.com" and "youtube" in title and "music" not in title:
                    title_hit = False
                if title_hit:
                    if not _selected(tab):
                        try:
                            tab.GetSelectionItemPattern().Select()
                        except Exception:
                            tab.Click(simulateMove=False)
                        time.sleep(0.6)
                    return window, tab
            if host_key:
                try:
                    url = (_url(auto, window) or "").lower()
                except Exception:
                    url = ""
                if host_key in url or (host_key == "music.youtube.com" and "music.youtube.com" in url):
                    return window, None
        if host_key == "music.youtube.com":
            raise BrowserError(
                "YouTube Music is not open in Chrome — open the YouTube Music app or music.youtube.com first"
            )
    return windows[0], None


def open_tab_title(site: str) -> str | None:
    """The title of a Chrome tab that shows `site`, or None. Only looks: nothing is selected or focused."""
    words = TAB_WORDS.get(site, ()) or (site.split(".")[0],)
    try:
        with _uia() as auto:
            for window in _chrome_windows(auto):
                for tab in _chrome_tabs(auto, window):
                    title = str(tab.Name or "")
                    low = title.casefold()
                    if site == "youtube.com" and "youtube music" in low:
                        continue
                    if any(word in low for word in words):
                        return title
    except Exception:
        return None
    return None


def _new_tab(auto: Any, site: str, open_url: Any) -> tuple[Any, Any | None]:
    """Open `site` in a tab of its own, and give that tab even when an older one shows the same site."""

    def count() -> int:
        return sum(len(_chrome_tabs(auto, w)) for w in _chrome_windows(auto))

    before = count()
    open_url(home_url(site))
    words = TAB_WORDS.get(site, ()) or (site.split(".")[0],)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        time.sleep(0.8)
        if count() <= before:
            continue
        for window in _chrome_windows(auto):
            for tab in _chrome_tabs(auto, window):
                if _selected(tab) and any(w in str(tab.Name or "").casefold() for w in words):
                    time.sleep(1.2)
                    return window, tab
    raise BrowserError("the new tab did not open")


def _foreground(window: Any) -> None:
    with suppress(Exception):
        window.SetActive()
    with suppress(Exception):
        window.SetFocus()
    time.sleep(0.25)


def _type(auto: Any, text: str) -> None:
    # SendKeys treats {} as key names.
    safe = text.replace("{", "{{}").replace("}", "{}}")
    auto.SendKeys(safe, interval=0.015, waitTime=0.05)


def _navigate_here(auto: Any, window: Any, url: str) -> None:
    bar = _address_bar(auto, window)
    if bar is None:
        raise BrowserError("could not find Chrome's address bar")
    _foreground(window)
    bar.SetFocus()
    try:
        bar.GetValuePattern().SetValue(url)
    except Exception:
        auto.SendKeys("{Ctrl}a", waitTime=0.05)
        _type(auto, url)
    bar.SendKeys("{Enter}", waitTime=0.1)


def _wait_page(auto: Any, window: Any, before_url: str, before_title: str, timeout_s: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        time.sleep(0.4)
        doc = _document(auto, window)
        if doc is None:
            continue
        if _url(auto, window) != before_url or (doc.Name or "") != before_title:
            time.sleep(1.2)  # let the page draw its controls
            return
    return


def _page(auto: Any, window: Any, limit: int = 400) -> Page:
    doc = _document(auto, window)
    items = [] if doc is None else _elements(auto, doc, limit)
    return Page(
        title=(doc.Name if doc is not None else "") or "",
        url=_url(auto, window),
        items=[Item(i + 1, role, name, c) for i, (role, name, c) in enumerate(items)],
        tabs=[t.Name for t in _chrome_tabs(auto, window)],
    )


_last: dict[str, Page] = {}


def describe(page: Page, limit: int = 70) -> str:
    lines = [f"Tab: {page.title}", f"URL: {page.url}", "Tabs: " + " | ".join(page.tabs[:12])]
    lines.append("Controls (use the number with browser_click / browser_type):")
    for item in page.items[:limit]:
        lines.append(f"[{item.index}] {item.role}: {item.name or '(unnamed)'}")
    if len(page.items) > limit:
        lines.append(f"… {len(page.items) - limit} more")
    return "\n".join(lines)


def look(site: str | None = None) -> Page:
    """What the Chrome tab for `site` (or the active tab) shows now."""
    with _uia() as auto:
        window, _tab = _pick_window(auto, site)
        page = _page(auto, window)
        _last["page"] = page
        return page


def _press(item: Item) -> None:
    if _RISKY.search(item.name):
        raise BrowserError(
            f"“{item.name[:60]}” looks like a payment, delete or sign-out control — VOID never presses those"
        )
    control = item.control
    try:
        control.GetInvokePattern().Invoke()
        return
    except Exception:  # noqa: S110
        pass
    try:
        control.GetSelectionItemPattern().Select()
        return
    except Exception:  # noqa: S110
        pass
    control.Click(simulateMove=False, waitTime=0.2)


def click(target: int | str) -> Page:
    """Press a control from the last look, by number or by (part of) its name. Returns the page afterwards."""
    with _uia() as auto:
        page = _last.get("page")
        windows = _chrome_windows(auto)
        if not windows:
            raise BrowserError("Chrome is not open")
        window = windows[0]
        if page is None or isinstance(target, str):
            page = _page(auto, window)
        item = _find(page, target)
        _foreground(window)
        before_url, before_title = page.url, page.title
        _press(item)
        _wait_page(auto, window, before_url, before_title, 6.0)
        after = _page(auto, window)
        _last["page"] = after
        return after


def _find(page: Page, target: int | str) -> Item:
    if isinstance(target, int) or (isinstance(target, str) and target.strip().isdigit()):
        number = int(target)
        for item in page.items:
            if item.index == number:
                return item
        raise BrowserError(f"no control number {number} on the page; look again")
    wanted = str(target).strip().lower()
    exact = [i for i in page.items if i.name.lower() == wanted]
    if exact:
        return exact[0]
    partial = [i for i in page.items if wanted in i.name.lower()]
    if partial:
        return partial[0]
    raise BrowserError(f"no control called “{target}” on the page")


def type_text(target: int | str | None, text: str, submit: bool = True) -> Page:
    """Type into a field (by number/name; None = the page's search box) and optionally press Enter."""
    if len(text) > 500:
        raise BrowserError("text is too long to type")
    with _uia() as auto:
        windows = _chrome_windows(auto)
        if not windows:
            raise BrowserError("Chrome is not open")
        window = windows[0]
        page = _page(auto, window)
        host = (urlsplit(page.url).hostname or "").lower()
        if host.startswith("music.") or "music.youtube.com" in (page.url or "").lower():
            from void.runtime.site_intent import looks_like_title

            if not looks_like_title(text):
                raise BrowserError("YouTube Music search needs the song title only, not leftover chat text")
        item = _search_box(page) if target in (None, "") else _find(page, target)
        if item is None:
            raise BrowserError("no search box is visible on this page")
        _foreground(window)
        before_url, before_title = page.url, page.title
        _fill(auto, item, text, submit)
        if submit:
            _wait_page(auto, window, before_url, before_title, 8.0)
        after = _page(auto, window)
        _last["page"] = after
        return after


def _search_box(page: Page) -> Item | None:
    inputs = [i for i in page.items if i.role == "input"]
    named = [i for i in inputs if _SEARCH_NAME.search(i.name)]
    preferred = [i for i in named if re.search(r"search|songs|artists|albums", i.name, re.I)]
    if preferred:
        return preferred[0]
    if named:
        return named[0]
    return inputs[0] if len(inputs) == 1 else None


def _box_value(item: Item) -> str:
    try:
        return str(item.control.GetValuePattern().Value or "").strip()
    except Exception:
        return ""


def _ensure_search_text(auto: Any, window: Any, query: str) -> None:
    """Keep the site search box showing the real query after a URL fallback or a leftover paste."""
    try:
        page = _page(auto, window)
        box = _search_box(page)
        if box is None:
            return
        current = _box_value(box)
        if current.lower() == query.strip().lower():
            return
        if current and query.strip().lower() in current.lower():
            return
        _fill(auto, box, query, False)
    except Exception:
        return


def _dismiss_chatgpt_promo(page: Page) -> None:
    for item in page.items:
        if item.role == "button" and item.name.lower() in {"maybe later", "close modal"}:
            try:
                _press(item)
                time.sleep(0.6)
            except Exception:  # noqa: S110
                pass
            return


def _page_text(page: Page) -> str:
    bits = [page.title, page.url]
    bits.extend(item.name for item in page.items if item.name)
    return " ".join(bits).lower()


def _search_opener(page: Page) -> Item | None:
    for item in page.items:
        if item.role in ("button", "link", "item", "tab", "menu") and re.search(
            r"^(search|initiate search|open search|search icon|explore)\b|\bsearch\b",
            item.name,
            re.IGNORECASE,
        ):
            return item
    return None


def _fill(auto: Any, item: Item, text: str, submit: bool) -> None:
    control = item.control
    try:
        control.SetFocus()
    except Exception:
        control.Click(simulateMove=False, waitTime=0.1)
    time.sleep(0.15)
    auto.SendKeys("{Ctrl}a", waitTime=0.03)
    auto.SendKeys("{Back}", waitTime=0.03)
    wrote = False
    try:
        control.GetValuePattern().SetValue(text)
        wrote = str(control.GetValuePattern().Value or "").strip().lower() == text.strip().lower()
    except Exception:
        wrote = False
    # ChatGPT's composer drops letters when keys are sent one by one. Paste the whole phrase.
    pasted = False
    previous_clip = ""
    if not wrote:
        try:
            previous_clip = auto.GetClipboardText() or ""
            pasted = bool(auto.SetClipboardText(text))
            time.sleep(0.05)
        except Exception:
            pasted = False
        if pasted:
            auto.SendKeys("{Ctrl}v", waitTime=0.08)
            time.sleep(0.05)
            with suppress(Exception):
                auto.SetClipboardText(previous_clip)
        else:
            _type(auto, text)
    try:
        current = str(control.GetValuePattern().Value or "").strip()
        if current.lower() != text.strip().lower():
            auto.SendKeys("{Ctrl}a", waitTime=0.03)
            auto.SendKeys("{Back}", waitTime=0.03)
            if pasted:
                try:
                    auto.SetClipboardText(text)
                    time.sleep(0.05)
                except Exception:  # noqa: S110
                    pass
                auto.SendKeys("{Ctrl}v", waitTime=0.08)
                with suppress(Exception):
                    auto.SetClipboardText(previous_clip)
            else:
                try:
                    control.GetValuePattern().SetValue(text)
                except Exception:
                    _type(auto, text)
            current = str(control.GetValuePattern().Value or "").strip()
        if current and current.lower() != text.strip().lower():
            raise BrowserError(f"the box contains “{current[:80]}”, not “{text[:80]}”")
    except BrowserError:
        raise
    except Exception:  # noqa: S110
        pass
    if submit:
        time.sleep(0.2)
        auto.SendKeys("{Enter}", waitTime=0.1)


@dataclass
class SearchResult:
    site: str
    query: str
    url: str
    title: str
    how: str
    """'search box' when VOID typed into the site's own search, 'search page' when it used the site's results URL."""
    matches: list[str]
    reused_tab: bool


def _matches(page: Page, query: str) -> list[Item]:
    want = _tokens(query)
    if not want:
        return []
    scored: list[tuple[float, Item]] = []
    for item in page.items:
        if item.role not in ("link", "item", "button") or _RISKY.search(item.name):
            continue
        have = set(_tokens(item.name))
        hits = sum(1 for w in want if w in have)
        if hits and hits * 2 >= len(want):
            scored.append((hits / len(want) - len(have) * 0.005, item))
    scored.sort(key=lambda pair: -pair[0])
    return [item for _score, item in scored]


def _searched(page: Page, query: str) -> bool:
    want = _tokens(query)
    low = page.url.lower()
    in_url = bool(want) and all(w in low for w in want[:3])
    return in_url or bool(_matches(page, query))


def site_search(site: str, query: str, *, open_url: Any = None, new: bool = False) -> SearchResult:
    """Search `site` for `query` in the owner's Chrome, in the site's own search box, reusing its tab unless `new`.

    `open_url` opens a new tab when Chrome has no tab for the site (apps.open_website, already policy-checked).
    """
    query = " ".join(query.split())[:200]
    if site == "music.youtube.com":
        query = normalize_music_query(query)
        from void.runtime.site_intent import looks_like_title

        if not looks_like_title(query):
            raise BrowserError("YouTube Music search needs the song title only, not leftover chat text")
    if not query:
        raise BrowserError("nothing to search for")
    with _uia() as auto:
        reused = True
        if new and open_url is not None:
            window, tab = _new_tab(auto, site, open_url)
            reused = False
        else:
            try:
                window, tab = _pick_window(auto, site)
            except BrowserError:
                window, tab = None, None
        if tab is None and window is not None:
            # PWA / app window already on this host (YouTube Music) — no tab strip; reuse it.
            try:
                on_host = (
                    site.lower() in (_url(auto, window) or "").lower()
                    or site.split(".")[0] in (getattr(window, "Name", None) or "").lower()
                )
            except Exception:
                on_host = "music" in (getattr(window, "Name", None) or "").lower() and site.startswith(
                    "music."
                )
            if on_host:
                reused = True
            else:
                window = None
        if tab is None and window is None:
            reused = False
            if open_url is None:
                raise BrowserError(f"no Chrome tab is showing {site}")
            open_url(home_url(site))
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                time.sleep(0.8)
                try:
                    window, tab = _pick_window(auto, site)
                except BrowserError:
                    continue
                if window is not None:
                    break
            if window is None:
                raise BrowserError("Chrome did not open")
            time.sleep(2.0)
        _foreground(window)
        page = _page(auto, window)
        if site == "chatgpt.com":
            _dismiss_chatgpt_promo(page)
            page = _page(auto, window)
        how = "search box"
        box = _search_box(page)
        if box is None and (opener := _search_opener(page)) is not None:
            _press(opener)
            time.sleep(1.5)
            page = _page(auto, window)
            box = _search_box(page)
        if box is not None:
            before_url, before_title = page.url, page.title
            _fill(auto, box, query, True)
            _wait_page(auto, window, before_url, before_title, 8.0)
            time.sleep(1.0)
            page = _page(auto, window)
        if site == "chatgpt.com":
            time.sleep(1.2)
            page = _page(auto, window)
            _last["page"] = page
            if box is None or not all(word in _page_text(page) for word in _tokens(query)[:3]):
                raise BrowserError(f"typed “{query}” but ChatGPT does not show those words yet")
            return SearchResult(site, query, page.url, page.title, "chat box", [query], reused)
        if box is None or not _searched(page, query):
            # The site's own results page, in the same tab.
            target = search_url(site, query)
            if target is None:
                raise BrowserError(f"could not find a search box on {site}")
            how = "search page" if box is None else "search page (search box did not respond)"
            before_url, before_title = page.url, page.title
            _navigate_here(auto, window, target)
            _wait_page(auto, window, before_url, before_title, 12.0)
            time.sleep(1.5)
            page = _page(auto, window)
        if site == "music.youtube.com":
            _ensure_search_text(auto, window, query)
            page = _page(auto, window)
        _last["page"] = page
        if not _searched(page, query):
            raise BrowserError(
                f"searched {site} for “{query}” but the page shows no matching results (tab: {page.title[:80]})"
            )
        return SearchResult(
            site, query, page.url, page.title, how, [i.name for i in _matches(page, query)[:8]], reused
        )


def _site_key(host: str) -> str:
    host = host.lower().removeprefix("www.")
    if host == "jiohotstar.com":
        return "hotstar.com"
    return host


def reuse_tab(url: str) -> bool:
    """Open `url` in Chrome's existing tab for the same site. False when there is no such tab."""
    host = _site_key(urlsplit(url).hostname or "")
    if not host:
        return False
    try:
        with _uia() as auto:
            if not _chrome_windows(auto):
                return False
            window, tab = _pick_window(auto, host)
            if tab is None:
                return False
            current = _url(auto, window)
            if current.rstrip("/") == url.rstrip("/"):
                _foreground(window)
                return True
            before_title = (_document(auto, window) or tab).Name or ""
            _navigate_here(auto, window, url)
            _wait_page(auto, window, current, before_title, 8.0)
            return True
    except Exception:
        return False


@dataclass
class PlayResult:
    opened: str
    pressed: str
    playing: bool
    title: str
    url: str
    note: str


def _playing(auto: Any, window: Any, page: Page) -> bool:
    if any("audio playing" in t.lower() or "playing audio" in t.lower() for t in page.tabs):
        return True
    if any(i.role == "button" and _PLAYING.search(i.name) for i in page.items):
        return True
    # YouTube Music PWA: pause / now-playing controls often say "Pause" or include the song title.
    return any(
        i.role == "button" and re.search(r"\bpause\b|\bnow playing\b|\bplaying\b", i.name, re.I)
        for i in page.items
    )


def _player_play_button(page: Page) -> Item | None:
    for item in reversed(page.items[-16:]):
        if item.role == "button" and item.name.lower() == "play":
            return item
    return None


def play(query: str, site: str | None = None) -> PlayResult:
    """From a results page: open the best match for `query`, press its Play/Watch control, check it plays."""
    with _uia() as auto:
        window, _tab = _pick_window(auto, site)
        _foreground(window)
        page = _page(auto, window)
        host = (urlsplit(page.url).hostname or "").lower()
        music = site == "music.youtube.com" or host.startswith("music.")
        if music:
            query = normalize_music_query(query)
        if site == "music.youtube.com" and host.endswith("youtube.com") and not host.startswith("music."):
            raise BrowserError(
                f"wrong tab for YouTube Music (on {host}) — open music.youtube.com or the YouTube Music app"
            )
        opened = ""
        if music:
            if music_playing(page, query):
                _last["page"] = page
                track = player_track(page) or query
                return PlayResult("", "", True, page.title, page.url, f"already playing {track}")
            if _covers(query, player_track(page)):
                resume = _player_play_button(page)
                if resume is not None:
                    _press(resume)
                    time.sleep(1.2)
                    page = _page(auto, window)
                    if music_playing(page, query):
                        _last["page"] = page
                        return PlayResult(
                            player_track(page),
                            "Play",
                            True,
                            page.title,
                            page.url,
                            f"playback started on YouTube Music: {player_track(page)}",
                        )
            target = best_music_target(page, query)
            if target is None:
                raise BrowserError(f"no result on this page matches “{query}” (tab: {page.title[:80]})")
            if music_playing(page, query):
                _last["page"] = page
                track = player_track(page) or query
                return PlayResult("", "", True, page.title, page.url, f"already playing {track}")
            opened = target.name
            before_url, before_title = page.url, page.title
            _press(target)
            _wait_page(auto, window, before_url, before_title, 10.0)
            deadline = time.monotonic() + 12
            playing = False
            while time.monotonic() < deadline:
                time.sleep(1.0)
                page = _page(auto, window)
                if music_playing(page, query):
                    playing = True
                    break
            if not playing and target.role == "link":
                row_play = best_music_target(page, query)
                if row_play is not None and row_play.role == "button":
                    _press(row_play)
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline:
                        time.sleep(1.0)
                        page = _page(auto, window)
                        if music_playing(page, query):
                            playing = True
                            break
            _last["page"] = page
            track = player_track(page)
            note = (
                f"playback started on YouTube Music: {track or query}"
                if playing
                else f"opened “{opened[:80]}” but the player is not on that track yet"
                + (f" (now: {track})" if track else "")
            )
            return PlayResult(
                opened, target.name if target.role == "button" else "", playing, page.title, page.url, note
            )
        if not any(i.role == "button" and _PLAY_NAME.search(i.name) for i in page.items) or _matches(
            page, query
        ):
            best = _matches(page, query)
            if not best:
                raise BrowserError(f"no result on this page matches “{query}” (tab: {page.title[:80]})")
            target = best[0]
            opened = target.name
            before_url, before_title = page.url, page.title
            _press(target)
            _wait_page(auto, window, before_url, before_title, 10.0)
            time.sleep(1.5)
            page = _page(auto, window)
        if _playing(auto, window, page):
            _last["page"] = page
            return PlayResult(opened, "", True, page.title, page.url, "playback started on opening")
        buttons = [i for i in page.items if i.role in ("button", "link") and _PLAY_NAME.search(i.name)]
        if not buttons:
            _last["page"] = page
            walls = [
                i.name for i in page.items if re.search(r"\b(log\s*in|sign\s*in|subscribe)\b", i.name, re.I)
            ]
            note = "no Play/Watch button is visible"
            if walls:
                note += f"; the page asks to {walls[0][:40]}"
            return PlayResult(opened, "", False, page.title, page.url, note)
        pressed = buttons[0].name
        before_url, before_title = page.url, page.title
        _press(buttons[0])
        deadline = time.monotonic() + 12
        playing = False
        while time.monotonic() < deadline:
            time.sleep(1.0)
            page = _page(auto, window, 250)
            if _playing(auto, window, page):
                playing = True
                break
        _last["page"] = page
        note = (
            "Chrome reports the tab is playing"
            if playing
            else "pressed Play but Chrome does not report playback yet"
        )
        return PlayResult(opened, pressed, playing, page.title, page.url, note)
