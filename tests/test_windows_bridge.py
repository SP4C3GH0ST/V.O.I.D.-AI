"""Narrow Windows bridge: window list, focus validation, remote desktop argv safety."""

import pytest

from void.control.windows import WindowsToolError, list_visible_windows, open_remote_desktop


def test_list_visible_windows_shape() -> None:
    windows = list_visible_windows()
    assert isinstance(windows, list)
    for w in windows[:5]:
        assert "title" in w and "pid" in w and "process" in w


def test_remote_desktop_rejects_bad_host() -> None:
    with pytest.raises(WindowsToolError):
        open_remote_desktop("bad host; rm -rf /")
    with pytest.raises(WindowsToolError):
        open_remote_desktop("a" * 300)


def test_toolbox_exposes_pc_tools_when_asked() -> None:
    from void.runtime.toolbox import Toolbox

    box = Toolbox(__import__("pathlib").Path("."), "list my open windows and focus Chrome")
    names = {s["function"]["name"] for s in box.specs()}
    assert "list_windows" in names
    assert "focus_window" in names


def test_toolbox_remote_when_asked() -> None:
    from pathlib import Path

    from void.runtime.toolbox import Toolbox

    box = Toolbox(Path("."), "open remote desktop to office-pc")
    names = {s["function"]["name"] for s in box.specs()}
    assert "open_remote_desktop" in names
