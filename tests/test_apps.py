"""Opening apps and sites: only what the owner named, never with arguments."""

from pathlib import Path

import pytest

from void.agents.factory import KNOWN_TOOLS
from void.control import apps, browser
from void.control.apps import CannotOpen, match
from void.runtime.toolbox import Toolbox

START = {
    "Google Chrome": "Chrome",
    "Spotify": "Spotify!App",
    "Steam": "steam",
    "Word": "word",
    "Notepad": "np",
}
START |= {"Epic Games Launcher": "epic", "Visual Studio Code": "code", "Visual Studio 2026": "vs"}


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    done: list[str] = []
    monkeypatch.setattr(apps, "installed", lambda: START)
    monkeypatch.setattr(apps, "_shell_open", done.append)
    monkeypatch.setattr(apps, "_seen", lambda *_a: True)
    # The PC running the tests may really have Spotify or Chrome open.
    monkeypatch.setattr(apps, "_already_open", lambda _name: False)
    monkeypatch.setattr(apps, "_chrome_exe", lambda: None)
    monkeypatch.setattr(apps, "_browser_window_seen", lambda *_a, **_k: True)
    monkeypatch.setattr(apps, "_reuse_tab", lambda _url: False)

    def open_url(url: str, _owner: str) -> str:
        done.append(url)
        return "default"

    monkeypatch.setattr(
        apps,
        "_open_url",
        open_url,
    )
    return done


def test_the_named_app_is_found_and_doubt_is_a_question() -> None:
    names = list(START)
    assert match("chrome", names) == "Google Chrome"
    assert match("the Spotify app", names) == "Spotify"
    assert match("epic games", names) == "Epic Games Launcher"
    assert match("TileBoard", ["Tile Board", "Spotify"]) == "Tile Board"
    assert match("tilebored", ["Tile Board", "Spotify"]) == "Tile Board"
    assert match("lumen fox", ["LUMENBOX", "Spotify"]) == "LUMENBOX"
    assert match("Lumen Socks application", ["LUMENBOX", "Spotify"]) == "LUMENBOX"
    with pytest.raises(CannotOpen, match="several apps match"):
        match("visual studio", names)
    with pytest.raises(CannotOpen, match="no installed app"):
        match("photoshop", names)


def test_an_app_opens_only_when_the_owner_named_it(
    tmp_path: Path, opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from void.control import access

    monkeypatch.setattr(access, "_path", lambda: tmp_path / "access-grants.json")
    access.grant("Spotify", forever=True)
    access.grant("Google Chrome", forever=True)
    result = Toolbox(tmp_path, "Open Spotify please").run("open_app", {"name": "Spotify"})
    assert result.verified and opened == ["shell:AppsFolder\\Spotify!App"]
    # Steam not granted → refuse even when named
    assert not Toolbox(tmp_path, "Open Steam please").run("open_app", {"name": "Steam"}).verified
    assert not Toolbox(tmp_path, "Open Spotify please").run("open_app", {"name": "Steam"}).verified
    assert not Toolbox(tmp_path, "What is Spotify?").run("open_app", {"name": "Spotify"}).verified
    assert not Toolbox(tmp_path, "Open Spotify").run("open_app", {"name": "Spotify --flag & calc"}).verified
    assert len(opened) == 1
    # YouTube ask may open Chrome without saying "Chrome".
    assert (
        Toolbox(tmp_path, "Open YouTube and show me a video")
        .run("open_app", {"name": "Google Chrome"})
        .verified
    )
    assert opened[-1] == "shell:AppsFolder\\Chrome"


def test_a_site_opens_only_when_named_and_deep_links_need_search_intent(
    tmp_path: Path, opened: list[str]
) -> None:
    box = Toolbox(tmp_path, "Open YouTube")
    # Bare open → homepage only (random path from page text must not travel).
    assert box.run("open_website", {"url": "https://www.youtube.com/x?data=private"}).verified
    assert opened == ["https://www.youtube.com/"]
    # Owner asked to search → keep the full results URL.
    search = Toolbox(tmp_path, "Open YouTube and search for a cat video")
    cat = "https://www.youtube.com/results?search_query=cat+videos"
    assert search.run("open_website", {"url": cat}).verified
    assert opened[-1] == cat
    for url in (
        "https://evil.example/",
        "http://youtube.com",
        "file:///C:/x",
        "https://youtube.evil.com/",
        "https://notyoutube.com/",
    ):
        assert not Toolbox(tmp_path, "Open YouTube").run("open_website", {"url": url}).verified, url
    given = "https://example.com/a?b=1"
    assert Toolbox(tmp_path, f"open {given}").run("open_website", {"url": given}).verified
    assert opened[-1] == given


def test_a_site_is_told_from_one_that_only_looks_like_it(monkeypatch: pytest.MonkeyPatch) -> None:
    for host in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        assert apps.on_site(host, "youtube.com"), host
    for host in ("notyoutube.com", "youtube.com.evil.example", ""):
        assert not apps.on_site(host, "youtube.com"), host
    assert apps.first_youtube_watch(["https://notyoutube.com/watch?v=Aw6GkiCvcWs"]) is None

    shown = {
        "netflix": "https://www.netflix.com/browse",
        "other": "https://evil.example/?next=x.com",
        "x": "https://x.com/home",
    }
    monkeypatch.setattr(browser, "_chrome_windows", lambda _auto: list(shown))
    monkeypatch.setattr(browser, "_chrome_tabs", lambda _auto, _window: [])
    monkeypatch.setattr(browser, "_url", lambda _auto, window: shown[window])
    assert browser._pick_window(None, "x.com") == ("x", None)


def test_agents_cannot_open_anything() -> None:
    assert not {"open_app", "open_website"} & KNOWN_TOOLS


def test_play_ask_keeps_watch_url_and_retry_offers_open(tmp_path: Path, opened: list[str]) -> None:
    watch = "https://www.youtube.com/watch?v=Aw6GkiCvcWs"
    play = Toolbox(tmp_path, "Play a video on YouTube of elephants from National Geographic")
    assert play.run("open_website", {"url": watch}).verified
    assert opened[-1] == watch
    # Results page is allowed but play prefers a known watch URL from this turn.
    results = "https://www.youtube.com/results?search_query=elephants"
    box = Toolbox(tmp_path, "Play any video on YouTube")
    box._readable.add(watch)
    assert box.run("open_website", {"url": results}).verified
    assert opened[-1] == watch
    # "I don't see any video" still authorizes open_website / focus.
    retry = Toolbox(tmp_path, "I don't see any video. I don't see any video.")
    names = {s["function"]["name"] for s in retry.specs()}
    assert "open_website" in names and "focus_window" in names
    assert apps.first_youtube_watch([results, watch]) == watch


def test_the_start_menu_is_really_read() -> None:
    found = apps.installed()
    assert match("notepad", list(found)) and not any("uninstall" in n.lower() for n in found)
