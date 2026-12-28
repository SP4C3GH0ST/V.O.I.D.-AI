"""Screen control maps clicks and deletes its frames. Tests do not touch the real screen."""

from pathlib import Path

import pytest

from void.control import hands
from void.runtime.toolbox import Toolbox


def test_screen_tools_are_offered_for_remote_work(tmp_path: Path) -> None:
    quiet = {s["function"]["name"] for s in Toolbox(tmp_path, "What time is it?").specs()}
    assert "screen_see" not in quiet
    asked = {
        s["function"]["name"]
        for s in Toolbox(tmp_path, "Take remote control and change the lighting").specs()
    }
    assert {"screen_see", "screen_click_at", "screen_keys", "screen_press"} <= asked


def test_frames_are_deleted_permanently(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "session"
    folder.mkdir()
    (folder / "frame.jpg").write_bytes(b"frame")
    monkeypatch.setattr(hands, "_SESSION", folder)
    hidden = {"n": 0}
    monkeypatch.setattr("void.control.cursor.hide", lambda: hidden.__setitem__("n", hidden["n"] + 1))
    hands.end_session()
    assert not folder.exists()
    assert hidden["n"] == 1


def test_click_maps_screenshot_pixels_back_to_the_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hands, "_LAST", (100, 50, 640, 360, 2.0))
    assert hands._screen_point(10, 20) == (120, 90)
    with pytest.raises(hands.HandsError):
        hands._screen_point(900, 10)


def test_screen_see_looks_at_the_named_app(tmp_path: Path) -> None:
    lighting = Toolbox(tmp_path, "change the lighting to winter")
    assert lighting._screen_focus() == "GREENTEK"
    tile = Toolbox(tmp_path, "edit the Spotify tile and leave only the icon")
    assert tile._screen_focus() == "Macro Deck"
