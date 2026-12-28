"""Steam store pages open in the Steam app, and only when the owner mentioned Steam."""

from pathlib import Path

from void.runtime.toolbox import Toolbox


def test_steam_page_is_offered_only_when_steam_is_named(tmp_path: Path) -> None:
    quiet = {s["function"]["name"] for s in Toolbox(tmp_path, "What time is it?").specs()}
    assert "steam_page" not in quiet
    asked = {
        s["function"]["name"]
        for s in Toolbox(tmp_path, "Open Steam and open the Red Dead Redemption 2 page").specs()
    }
    assert "steam_page" in asked
