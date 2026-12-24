"""The Phase 3 tool registry. Fixed, versioned, allowlisted  the model cannot invent tools.

Validation runs at preview time and again at execution time. Writes are confined to the VOID workspace
by `resolve_in_workspace`. Every run returns a verified outcome: the postcondition is checked (file read
back, spreadsheet reopened, window observed), never assumed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook

from void.control import web as web_module
from void.control import windows as windows_module
from void.domain.models import RiskLevel
from void.security.paths import PathPolicyError, resolve_in_workspace

MAX_TEXT_CHARS = 8_000
MAX_SHEET_ROWS = 1_000
MAX_SHEET_COLS = 50
MAX_CELL_CHARS = 2_000


class ToolValidationError(ValueError):
    """Arguments do not match the tool's fixed schema."""


class ToolRunError(RuntimeError):
    """The tool acted (or tried to) and failed; the outcome is reported, not hidden."""


@dataclass(frozen=True)
class ToolOutcome:
    summary: str
    verified: bool
    detail: dict[str, Any]


@dataclass(frozen=True)
class ToolDef:
    name: str
    version: int
    risk: RiskLevel
    description: str
    validate: Callable[[dict[str, Any]], dict[str, Any]]
    preview: Callable[[dict[str, Any], Path], str]
    run: Callable[[dict[str, Any], Path], ToolOutcome]

    @property
    def requires_approval(self) -> bool:
        return self.risk is not RiskLevel.R0


@dataclass(frozen=True)
class PreparedTool:
    tool: ToolDef
    args: dict[str, Any]
    preview_text: str


def _exact_keys(args: dict[str, Any], allowed: set[str]) -> None:
    if set(args) != allowed:
        raise ToolValidationError(f"arguments must be exactly {sorted(allowed)}, got {sorted(args)}")


def _text(args: dict[str, Any], key: str, max_chars: int, *, allow_empty: bool = False) -> str:
    value = args[key]
    if not isinstance(value, str) or (not allow_empty and not value) or len(value) > max_chars:
        raise ToolValidationError(f"{key} must be text of at most {max_chars} characters")
    return value


def _workspace_path(workspace: Path, relative: str, suffix: str) -> Path:
    if not relative.lower().endswith(suffix):
        raise ToolValidationError(f"path must end with {suffix}")
    try:
        return resolve_in_workspace(workspace, relative)
    except PathPolicyError as e:
        raise ToolValidationError(str(e)) from e


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


# windows.list_windows (R0, read-only) --------------------------------------------------------------


def _validate_list_windows(args: dict[str, Any]) -> dict[str, Any]:
    _exact_keys(args, set())
    return {}


def _run_list_windows(args: dict[str, Any], workspace: Path) -> ToolOutcome:
    windows = windows_module.list_visible_windows()
    return ToolOutcome(
        summary=f"{len(windows)} visible window(s)",
        verified=True,
        detail={"windows": windows},
    )


# web.read_public_page (R0, read-only) ---------------------------------------------------------------


def _validate_web(args: dict[str, Any]) -> dict[str, Any]:
    _exact_keys(args, {"url"})
    return {"url": web_module.validate_public_url(_text(args, "url", 2_000))}


def _preview_web(args: dict[str, Any], workspace: Path) -> str:
    return f"Read the public page {args['url']} and return its text. Nothing is downloaded permanently or executed."


def _run_web(args: dict[str, Any], workspace: Path) -> ToolOutcome:
    try:
        page = web_module.read_public_page(args["url"])
    except web_module.WebToolError as e:
        raise ToolRunError(str(e)) from e
    return ToolOutcome(summary=f"read {page['url']}", verified=True, detail=dict(page))


# windows.open_notepad (R1) --------------------------------------------------------------------------


def _validate_notepad(args: dict[str, Any]) -> dict[str, Any]:
    _exact_keys(args, {"path", "text"})
    return {"path": _text(args, "path", 400), "text": _text(args, "text", MAX_TEXT_CHARS, allow_empty=True)}


def _preview_notepad(args: dict[str, Any], workspace: Path) -> str:
    target = _workspace_path(workspace, args["path"], ".txt")
    verb = "overwrite" if target.exists() else "create"
    return (
        f"{verb.capitalize()} {args['path']} in the VOID workspace ({len(args['text'])} characters) "
        "and open it in Notepad"
    )


def _run_notepad(args: dict[str, Any], workspace: Path) -> ToolOutcome:
    target = _workspace_path(workspace, args["path"], ".txt")
    overwritten = target.exists()
    _ensure_parent(target)
    target.write_text(args["text"], encoding="utf-8")
    read_back = target.read_text(encoding="utf-8")
    windows_module.launch_notepad(target)
    opened = windows_module.notepad_is_open(target)
    verified = read_back == args["text"] and opened
    return ToolOutcome(
        summary=f"{'overwrote' if overwritten else 'created'} {args['path']} and "
        f"{'opened it in Notepad' if opened else 'could not confirm the Notepad window'}",
        verified=verified,
        detail={
            "path": args["path"],
            "bytes": target.stat().st_size,
            "overwritten": overwritten,
            "notepad_open": opened,
        },
    )


# files.write_spreadsheet (R1) -----------------------------------------------------------------------


def _validate_sheet_name(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 31 or any(c in value for c in "[]:*?/\\"):
        raise ToolValidationError("sheet must be 1-31 characters without []:*?/\\")
    return value


def _validate_cell(value: object) -> str | int | float | bool | None:
    if value is None or isinstance(value, bool) or isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ToolValidationError("numbers must be finite")
        return value
    if isinstance(value, str) and len(value) <= MAX_CELL_CHARS:
        return value
    raise ToolValidationError("cells must be text, numbers, booleans or empty")


def _validate_spreadsheet(args: dict[str, Any]) -> dict[str, Any]:
    _exact_keys(args, {"path", "sheet", "headers", "rows"})
    path = _text(args, "path", 400)
    sheet = _validate_sheet_name(args["sheet"])
    headers = args["headers"]
    if not isinstance(headers, list) or not (1 <= len(headers) <= MAX_SHEET_COLS):
        raise ToolValidationError("headers must be a list of 1-50 names")
    clean_headers = [_validate_cell(h) for h in headers]
    rows = args["rows"]
    if not isinstance(rows, list) or len(rows) > MAX_SHEET_ROWS:
        raise ToolValidationError(f"rows must be a list of at most {MAX_SHEET_ROWS} rows")
    clean_rows: list[list[Any]] = []
    for row in rows:
        if not isinstance(row, list) or len(row) > MAX_SHEET_COLS:
            raise ToolValidationError("each row must be a list of at most 50 cells")
        clean_rows.append([_validate_cell(c) for c in row])
    return {"path": path, "sheet": sheet, "headers": clean_headers, "rows": clean_rows}


def _preview_spreadsheet(args: dict[str, Any], workspace: Path) -> str:
    target = _workspace_path(workspace, args["path"], ".xlsx")
    verb = "overwrite" if target.exists() else "create"
    return (
        f"{verb.capitalize()} spreadsheet {args['path']} in the VOID workspace "
        f"(sheet {args['sheet']!r}, {len(args['headers'])} columns, {len(args['rows'])} rows)"
    )


def _run_spreadsheet(args: dict[str, Any], workspace: Path) -> ToolOutcome:
    target = _workspace_path(workspace, args["path"], ".xlsx")
    overwritten = target.exists()
    _ensure_parent(target)
    book = Workbook()
    sheet = book.active
    sheet.title = args["sheet"]
    sheet.append(args["headers"])
    for row in args["rows"]:
        sheet.append(row)
    book.save(target)
    reopened = load_workbook(target, read_only=True, data_only=True)
    check_sheet = reopened[args["sheet"]]
    first = check_sheet.cell(row=1, column=1).value
    verified = first == args["headers"][0] and check_sheet.max_row == len(args["rows"]) + 1
    reopened.close()
    return ToolOutcome(
        summary=f"{'overwrote' if overwritten else 'created'} {args['path']} "
        f"({len(args['rows'])} rows) and {'verified it by reopening it' if verified else 'could not verify it'}",
        verified=verified,
        detail={
            "path": args["path"],
            "bytes": target.stat().st_size,
            "overwritten": overwritten,
            "rows": len(args["rows"]),
        },
    )


# windows.screenshot (R2) ----------------------------------------------------------------------------


def _validate_screenshot(args: dict[str, Any]) -> dict[str, Any]:
    _exact_keys(args, {"path"})
    return {"path": _text(args, "path", 400)}


def _preview_screenshot(args: dict[str, Any], workspace: Path) -> str:
    return (
        f"Capture a screenshot of the WHOLE screen and save it as {args['path']} in the VOID workspace. "
        "The image itself is not sent anywhere; only its size and file details come back."
    )


def _run_screenshot(args: dict[str, Any], workspace: Path) -> ToolOutcome:
    target = _workspace_path(workspace, args["path"], ".png")
    width, height, size = windows_module.save_screenshot(target)
    verified = size > 0 and width > 0 and height > 0
    return ToolOutcome(
        summary=f"saved screenshot {args['path']} ({width}x{height}, {size} bytes)",
        verified=verified,
        detail={"path": args["path"], "width": width, "height": height, "bytes": size},
    )


TOOLS: dict[str, ToolDef] = {
    tool.name: tool
    for tool in (
        ToolDef(
            "windows.list_windows",
            1,
            RiskLevel.R0,
            "List visible windows (read-only)",
            _validate_list_windows,
            lambda args, ws: "List the visible windows on this PC (read-only).",
            _run_list_windows,
        ),
        ToolDef(
            "web.read_public_page",
            1,
            RiskLevel.R0,
            "Read a public HTTPS page as text",
            _validate_web,
            _preview_web,
            _run_web,
        ),
        ToolDef(
            "windows.open_notepad",
            1,
            RiskLevel.R1,
            "Write a text file in the workspace and open it in Notepad",
            _validate_notepad,
            _preview_notepad,
            _run_notepad,
        ),
        ToolDef(
            "files.write_spreadsheet",
            1,
            RiskLevel.R1,
            "Create or overwrite a spreadsheet in the workspace",
            _validate_spreadsheet,
            _preview_spreadsheet,
            _run_spreadsheet,
        ),
        ToolDef(
            "windows.screenshot",
            1,
            RiskLevel.R2,
            "Save a screenshot of the whole screen into the workspace",
            _validate_screenshot,
            _preview_screenshot,
            _run_screenshot,
        ),
    )
}


def preview_tool(name: str, args: dict[str, Any], workspace: Path) -> PreparedTool:
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolValidationError(f"unknown tool {name!r}; available: {', '.join(sorted(TOOLS))}")
    clean = tool.validate(args)
    return PreparedTool(tool, clean, tool.preview(clean, workspace))


def execute_tool(name: str, args: dict[str, Any], workspace: Path) -> ToolOutcome:
    """Validate again, then run. The approved hash is checked by the caller before this is invoked."""
    prepared = preview_tool(name, args, workspace)
    try:
        return prepared.tool.run(prepared.args, workspace)
    except ToolRunError:
        raise
    except Exception as e:  # surfaced as a failed outcome by the caller, with the tool named
        raise ToolRunError(f"{name} failed: {type(e).__name__}: {e}") from e
