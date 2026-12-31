"""What can be pressed or read in one window, with its place on the screen.

Windows UI Automation names the controls. Apps that draw their own window name none; then the text on the
screenshot is read instead. Either way the model gets numbers to press, so it does not have to guess pixels.
"""

from __future__ import annotations

import ctypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from void.control import browser

MAX_SHOWN = 60
MIN_NAMED = 6
"""With fewer named controls than this, the text on the picture is read too."""

# The parts of every window. The model is not offered them, so it cannot close what the owner works in.
_FRAME = re.compile(r"^(?:minimi[sz]e|maximi[sz]e|restore|close)\b|^system$", re.IGNORECASE)
# Older toolkits report a button that stays down as text: "Pause Button not pressed".
TOGGLE = re.compile(r"\bbutton\b.*\bpressed\b", re.IGNORECASE)


@dataclass(frozen=True)
class Spot:
    """One thing on screen. x and y are its middle, in screen pixels."""

    role: str
    name: str
    x: int
    y: int


def named(hwnd: int, limit: int = MAX_SHOWN) -> list[Spot]:
    """Controls the app itself names, top to bottom."""
    with browser._uia() as auto:
        window = auto.ControlFromHandle(hwnd)
        if window is None:
            return []
        out: list[Spot] = []
        for role, name, control in browser._elements(auto, window, 500, text=True):
            if role == "text":
                if not TOGGLE.search(name):
                    continue
                role = "button"
            if _FRAME.match(name):
                continue
            spot = _place(role, name, control)
            if spot is not None:
                out.append(spot)
            if len(out) >= limit:
                break
    return out


def _place(role: str, name: str, control: Any) -> Spot | None:
    try:
        own = int(getattr(control, "NativeWindowHandle", 0) or 0)
        if own and not ctypes.windll.user32.IsWindowVisible(own):
            return None  # A closed dialog that the app keeps for later.
        rect = control.BoundingRectangle
        width, height = rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        return None
    if width < 6 or height < 6:
        return None
    return Spot(role, name or "(no name)", rect.left + width // 2, rect.top + height // 2)


def read(picture: Path, origin: tuple[int, int], scale: float, limit: int = MAX_SHOWN) -> list[Spot]:
    """Text on the screenshot, with its place on the screen."""
    from void.control.ocr import read_lines

    return [
        Spot("text", line.text[:80], origin[0] + round(line.cx * scale), origin[1] + round(line.cy * scale))
        for line in read_lines(picture)[:limit]
        if len(line.text.strip()) >= 2
    ]


def listing(spots: list[Spot], origin: tuple[int, int], scale: float) -> str:
    """The numbered list, with places as pixels of the screenshot the model looks at."""
    rows = []
    for number, spot in enumerate(spots, 1):
        x, y = round((spot.x - origin[0]) / scale), round((spot.y - origin[1]) / scale)
        rows.append(f"[{number}] {spot.role}: {spot.name[:80]} ({x}, {y})")
    return "\n".join(rows)
