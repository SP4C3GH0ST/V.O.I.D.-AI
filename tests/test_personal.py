"""Personal folders, classification, monitor matching, and guarded scripts."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from void.control.peripherals import Monitor, pick_monitor
from void.personal.adapters import AdapterError
from void.personal.adapters import scan as scan_adapter
from void.personal.classify import folder_for
from void.personal.profile import clear_cache, ensure_seeded, save_profile
from void.personal.scripts import PersonalScriptError, run_script, save_script, scan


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


def test_memory_folders_follow_the_words() -> None:
    assert folder_for("CALL ME SIR WHENEVER FINISHING SENTENCES LIKE JARVIS") == "persona"
    assert folder_for("Prefer YouTube Music for playing songs.") == "music"
    assert folder_for("Prefer ACME LIGHTS Dynamic Theme winter.") == "lighting"
    assert folder_for("second monitor is the vertical Globex") == "displays"
    assert folder_for("VOID must not delete its own database") == "safety"


def test_monitor_names_and_roles_still_match_this_layout() -> None:
    screens = _screens()
    assert pick_monitor("the vertical Globex", screens).hardware_id == "GLX0002"
    assert pick_monitor("primary ultrawide", screens).hardware_id == "ACM0001"
    assert pick_monitor("the TV", screens).hardware_id == "INI0003"
    assert pick_monitor("second monitor", screens).hardware_id == "GLX0002"


def test_personal_script_refuses_system_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    clear_cache()
    with pytest.raises(PersonalScriptError):
        scan("import os\nRESULT = os.listdir('C:/Windows')")
    with pytest.raises(PersonalScriptError):
        scan("import ctypes\nRESULT = 1")
    saved = save_script("hello_task", "RESULT = 'ready'", purpose="demo")
    assert saved["name"] == "hello_task"
    assert run_script("hello_task")["result"] == "ready"


def test_seed_writes_only_under_the_personal_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    clear_cache()
    data = ensure_seeded()
    assert (tmp_path / "personal" / "profile.json").is_file()
    save_profile(data)
    assert "persona" in data
    clear_cache()


def test_personal_adapter_refuses_system_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    clear_cache()
    with pytest.raises(AdapterError):
        scan_adapter("import subprocess\nRESULT = 1")
    with pytest.raises(AdapterError):
        scan_adapter("import ctypes\nRESULT = 1")
    scan_adapter("from void.control import hands\n\ndef apply(asked):\n    return 'ok'\n")
    clear_cache()
