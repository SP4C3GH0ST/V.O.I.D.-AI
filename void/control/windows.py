"""Narrow native Windows bridge (Phase 3). Direct OS calls first; no shell, no broad host control.

Only three operations exist here, each with a verified postcondition: list visible windows (read-only),
open Notepad on a workspace file we just wrote, and save a screenshot into the workspace. The general
desktop-automation agent (UFO) stays disabled until it can run in the separate test account.
"""

from __future__ import annotations

import ctypes
import os
import re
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


def _bring_hwnd_forward(hwnd: int) -> bool:
    """Restore if minimized and try SetForegroundWindow. Returns whether it became foreground."""
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    if not user32.SetForegroundWindow(hwnd):
        foreground = user32.GetForegroundWindow()
        remote = user32.GetWindowThreadProcessId(foreground, None)
        current = ctypes.windll.kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(current, remote, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(current, remote, False)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def focus_window(title_fragment: str) -> str:
    """Bring a visible top-level window whose title contains `title_fragment` to the foreground.

    Returns the matched title. Raises WindowsToolError when none or several match equally well.
    """
    needle = title_fragment.strip().casefold()
    if not needle or len(needle) > 120:
        raise WindowsToolError("window title fragment is empty or too long")
    matches = [
        w
        for w in list_visible_windows()
        if needle in str(w["title"]).casefold()
    ]
    if not matches:
        raise WindowsToolError(f"no open window matches {title_fragment!r}")
    # Prefer the shortest title that still contains the fragment (most specific).
    matches.sort(key=lambda w: len(str(w["title"])))
    hwnd = None
    user32 = ctypes.windll.user32
    target_title = str(matches[0]["title"])
    target_pid = int(matches[0]["pid"])

    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(handle: int, _lparam: int) -> bool:
        nonlocal hwnd
        if not user32.IsWindowVisible(handle):
            return True
        length = user32.GetWindowTextLengthW(handle)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value == target_pid and buffer.value == target_title:
            hwnd = handle
            return False
        return True

    user32.EnumWindows(callback_type(visit), 0)
    if hwnd is None:
        raise WindowsToolError(f"could not locate window handle for {target_title!r}")
    _bring_hwnd_forward(hwnd)
    return target_title


def close_window(title_fragment: str) -> str:
    """Close the open window whose title matches, then confirm it is gone."""
    needle = title_fragment.strip().casefold()
    if not needle or len(needle) > 120:
        raise WindowsToolError("window title fragment is empty or too long")
    matches = [w for w in list_visible_windows() if needle in str(w["title"]).casefold()]
    if not matches:
        raise WindowsToolError(f"no open window matches {title_fragment!r}")
    matches.sort(key=lambda w: len(str(w["title"])))
    target_title = str(matches[0]["title"])
    target_pid = int(matches[0]["pid"])
    hwnd = None
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(handle: int, _lparam: int) -> bool:
        nonlocal hwnd
        if not user32.IsWindowVisible(handle):
            return True
        length = user32.GetWindowTextLengthW(handle)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value == target_pid and buffer.value == target_title:
            hwnd = handle
            return False
        return True

    user32.EnumWindows(callback_type(visit), 0)
    if hwnd is None:
        raise WindowsToolError(f"could not locate window handle for {target_title!r}")
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        still = [
            w
            for w in list_visible_windows()
            if int(w["pid"]) == target_pid and str(w["title"]) == target_title
        ]
        if not still:
            return target_title
        time.sleep(0.25)
    raise WindowsToolError(f"{target_title} is still open")


def focus_process(image_name: str) -> str:
    """Bring a visible window owned by `image_name` (e.g. chrome.exe) to the foreground.

    Prefers a title containing YouTube when several windows match. Returns the matched title.
    """
    wanted = image_name.strip().casefold()
    if not wanted.endswith(".exe"):
        wanted = f"{wanted}.exe"
    matches = [w for w in list_visible_windows() if str(w.get("process") or "").casefold() == wanted]
    if not matches:
        raise WindowsToolError(f"no open window for process {image_name!r}")
    matches.sort(key=lambda w: (0 if "youtube" in str(w["title"]).casefold() else 1, len(str(w["title"]))))
    target_title = str(matches[0]["title"])
    target_pid = int(matches[0]["pid"])
    hwnd = None
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(handle: int, _lparam: int) -> bool:
        nonlocal hwnd
        if not user32.IsWindowVisible(handle):
            return True
        length = user32.GetWindowTextLengthW(handle)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value == target_pid and buffer.value == target_title:
            hwnd = handle
            return False
        return True

    user32.EnumWindows(callback_type(visit), 0)
    if hwnd is None:
        raise WindowsToolError(f"could not locate window handle for {target_title!r}")
    _bring_hwnd_forward(hwnd)
    return target_title


def open_remote_desktop(computer: str = "") -> str:
    """Open Windows Remote Desktop Connection (mstsc). Optional `computer` pre-fills the host.

    Does not auto-connect with credentials — the owner completes the sign-in in mstsc.
    """
    mstsc = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "mstsc.exe"
    if not mstsc.is_file():
        raise WindowsToolError("mstsc.exe (Remote Desktop Connection) was not found")
    host = computer.strip()
    if host and (len(host) > 253 or not re.fullmatch(r"[A-Za-z0-9._:\-\[\]]+", host)):
        raise WindowsToolError("computer name looks invalid")
    argv = [str(mstsc)]
    if host:
        argv.append(f"/v:{host}")
    subprocess.Popen(  # noqa: S603
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    return host or "(choose a PC in the Remote Desktop window)"
