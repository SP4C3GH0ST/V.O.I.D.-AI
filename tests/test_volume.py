"""Volume changes only when the owner asked, and the tool reports what Windows read back."""

from pathlib import Path

import pytest

from void.control import volume
from void.runtime.toolbox import Toolbox


def test_volume_tool_is_hidden_unless_asked(tmp_path: Path) -> None:
    names = {s["function"]["name"] for s in Toolbox(tmp_path, "What time is it?").specs()}
    assert "set_volume" not in names
    asked = {s["function"]["name"] for s in Toolbox(tmp_path, "Make it louder").specs()}
    assert "set_volume" in asked


def test_louder_raises_the_volume_windows_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    level = {"n": 26}

    def status() -> tuple[int, bool]:
        return level["n"], False

    def change(delta: int) -> tuple[int, bool]:
        level["n"] = max(0, min(100, level["n"] + delta))
        return status()

    monkeypatch.setattr(volume, "status", status)
    monkeypatch.setattr(volume, "change", change)
    result = Toolbox(tmp_path, "Make it louder").run("set_volume", {})
    assert result.verified and "36%" in result.for_model
    assert level["n"] == 36
