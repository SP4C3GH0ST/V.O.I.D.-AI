"""Reading windows: which window belongs to an app, where its search box is, and what can be pressed."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from void.control import app_search, browser, controls, target
from void.control.controls import Spot


def _control(left: int, top: int, right: int, bottom: int, **more: Any) -> SimpleNamespace:
    return SimpleNamespace(
        BoundingRectangle=SimpleNamespace(left=left, top=top, right=right, bottom=bottom), **more
    )


def test_controls_are_numbered_with_their_place_on_the_screenshot(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = [
        ("button", "Close", _control(1900, 0, 1920, 20)),
        ("button", "Save", _control(100, 200, 200, 240)),
        ("button", "", _control(300, 200, 340, 240)),
        ("text", "a hairline", _control(0, 0, 400, 1)),
        ("text", "gone", SimpleNamespace()),
    ]

    @contextmanager
    def uia() -> Iterator[Any]:
        yield SimpleNamespace(ControlFromHandle=lambda hwnd: object() if hwnd == 7 else None)

    monkeypatch.setattr(browser, "_uia", uia)
    monkeypatch.setattr(browser, "_elements", lambda *_a, **_k: iter(seen))
    spots = controls.named(7)
    # The window's own buttons are not offered, and what has no size cannot be pressed.
    assert spots == [Spot("button", "Save", 150, 220), Spot("button", "(no name)", 320, 220)]
    assert controls.named(8) == []
    assert controls.listing(spots, (100, 200), 2.0) == (
        "[1] button: Save (25, 10)\n[2] button: (no name) (110, 10)"
    )


@pytest.mark.parametrize(
    ("app", "title", "process", "rank"),
    [
        ("Spotify", "Spotify", "Spotify.exe", 4),
        ("Spotify", "Some song - Some band", "Spotify.exe", 3),
        ("Microsoft Store", "Home - Microsoft Store", "ApplicationFrameHost.exe", 2),
        ("Notepad++", "todo.txt - Notepad++", "editor.exe", 1),
        # A page or a file about the app is not the app.
        ("Spotify", "Spotify - Web Player - Google Chrome", "chrome.exe", 0),
        ("Discord", "how discord works.docx", "winword.exe", 0),
        ("Spotify", "Some page - Work - Microsoft\u200b Edge", "msedge.exe", 0),
        ("Google Chrome", "New Tab - Google Chrome", "chrome.exe", 3),
        ("Microsoft Edge", "New tab - Profile 1 - Microsoft\u200b Edge", "msedge.exe", 3),
        # A web app has its own window and starts the title with its name.
        ("YouTube Music", "YouTube Music - Some song", "chrome.exe", 3),
    ],
)
def test_a_window_belongs_to_the_app_or_only_mentions_it(
    app: str, title: str, process: str, rank: int
) -> None:
    assert target.rank(app, title, process) == rank


def _item(role: str, name: str, **props: str) -> browser.Item:
    return browser.Item(1, role, name, SimpleNamespace(**props))


def test_the_search_box_is_found_by_what_the_app_says_about_it() -> None:
    message = _item("input", "Message")
    box = _item("input", "", AutomationId="GlobalSearchBox")
    assert app_search._field(app_search._Shown([message, box], [])) is box
    # One lone field is taken for it, but never a field that is for something else.
    only = _item("input", "Type here")
    assert app_search._field(app_search._Shown([only], [])) is only
    for other in ("Password", "Type a message", "E-mail or username"):
        assert app_search._field(app_search._Shown([_item("input", other)], [])) is None
    assert app_search._field(app_search._Shown([_item("input", "Search messages")], [])) is not None
    magnifier = _item("button", "Open search")
    assert (
        app_search._opener(app_search._Shown([], [_item("text", "Search results"), magnifier])) is magnifier
    )


def test_results_must_hold_the_words_and_come_best_first() -> None:
    names = ["Close", "Adobe", "Paint", "Reader for PDF", "Adobe Acrobat Reader", "adobe acrobat reader"]
    assert app_search.matches(names, "adobe reader") == ["Adobe Acrobat Reader", "Adobe", "Reader for PDF"]
    assert app_search.matches(["Paint", "Clock"], "adobe reader") == []


class _Tabs:
    """A made-up Chrome: windows with tab titles, and which one is selected."""

    def __init__(self, *windows: list[str]) -> None:
        self.windows = [list(w) for w in windows]
        self.selected = ""

    def patch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        @contextmanager
        def uia() -> Iterator[Any]:
            yield None

        monkeypatch.setattr(browser, "_uia", uia)
        monkeypatch.setattr(browser, "_chrome_windows", lambda _auto: self.windows)
        monkeypatch.setattr(browser, "_chrome_tabs", lambda _auto, w: [SimpleNamespace(Name=t) for t in w])
        monkeypatch.setattr(browser, "_selected", lambda tab: tab.Name == self.selected)
        monkeypatch.setattr(time, "sleep", lambda _s: None)


def test_an_open_tab_is_found_without_touching_it(monkeypatch: pytest.MonkeyPatch) -> None:
    _Tabs(["Inbox", "Song - YouTube Music"], ["Piano - YouTube"]).patch(monkeypatch)
    assert browser.open_tab_title("youtube.com") == "Piano - YouTube"
    assert browser.open_tab_title("netflix.com") is None

    def broken(_auto: Any) -> Any:
        raise OSError("no Chrome")

    monkeypatch.setattr(browser, "_chrome_windows", broken)
    assert browser.open_tab_title("youtube.com") is None


def test_a_new_tab_is_the_one_that_was_just_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    chrome = _Tabs(["Piano - YouTube"])
    chrome.patch(monkeypatch)

    def open_url(_url: str) -> None:
        chrome.windows[0].append("YouTube")
        chrome.selected = "YouTube"

    _window, tab = browser._new_tab(None, "youtube.com", open_url)
    assert tab is not None and tab.Name == "YouTube"

    monkeypatch.setattr(time, "monotonic", iter(range(0, 1000, 5)).__next__)
    with pytest.raises(browser.BrowserError, match="did not open"):
        browser._new_tab(None, "youtube.com", lambda _url: None)
