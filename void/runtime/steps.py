"""What a tool step shows in chat while it runs: what it works on, and afterwards what came back."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from void.memory import looks_like_secret
from void.runtime.base import ToolFinished, ToolStarted

if TYPE_CHECKING:
    from void.runtime.toolbox import ToolResult

TARGET_CHARS = 160
OUTPUT_CHARS = 2_400

# The first argument present says what the step works on.
_KEYS = (
    "query",
    "filename",
    "path",
    "url",
    "name",
    "app",
    "title",
    "site",
    "topic",
    "command",
    "text",
    "key",
    "keys",
    "content",
    "level",
)
# Steps whose own result is worth reading. Private messages, remembered facts and pictures are left out.
_SHOWN = {
    "app_search",
    "assess_move",
    "browser_look",
    "browser_play",
    "browser_search",
    "edge_search",
    "folder_size",
    "list_agents",
    "list_projects",
    "list_windows",
    "list_workflows",
    "news_search",
    "pc_inventory",
    "read_article",
    "read_page",
    "read_peripherals",
    "run_personal_script",
    "run_python",
    "run_script",
    "run_shell",
    "running_apps",
    "set_brightness",
    "set_lighting",
    "set_volume",
    "web_search",
}
_CODE_KEYS = {"run_python": "code", "run_shell": "command", "run_script": "path"}


def target(tool: str, args: dict[str, Any]) -> str:
    """A short plain line such as the search words, the file name or the site. Empty when there is none."""
    first = _CODE_KEYS.get(tool)
    for key in (*([first] if first else []), *_KEYS):
        value = args.get(key)
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            continue
        text = " ".join(str(value).split())
        if not text or looks_like_secret(text):
            continue
        if text.startswith(("http://", "https://")):
            parts = urlsplit(text)
            text = (parts.hostname or "").removeprefix("www.") + (parts.path if len(parts.path) > 1 else "")
        return text if len(text) <= TARGET_CHARS else text[: TARGET_CHARS - 1].rstrip() + "\u2026"
    return ""


def output(tool: str, for_model: str) -> str:
    """The result as the owner may read it, or nothing for a step that has none to show."""
    if tool not in _SHOWN:
        return ""
    # Lines in square brackets are VOID's notes to the model.
    text = re.sub(r"^\[VOID:.*?\]\s*$", "", for_model, flags=re.MULTILINE | re.DOTALL).strip()
    if looks_like_secret(text):
        return ""
    return text if len(text) <= OUTPUT_CHARS else text[:OUTPUT_CHARS].rstrip() + "\n\u2026"


# Looking, remembering and private messages are not steps worth repeating.
_NOT_A_STEP = {
    "check_notifications",
    "list_memories",
    "list_windows",
    "recall_memory",
    "remember",
    "remember_routine",
    "screen_read",
    "screen_see",
    "take_screenshot",
}


def worked(tool: str, args: dict[str, Any], summary: str) -> str:
    """One line about a step that worked, for the next time the same task comes up. Empty when it says nothing."""
    if tool in _NOT_A_STEP:
        return ""
    on = target(tool, args)
    said = " ".join(summary.split())[:90]
    if tool == "screen_click_at" and said.startswith("Clicked the control"):
        return ""  # A place on an old screenshot says nothing later.
    return f"{tool} {on!r}: {said}" if on else f"{tool}: {said}"


def started(call_id: str, tool: str, args: dict[str, Any], label: str | None = None) -> ToolStarted:
    from void.runtime.toolbox import LABELS

    return ToolStarted(call_id, tool, label or LABELS.get(tool, tool), target(tool, args))


def finished(call_id: str, tool: str, result: ToolResult) -> ToolFinished:
    """The picture for the model stays out of the event log."""
    detail = {k: v for k, v in (result.detail or {}).items() if k != "image_b64"}
    shown = output(tool, result.for_model)
    if shown:
        detail["output"] = shown
    return ToolFinished(call_id, tool, result.summary, result.verified, detail)
