"""Move-risk checks are general: ordinary files, locked files, and VOID's own store."""

import ctypes
from pathlib import Path

from void.control.move_risk import assess, owner_wants_move_risk, resolve_asked_path
from void.control.storage import void_roots
from void.runtime.toolbox import Toolbox


def test_ordinary_file_is_low_risk(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("hello", encoding="utf-8")
    data = assess(target)
    assert data["exists"] is True
    assert data["risk"] == "low"
    assert data["safe_to_move"] is True
    assert data["in_use"] is False


def test_locked_file_is_not_safe(tmp_path: Path) -> None:
    target = tmp_path / "open.bin"
    target.write_bytes(b"busy")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(str(target), 0x80000000, 0, None, 3, 0x80, None)
    try:
        data = assess(target)
    finally:
        kernel32.CloseHandle(handle)
    assert data["in_use"] is True
    assert data["safe_to_move"] is False
    assert data["risk"] in {"high", "critical"}


def test_void_data_is_critical() -> None:
    data = assess(void_roots()["data"])
    assert data["risk"] == "critical"
    assert data["safe_to_move"] is False
    assert any("VOID" in item for item in data["critical_to"])


def test_move_ask_is_detected() -> None:
    assert owner_wants_move_risk("Is it safe to move this folder?")
    assert owner_wants_move_risk("Can you migrate my documents to D:\\Archive?")
    assert not owner_wants_move_risk("What is the brightness of the monitors?")


def test_assess_move_tool_reports_risk(tmp_path: Path) -> None:
    target = tmp_path / "photo.jpg"
    target.write_bytes(b"abc")
    box = Toolbox(tmp_path, f"Is it safe to move {target}?")
    result = box.run("assess_move", {"path": str(target)})
    assert result.verified is True
    assert "Risk: low" in result.for_model
    assert "did not move anything" in result.for_model


def test_void_database_words_resolve_to_void_data() -> None:
    path = resolve_asked_path("", "Would it be safe to migrate the VOID database?")
    assert path == void_roots()["data"].resolve()
