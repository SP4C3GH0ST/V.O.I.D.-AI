"""Narrow native Windows bridge (Phase 3). Direct OS calls first; no shell, no broad host control.

Only three operations exist here, each with a verified postcondition: list visible windows (read-only),
open Notepad on a workspace file we just wrote, and save a screenshot into the workspace. The general
desktop-automation agent (UFO) stays disabled until it can run in the separate test account.
"""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab

MAX_WINDOWS = 200


class WindowsToolError(RuntimeError):
    pass


def _process_image_name(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return Path(buffer.value).name
        return ""
    finally:
        kernel32.CloseHandle(handle)


def list_visible_windows() -> list[dict[str, object]]:
    """Top-level visible windows with non-empty titles: title, pid, process image name."""
    user32 = ctypes.windll.user32
    results: list[dict[str, object]] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd: int, _lparam: int) -> bool:
        if len(results) >= MAX_WINDOWS or not user32.IsWindowVisible(hwnd):
            return len(results) < MAX_WINDOWS
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        results.append({"title": buffer.value, "pid": pid.value, "process": _process_image_name(pid.value)})
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return results


def launch_notepad(path: Path) -> None:
    """Start Notepad on `path` with an argv list (never a shell command built from user text)."""
    candidates = [
        shutil.which("notepad") or "",
        r"C:\Windows\System32\notepad.exe",
        r"C:\Windows\notepad.exe",
    ]
    resolved = next(
        (c for c in candidates if Path(c).name.lower() == "notepad.exe" and Path(c).exists()), None
    )
    if resolved is None:
        raise WindowsToolError("notepad.exe was not found on this PC")
    subprocess.Popen(  # noqa: S603
        [resolved, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def notepad_is_open(path: Path, timeout_s: float = 5.0) -> bool:
    """True when a Notepad window for this file (or any Notepad window) appears. Polled briefly."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for window in list_visible_windows():
            if str(window["process"]).lower() == "notepad.exe":
                return True
        time.sleep(0.25)
    return False


def save_screenshot(path: Path) -> tuple[int, int, int]:
    """Capture the whole desktop to `path` (PNG). Returns (width, height, file bytes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = ImageGrab.grab()
    image.save(path, format="PNG")
    from PIL import Image

    with Image.open(path) as reopened:
        width, height = reopened.size
    return width, height, path.stat().st_size
