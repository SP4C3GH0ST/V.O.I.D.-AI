"""After a task, minimize apps VOID used, except windows the owner asked to leave open."""

from __future__ import annotations

import ctypes
import json
import os
import re
from ctypes import wintypes
from pathlib import Path
from typing import Any

_KEEP_DEFAULT = ("v.o.i.d", "void", "cursor")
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


def policy() -> dict[str, Any]:
    path = _store()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    data = {"minimize_after_task": True, "keep_open": []}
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
    keep_match = re.search(
        r"\b(?:leave|keep)\s+(.+?)\s+(?:open|maximized|untouched)\b|\bexcept\s+(.+)$",
        text,
    )
    if re.search(r"\bminimi[sz]e\b.{0,40}\b(after|when).{0,20}\b(task|done|finish)", text) or keep_match:
        data["minimize_after_task"] = True
        keep = [str(x) for x in (data.get("keep_open") or []) if str(x).strip()]
        if keep_match:
            raw = keep_match.group(1) or keep_match.group(2) or ""
            for part in re.split(r",| and ", raw):
                name = part.strip(" .")
                if name and name not in keep and name not in {"void", "cursor", "them", "it"}:
                    keep.append(name)
        data["keep_open"] = keep
        _store().write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            from void.personal.profile import load_profile, save_profile

            profile = load_profile()
            profile["keep_open"] = keep
            save_profile(profile)
        except Exception:  # noqa: S110
            pass
        kept = ", ".join(keep) or "VOID"
        return f"After a task, minimize apps except {kept}."
    return None


def after_task(used: list[str] | None = None) -> str:
    """Minimize windows VOID used this turn, leaving the owner's keep-open apps alone."""
    data = policy()
    if not data.get("minimize_after_task", True):
        return ""
    keep = [str(x).lower() for x in (data.get("keep_open") or [])]
    try:
        from void.personal.profile import load_profile

        keep.extend(str(x).lower() for x in (load_profile().get("keep_open") or []))
    except Exception:  # noqa: S110
        pass
    keep.extend(_KEEP_DEFAULT)
    needles = [n.lower() for n in (used or []) if n]
    if not needles:
        return ""
    user32 = ctypes.windll.user32
    minimized: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[untyped-decorator]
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
