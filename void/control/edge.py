"""Search in the owner's Microsoft Edge window. Chrome tools do not drive Edge."""

from __future__ import annotations

import contextlib
import time
from typing import Any

from void.control.windows import WindowsToolError, focus_process, list_visible_windows


class EdgeError(RuntimeError):
    """Safe to show the owner."""


def _edge_title() -> str | None:
    for window in list_visible_windows():
        if str(window.get("process") or "").casefold() == "msedge.exe":
            return str(window.get("title") or "")
    return None


def _address_bar() -> tuple[Any, Any]:
    import uiautomation as auto

    for window in auto.GetRootControl().GetChildren():
        if not window.Name or "edge" not in window.Name.lower():
            continue
        for control, _depth in auto.WalkControl(window, maxDepth=12):
            name = (control.Name or "").strip().lower()
            if control.ControlType == auto.ControlType.EditControl and "address" in name:
                return window, control
    return None, None


def search(query: str) -> str:
    """Put `query` in Edge's address bar, press Enter, and read the window title back."""
    query = " ".join(query.split())
    if not query or len(query) > 200:
        raise EdgeError("search text must be 1-200 characters")
    if _edge_title() is None:
        raise EdgeError("Microsoft Edge is not open")
    try:
        focus_process("msedge.exe")
    except WindowsToolError as e:
        raise EdgeError(str(e)) from e
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        window, bar = _address_bar()
        if bar is None:
            raise EdgeError("Edge's address bar was not found")
        with contextlib.suppress(Exception):
            window.SetActive()
        bar.SetFocus()
        time.sleep(0.15)
        try:
            bar.GetValuePattern().SetValue(query)
        except Exception as e:
            raise EdgeError("could not type into Edge's address bar") from e
        auto.SendKeys("{Enter}", waitTime=0.05)
    deadline = time.monotonic() + 12
    last = _edge_title() or ""
    words = [w for w in query.casefold().split() if len(w) > 2]
    while time.monotonic() < deadline:
        time.sleep(0.4)
        last = _edge_title() or ""
        low = last.casefold()
        if words and all(word in low for word in words[:3]):
            return last
        if last and "new tab" not in low:
            return last
    raise EdgeError(f"Edge did not show results for {query!r}. Window title is {last or 'missing'}.")
