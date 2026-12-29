"""Monitor matching and peripheral tool gates."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from void.control.guard import refuse_if_unsafe
from void.control.peripherals import Monitor, pick_monitor, request_from_text
from void.personal.profile import clear_cache, save_profile
from void.runtime.disclosure import is_pc_control_topic
from void.runtime.intent import tool_nudge
from void.runtime.pc_intent import requested_pc_tools
from void.runtime.toolbox import Toolbox


@pytest.fixture(autouse=True)
def _empty_personal_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """These tests must not read the real profile of the PC they run on."""
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    clear_cache()
    yield
    clear_cache()


def _screens() -> list[Monitor]:
    return [
        Monitor("\\\\.\\DISPLAY3", "ACM0001", "Acme Wide", 3440, 1440, True, False, 50, 50, True),
        Monitor("\\\\.\\DISPLAY1", "GLX0002", "Globex Tall", 1080, 1920, False, True, 100, 100, True),
        Monitor("\\\\.\\DISPLAY2", "INI0003", "Initech", 1280, 720, False, False, None, None, False),
    ]


def test_second_monitor_is_the_vertical_portrait_one() -> None:
    screens = _screens()
    assert pick_monitor("second monitor", screens).hardware_id == "GLX0002"
    assert pick_monitor("the vertical Globex", screens).name.startswith("Globex")
    assert pick_monitor("primary ultrawide", screens).hardware_id == "ACM0001"
    assert pick_monitor("the TV", screens).hardware_id == "INI0003"


def test_brightness_ask_does_not_become_a_research_project() -> None:
    note = tool_nudge(
        "Create an agentic task that increases the brightness of the second Globex monitor",
        has_ops=True,
    )
    assert note
    assert "set_brightness" in note
    assert "propose_agents" not in note
    assert "create_project" not in note
    assert "set_brightness" in requested_pc_tools("Can you increase the brightness of the second monitor?")
    assert is_pc_control_topic("Globex Monitor Brightness Automation")


def test_a_screen_named_in_the_profile_is_pc_control() -> None:
    assert not is_pc_control_topic("Research the Globex screen")
    save_profile({"monitor_aliases": {"Globex Tall": "GLX0002", "second": "GLX0002"}})
    assert is_pc_control_topic("Research the Globex screen")
    assert not is_pc_control_topic("Research the second quarter")


def test_brightness_tool_is_offered_only_when_asked(tmp_path: Path) -> None:
    quiet = {s["function"]["name"] for s in Toolbox(tmp_path, "What time is it?").specs()}
    assert "set_brightness" not in quiet
    asked = {
        s["function"]["name"]
        for s in Toolbox(tmp_path, "Increase the brightness of the second monitor").specs()
    }
    assert "set_brightness" in asked
    assert "read_peripherals" in asked


def test_increase_without_a_number_steps_up() -> None:
    parsed = request_from_text("increase the brightness of the Globex")
    assert parsed["percent"] is None
    assert parsed["delta"] == 10


def test_shell_cannot_delete_void_database() -> None:
    with pytest.raises(ValueError, match="database"):
        refuse_if_unsafe("DROP DATABASE void;")
    with pytest.raises(ValueError, match="program files"):
        refuse_if_unsafe(r"Remove-Item -Recurse $env:LOCALAPPDATA\VOID")
