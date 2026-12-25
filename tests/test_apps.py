"""Opening apps and sites: only what the owner named, never with arguments."""

from pathlib import Path

import pytest

from void.agents.factory import KNOWN_TOOLS
from void.control import apps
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
    return done


def test_the_named_app_is_found_and_doubt_is_a_question() -> None:
    names = list(START)
    assert match("chrome", names) == "Google Chrome"
    assert match("the Spotify app", names) == "Spotify"
    assert match("epic games", names) == "Epic Games Launcher"
    with pytest.raises(CannotOpen, match="several apps match"):
        match("visual studio", names)
    with pytest.raises(CannotOpen, match="no installed app"):
        match("photoshop", names)


def test_an_app_opens_only_when_the_owner_named_it(tmp_path: Path, opened: list[str]) -> None:
    result = Toolbox(tmp_path, "Open Spotify please").run("open_app", {"name": "Spotify"})
    assert result.verified and opened == ["shell:AppsFolder\\Spotify!App"]
    assert not Toolbox(tmp_path, "Open Spotify please").run("open_app", {"name": "Steam"}).verified
    assert not Toolbox(tmp_path, "What is Spotify?").run("open_app", {"name": "Spotify"}).verified
    assert not Toolbox(tmp_path, "Open Spotify").run("open_app", {"name": "Spotify --flag & calc"}).verified
    assert len(opened) == 1
    # YouTube ask may open Chrome without saying "Chrome".
    assert Toolbox(tmp_path, "Open YouTube and show me a video").run(
        "open_app", {"name": "Google Chrome"}
    ).verified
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
    for url in ("https://evil.example/", "http://youtube.com", "file:///C:/x", "https://youtube.evil.com/"):
        assert not Toolbox(tmp_path, "Open YouTube").run("open_website", {"url": url}).verified, url
    given = "https://example.com/a?b=1"
    assert Toolbox(tmp_path, f"open {given}").run("open_website", {"url": given}).verified
    assert opened[-1] == given


def test_agents_cannot_open_anything() -> None:
    assert not {"open_app", "open_website"} & KNOWN_TOOLS


def test_the_start_menu_is_really_read() -> None:
    found = apps.installed()
    assert match("notepad", list(found)) and not any("uninstall" in n.lower() for n in found)
