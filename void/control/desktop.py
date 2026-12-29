"""Read and operate a granted app's window through Windows UI Automation.

The owner's own mouse is not moved: controls are invoked in place, so the owner can keep working.
Only apps granted on the Permissions tab may be touched. Payment, delete and sign-out controls are never pressed.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

import psutil

_LOCK = threading.RLock()
_RISKY = re.compile(
    r"\b(pay|payment|buy|purchase|checkout|subscribe|delete|remove|sign\s*out|log\s*out|uninstall|format)\b",
    re.IGNORECASE,
)


class DesktopError(RuntimeError):
    """Safe to show the owner."""


@dataclass
class Control:
    index: int
    role: str
    name: str
    control: Any


def _uia() -> Any:
    import uiautomation as auto

    return auto


def _windows_for(process_hint: str) -> list[Any]:
    auto = _uia()
    hint = process_hint.lower().replace(" ", "")
    found = []
    for window in auto.GetRootControl().GetChildren():
        if not window.Name:
            continue
        try:
            proc = psutil.Process(window.ProcessId).name().lower()
        except psutil.Error:
            continue
        title = window.Name.lower().replace(" ", "")
        # A Chrome tab titled ChatGPT is not the ChatGPT app.
        if hint in {"chatgpt", "chatgptclassic"} and "chrome" in proc:
            continue
        if hint in proc.replace(".exe", "") or hint in title:
            found.append(window)
    found.sort(key=lambda w: 0 if (w.Name or "").lower().replace(" ", "") == hint else 1)
    return found


def look(app: str, limit: int = 80) -> str:
    """Visible text and numbered controls of `app`'s window."""
    with _LOCK:
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            windows = _windows_for(app)
            if not windows:
                raise DesktopError(f"no open window for {app}")
            window = windows[0]
            lines = [f"Window: {window.Name}"]
            controls = _controls(auto, window, limit)
            texts = []
            for control, _depth in auto.WalkControl(window, maxDepth=12):
                name = (control.Name or "").strip()
                if name and control.ControlType == auto.ControlType.TextControl and name not in texts:
                    texts.append(name)
                if len(texts) >= 40:
                    break
            if texts:
                lines.append("Text:")
                lines.extend(f"- {t}" for t in texts)
            if controls:
                lines.append("Controls:")
                lines.extend(f"{c.index}. {c.role}: {c.name}" for c in controls)
            return "\n".join(lines)


def _controls(auto: Any, window: Any, limit: int) -> list[Control]:
    kinds = {
        auto.ControlType.ButtonControl: "button",
        auto.ControlType.EditControl: "field",
        auto.ControlType.HyperlinkControl: "link",
        auto.ControlType.MenuItemControl: "menu",
        auto.ControlType.TabItemControl: "tab",
        auto.ControlType.CheckBoxControl: "checkbox",
        auto.ControlType.ListItemControl: "item",
    }
    out: list[Control] = []
    for control, _depth in auto.WalkControl(window, maxDepth=14):
        role = kinds.get(control.ControlType)
        name = (control.Name or "").strip()
        if not role or not name:
            continue
        try:
            if control.IsOffscreen:
                continue
        except Exception:  # noqa: S110
            pass
        out.append(Control(len(out) + 1, role, name[:120], control))
        if len(out) >= limit:
            break
    return out


def _pick(controls: list[Control], target: str) -> Control:
    wanted = target.strip()
    if wanted.isdigit():
        index = int(wanted)
        hit = next((c for c in controls if c.index == index), None)
        if hit is None:
            raise DesktopError(f"no control number {index}")
        return hit
    low = wanted.lower()
    hits = [c for c in controls if low in c.name.lower()]
    if not hits:
        raise DesktopError(f"no control named {wanted[:60]!r}")
    if len(hits) > 1 and not any(c.name.lower() == low for c in hits):
        names = ", ".join(c.name for c in hits[:5])
        raise DesktopError(f"several controls match: {names}")
    return next((c for c in hits if c.name.lower() == low), hits[0])


def click(app: str, target: str) -> str:
    with _LOCK:
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            windows = _windows_for(app)
            if not windows:
                raise DesktopError(f"no open window for {app}")
            item = _pick(_controls(auto, windows[0], 120), target)
            if _RISKY.search(item.name):
                raise DesktopError(
                    f"“{item.name[:60]}” is a payment, delete or sign-out control — not pressed"
                )
            try:
                item.control.GetInvokePattern().Invoke()
            except Exception:
                try:
                    item.control.GetLegacyIAccessiblePattern().DoDefaultAction()
                except Exception:
                    try:
                        # Menus often have no Invoke pattern. Click the control itself, then put the
                        # owner's pointer back where it was.
                        import ctypes
                        import ctypes.wintypes

                        point = ctypes.wintypes.POINT()
                        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
                        item.control.Click(simulateMove=False)
                        ctypes.windll.user32.SetCursorPos(point.x, point.y)
                    except Exception as e:
                        raise DesktopError(f"could not press {item.name[:60]}") from e
            from void.control import cursor

            cursor.point_at_window(app)
            return f"Pressed {item.name}"


def hotkey(app: str, keys: str) -> str:
    """Send a shortcut to the app window. The owner's mouse is not moved."""
    with _LOCK:
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            windows = _windows_for(app)
            if not windows:
                raise DesktopError(f"no open window for {app}")
            windows[0].SetFocus()
            auto.SendKeys(keys)
            return f"Sent {keys} to {app}"


def type_text(app: str, text: str, target: str | None = None) -> str:
    with _LOCK:
        auto = _uia()
        with auto.UIAutomationInitializerInThread():
            windows = _windows_for(app)
            if not windows:
                raise DesktopError(f"no open window for {app}")
            controls = _controls(auto, windows[0], 120)
            field = (
                _pick(controls, target) if target else next((c for c in controls if c.role == "field"), None)
            )
            if field is None:
                raise DesktopError("no text field in that window")
            try:
                field.control.GetValuePattern().SetValue(text)
            except Exception as e:
                raise DesktopError(f"could not type into {field.name[:60]}") from e
            return f"Typed into {field.name}"
