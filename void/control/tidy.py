"""After a task, minimize apps VOID used — except YouTube Music and Macro Deck, until the owner says otherwise."""

from __future__ import annotations

import ctypes
import json
import os
import re
from ctypes import wintypes
from pathlib import Path

_KEEP_DEFAULT = ("youtube music", "macro deck", "v.o.i.d", "cursor")
_SKIP_PROCESS = {
    "explorer.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "applicationframehost.exe",
    "textinputhost.exe",
    "systemsettings.exe",
}


def _store() -> Path:
    folder = Path(os.environ.get("LOCALAPPDATA", "")) / "VOID"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "window-policy.json"


def policy() -> dict[str, object]:
    path = _store()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    data = {"minimize_after_task": True, "keep_open": ["YouTube Music", "Macro Deck"]}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def remember_from_ask(asked: str) -> str | None:
    """Update the stored policy when the owner changes the minimize rule. Returns a memory sentence."""
    text = asked.lower()
    data = policy()
    if re.search(r"\b(don'?t|do not|stop|never)\b.{0,24}\bminimi[sz]e\b", text):
        data["minimize_after_task"] = False
        _store().write_text(json.dumps(data, indent=2), encoding="utf-8")
        return "Do not minimize apps after a task until asked again."
    if re.search(r"\bminimi[sz]e\b.{0,40}\b(after|when).{0,20}\b(task|done|finish)", text) or re.search(
        r"\bexcept music and macro\s*deck\b", text
    ):
        data["minimize_after_task"] = True
        data["keep_open"] = ["YouTube Music", "Macro Deck"]
        _store().write_text(json.dumps(data, indent=2), encoding="utf-8")
        return "After a task, minimize apps except YouTube Music and Macro Deck."
    return None


def after_task(used: list[str] | None = None) -> str:
    """Minimize windows VOID used this turn, leaving YouTube Music and Macro Deck open."""
    data = policy()
    if not data.get("minimize_after_task", True):
        return ""
    keep = [str(x).lower() for x in (data.get("keep_open") or ["YouTube Music", "Macro Deck"])]
    keep.extend(_KEEP_DEFAULT)
    needles = [n.lower() for n in (used or []) if n]
    if not needles:
        return ""
    user32 = ctypes.windll.user32
    minimized: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        low = title.lower()
        if any(token in low for token in keep):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = _process_name(int(pid.value)).lower()
        if proc in _SKIP_PROCESS:
            return True
        if not any(n in low or n in proc for n in needles):
            return True
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        minimized.append(title)
        return True

    user32.EnumWindows(visit, 0)
    if not minimized:
        return ""
    return "Minimized " + ", ".join(minimized[:6]) + "."


def _process_name(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)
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
