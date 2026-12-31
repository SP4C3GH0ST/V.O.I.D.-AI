"""Search inside an app on this PC the way a person does: bring it up, find its search box, type, read the result.

There is no script per app. V.O.I.D. looks for a search field through Windows UI Automation. When an app publishes
its own search link (the Microsoft Store does), that link is used first, because it is what the app itself offers.
Nothing is reported as found unless the window shows it.
"""

from __future__ import annotations

import ctypes
import re
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from void.control import browser
from void.control.desktop import DesktopError

# Search links documented by their makers. They open the app's own results page.
LINKS = {
    "microsoft store": "ms-windows-store://search/?query={q}",
    "spotify": "spotify:search:{q}",
    "file explorer": "search-ms:query={q}",
}
LINK, FIELD, SHORTCUT = "link", "field", "shortcut"
_SEARCH = re.compile(r"\bsearch|\bfind\b|\blook\s*up\b|\bfilter\b", re.IGNORECASE)
_NOT_SEARCH = re.compile(
    r"\baddress\b|\burl\b|find\s+and\s+replace|\breplace\b|\bpass\s*(?:word|code|phrase)", re.IGNORECASE
)
# A field that is alone in its window is taken for the search box, unless it says it is for one of these.
_OTHER_USE = re.compile(
    r"\b(?:message|reply|comment|chat|e-?mail|user\s*name|log\s?in|sign\s?in|phone|pin|code|amount|card)\b",
    re.IGNORECASE,
)
_BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera"}
# Parts of the window frame, never a result.
_FRAME = re.compile(
    r"^(?:minimi[sz]e|maximi[sz]e|restore|close|back|forward|menu|more|home|library|settings|search|clear|submit|"
    r"system|filters?|sort|see all|show all|view all|profile|sign in|navigation|scroll\s.*|page\s+(?:up|down).*|"
    r"vertical.*|horizontal.*)$",
    re.IGNORECASE,
)
_WAIT_S = 9.0
# The taskbar and the desktop belong to explorer.exe, like File Explorer's windows do.
_SHELL = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW"}


@dataclass
class Found:
    app: str
    query: str
    how: str
    title: str
    results: list[str] = field(default_factory=list)
    reused: bool = True
    """False when a new window was started for this search."""


@dataclass
class _Shown:
    """One look at a window: its fields, and what can be read or opened in it."""

    fields: list[browser.Item]
    rows: list[browser.Item]

    @property
    def names(self) -> list[str]:
        return [r.name for r in self.rows]


def open_titles(app: str) -> list[str]:
    """Titles of the windows this app has open now, the most likely one first."""
    with browser._uia() as auto:
        return [str(w.Name) for w in _windows(auto, app)]


def _rank(name: str, title: str, process: str) -> int:
    """How surely a window belongs to the app. 0 when it only mentions it, like a web page or a file about it."""
    hint = re.sub(r"[^a-z0-9]", "", name.casefold())
    shown = re.sub(r"[^a-z0-9]", "", title.casefold())
    proc = re.sub(r"[^a-z0-9]", "", process.casefold().removesuffix(".exe"))
    if proc in _BROWSERS and not any(b in hint or hint in b for b in _BROWSERS):
        return 0
    if shown == hint:
        return 4
    if len(hint) >= 4 and len(proc) >= 4 and (hint in proc or proc in hint):
        return 3
    if process.casefold() in ("applicationframehost.exe", "explorer.exe") and hint in shown:
        return 2
    return 1 if re.search(rf"(?:-|\u2014|\|)\s*{re.escape(name)}\s*$", title, re.IGNORECASE) else 0


def _windows(auto: Any, app: str) -> list[Any]:
    from void.control.windows import _process_image_name

    found = []
    for window in auto.GetRootControl().GetChildren():
        title = window.Name or ""
        if not title or "V.O.I.D" in title or window.ClassName in _SHELL:
            continue
        rank = _rank(app, title, _process_image_name(window.ProcessId))
        if rank:
            found.append((rank, window))
    found.sort(key=lambda pair: -pair[0])
    return [w for _rank_, w in found]


def _look(auto: Any, window: Any) -> _Shown:
    fields: list[browser.Item] = []
    rows: list[browser.Item] = []
    for role, name, control in browser._elements(auto, window, 500, text=True):
        item = browser.Item(len(fields) + len(rows) + 1, role, name, control)
        (fields if role == "input" else rows).append(item)
    return _Shown(fields, rows)


def _hint(item: browser.Item) -> str:
    """Everything the app says about a field. Many search boxes carry it in the id or the help text."""
    bits = [item.name]
    for prop in ("AutomationId", "ClassName", "HelpText"):
        with suppress(Exception):
            bits.append(str(getattr(item.control, prop) or ""))
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", " ".join(bits))


def _field(shown: _Shown) -> browser.Item | None:
    named = [f for f in shown.fields if _SEARCH.search(h := _hint(f)) and not _NOT_SEARCH.search(h)]
    if named:
        return named[0]
    if len(shown.fields) != 1:
        return None
    lone = shown.fields[0]
    return None if _NOT_SEARCH.search(h := _hint(lone)) or _OTHER_USE.search(h) else lone


def _opener(shown: _Shown) -> browser.Item | None:
    """A magnifier button that uncovers the field."""
    return next(
        (r for r in shown.rows if r.role in ("button", "tab", "menu", "item") and len(r.name) <= 40
         and re.match(r"^\s*(?:open\s+|show\s+|toggle\s+)?(?:quick\s+)?(?:search|find)\b", r.name, re.IGNORECASE)),
        None,
    )  # fmt: skip


def in_front(window: Any) -> bool:
    """Bring the app to the front. Keys go to whatever is in front, so nothing is typed when this fails."""
    from void.control.windows import _bring_hwnd_forward

    hwnd = int(window.NativeWindowHandle or 0)
    if not hwnd:
        return False
    user32 = ctypes.windll.user32
    for _ in range(3):
        if _bring_hwnd_forward(hwnd):
            break
        # Windows refuses a window that did not get the last key press. An Alt press lifts that.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(hwnd)
        user32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.2)
    time.sleep(0.2)
    return int(user32.GetForegroundWindow() or 0) == hwnd


def matches(names: list[str], query: str) -> list[str]:
    """Names that hold at least half of the words searched for, the best first."""
    want = browser._tokens(query)
    scored: list[tuple[float, int, str]] = []
    for at, name in enumerate(names):
        if _FRAME.match(name) or len(name) < 2:
            continue
        low = name.casefold()
        hits = sum(1 for w in want if w in low)
        if want and hits * 2 >= len(want):
            scored.append((-hits / len(want), at, name))
    seen: set[str] = set()
    out: list[str] = []
    for _score, _at, name in sorted(scored):
        short = name if len(name) <= 110 else name[:109].rstrip() + "\u2026"
        if short.casefold() in seen or short.casefold().strip("\"'") == query.casefold():
            continue
        seen.add(short.casefold())
        out.append(short)
    return out


def _wait_for(auto: Any, window: Any, query: str, before: set[str]) -> list[str]:
    """Results that name what was searched for and were not there before, once the list has settled."""
    deadline = time.monotonic() + _WAIT_S
    last: list[str] = []
    while time.monotonic() < deadline:
        time.sleep(0.7)
        try:
            shown = _look(auto, window)
        except Exception:  # noqa: S112
            continue
        rows = [r.name for r in shown.rows if r.name not in before]
        # Rows that can be opened are results; plain text such as "Results for adobe" is only used without them.
        pressable = {r.name for r in shown.rows if r.role in ("item", "link", "button")}
        hits = matches([n for n in rows if n in pressable], query) or matches(rows, query)
        if hits and hits == last:
            return hits
        last = hits
    return last


def _by_link(auto: Any, app: str, query: str, shell_open: Callable[[str], None]) -> tuple[Any, list[str]]:
    template = LINKS[app.casefold()]
    shell_open(template.format(q=quote(query)))
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        time.sleep(0.6)
        if found := _windows(auto, app):
            in_front(found[0])
            return found[0], _wait_for(auto, found[0], query, set())
    raise DesktopError(f"{app} did not open")


def _by_field(auto: Any, app: str, window: Any, query: str) -> tuple[str, list[str]]:
    if not in_front(window):
        raise DesktopError(f"{app} could not be brought to the front, so nothing was typed")
    shown = _look(auto, window)
    how, box = FIELD, _field(shown)
    if box is None and (opener := _opener(shown)) is not None:
        browser._press(opener)
        time.sleep(0.8)
        shown = _look(auto, window)
        box = _field(shown)
    if box is None:
        # The usual search shortcuts. Escape closes whatever a wrong one opened.
        for keys in ("{Ctrl}f", "{Ctrl}k", "{Ctrl}e"):
            auto.SendKeys(keys, waitTime=0.1)
            time.sleep(0.6)
            shown = _look(auto, window)
            focused = auto.GetFocusedControl()
            box = _field(shown)
            if box is None and focused is not None and focused.ControlType == auto.ControlType.EditControl:
                box = browser.Item(0, "input", focused.Name or "search", focused)
            if box is not None:
                how = SHORTCUT
                break
            auto.SendKeys("{Esc}", waitTime=0.05)
    if box is None:
        raise DesktopError(f"no search box is visible in {app}")
    before = set(shown.names)
    browser._fill(auto, box, query, True)
    return how, _wait_for(auto, window, query, before)


def search(
    app: str,
    queries: tuple[str, ...] | list[str],
    *,
    new: bool = False,
    route: str | None = None,
    start: Callable[[], bool],
    shell_open: Callable[[str], None],
) -> Found:
    """Search `app` for the first query that finds something. `start` opens the app and says if a window came.

    Raises DesktopError with a plain reason when the window does not show any result.
    """
    asked = [q for q in (" ".join(q.split())[:120] for q in queries) if q]
    if not asked:
        raise DesktopError("nothing to search for")
    with browser._uia() as auto:
        windows = _windows(auto, app)
        reused = bool(windows)
        if new or not windows:
            before = {int(w.NativeWindowHandle or 0) for w in windows}
            if not start() and not windows:
                raise DesktopError(f"{app} was started, but no window was seen")
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                windows = _windows(auto, app)
                fresh = [w for w in windows if int(w.NativeWindowHandle or 0) not in before]
                if fresh or (windows and before):
                    # An app that keeps a single window has none to add; its own window is used and said so.
                    reused = not fresh
                    windows = fresh or windows
                    break
                time.sleep(0.4)
            time.sleep(1.2)
        why = ""
        linked = app.casefold() in LINKS
        order = [LINK, FIELD] if linked and route != FIELD else [FIELD, LINK] if linked else [FIELD]
        for query in asked:
            for way in order:
                try:
                    if way == LINK:
                        window, results = _by_link(auto, app, query, shell_open)
                        how = LINK
                    else:
                        found = windows or _windows(auto, app)
                        if not found:
                            raise DesktopError(f"{app} is not open")
                        window = found[0]
                        how, results = _by_field(auto, app, window, query)
                except (DesktopError, browser.BrowserError) as e:
                    why = str(e)
                    continue
                if results:
                    return Found(app, query, how, str(window.Name or app), results[:12], reused)
                why = f"{app} shows nothing that matches \u201c{query}\u201d"
        raise DesktopError(why or f"could not search {app}")


def press(app: str, name: str) -> str:
    """Open one result by its name. Payment, delete and sign-out controls are never pressed."""
    with browser._uia() as auto:
        found = _windows(auto, app)
        if not found:
            raise DesktopError(f"{app} is not open")
        in_front(found[0])
        shown = _look(auto, found[0])
        rows = [r for r in shown.rows if r.role != "text"]
        best = matches([r.name for r in rows], name)
        wanted = name.casefold()
        item = next((r for r in rows if r.name.casefold() == wanted), None) or next(
            (r for r in rows if best and r.name.startswith(best[0].rstrip("\u2026"))), None
        )
        if item is None:
            raise DesktopError(f"\u201c{name[:60]}\u201d is not on the screen in {app}")
        before = set(shown.names)
        try:
            browser._press(item)
        except browser.BrowserError as e:
            raise DesktopError(str(e)) from e
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            time.sleep(0.6)
            now = set(_look(auto, found[0]).names)
            if len(now - before) >= 3:
                return f"Opened \u201c{item.name[:80]}\u201d in {app}"
        raise DesktopError(f"pressed \u201c{item.name[:60]}\u201d, but {app} did not change")
