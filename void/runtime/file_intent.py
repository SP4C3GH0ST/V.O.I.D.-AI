"""Detect when the owner asked for a real file, and build a safe default if the model stalls."""

from __future__ import annotations

import re
from typing import Any

_CREATE = re.compile(
    r"\b(create|make|generate|write|build|prepare|draft|produce|put together)\b",
    re.IGNORECASE,
)
_SHEET = re.compile(r"\b(spreadsheet|excel|\.xlsx|workbook|\bsheets?\b)", re.IGNORECASE)
_DOC = re.compile(r"\b(word\s+docs?|documents?|\.docx)\b", re.IGNORECASE)
_NOTE = re.compile(r"\b(notes?|notepad|\.txt|plain\s+text)\b", re.IGNORECASE)
# "16 rows and 5 columns" / "5 columns into 5 rows" / "5x5"
_ROWS_COLS = re.compile(
    r"(?P<rows>\d+)\s*rows?\s*(?:and|by|x|,|/|into)?\s*(?P<cols>\d+)\s*(?:columns?|cols?)?",
    re.IGNORECASE,
)
_COLS_ROWS = re.compile(
    r"(?P<cols>\d+)\s*(?:columns?|cols?)\s*(?:and|by|x|,|/|into)?\s*(?P<rows>\d+)\s*rows?",
    re.IGNORECASE,
)
_BARE = re.compile(r"(?P<a>\d+)\s*[xby/]\s*(?P<b>\d+)", re.IGNORECASE)
_FILE_TOOLS = frozenset({"create_spreadsheet", "create_document", "create_note"})


def requested_file_tool(owner_text: str) -> str | None:
    """Which create_* tool the owner's words require this turn, if any."""
    if not _CREATE.search(owner_text):
        return None
    if _SHEET.search(owner_text):
        return "create_spreadsheet"
    if _DOC.search(owner_text):
        return "create_document"
    if _NOTE.search(owner_text):
        return "create_note"
    return None


def sheet_shape(owner_text: str) -> tuple[int, int]:
    """(rows including header, cols). Defaults to 6x5 when unspecified."""
    if m := _ROWS_COLS.search(owner_text):
        rows, cols = int(m.group("rows")), int(m.group("cols"))
    elif m := _COLS_ROWS.search(owner_text):
        rows, cols = int(m.group("rows")), int(m.group("cols"))
    elif m := _BARE.search(owner_text):
        a, b = int(m.group("a")), int(m.group("b"))
        rows, cols = (a, b) if a >= b else (b, a)
    else:
        rows, cols = 6, 5
    return max(2, min(rows, 80)), max(1, min(cols, 20))


def default_spreadsheet_args(owner_text: str) -> dict[str, Any]:
    """A filled sheet so the chat always gets a real artifact when the model refuses to call the tool."""
    rows_n, cols = sheet_shape(owner_text)
    data_rows = max(1, rows_n - 1)
    headers = [f"Column {i}" for i in range(1, cols + 1)]
    if cols >= 5:
        headers = ["Project", "Location", "Capacity MW", "Annual MU", "Status"][:cols]
        while len(headers) < cols:
            headers.append(f"Column {len(headers) + 1}")
    samples = [
        ["Jalaun Solar", "Jalaun", "50", "85", "Operational"],
        ["Mirzapur Solar", "Dadar Kalan", "75", "190", "Operational"],
        ["Sonbhadra Captive", "Sonbhadra", "20", "40", "Under construction"],
        ["Lucknow Rooftop", "Lucknow", "5", "10", "Planned"],
        ["Hathras Storage", "Hathras", "500 MWh", "—", "Commissioned"],
    ]
    body: list[list[str]] = []
    for i in range(data_rows):
        if i < len(samples):
            row = (samples[i] + [""] * cols)[:cols]
        else:
            row = [f"Item {i + 1}"] + [str((i + 1) * (j + 1)) for j in range(cols - 1)]
        body.append(row)
    return {
        "filename": "UP solar overview",
        "headers": headers,
        "rows": body,
    }


def default_document_args(owner_text: str) -> dict[str, Any]:
    return {
        "filename": "Note",
        "title": "Note",
        "body": f"Prepared for your request:\n\n{owner_text.strip()[:2_000]}",
    }


def default_note_args(owner_text: str) -> dict[str, Any]:
    return {"filename": "note", "text": owner_text.strip()[:8_000] or "Note"}


def default_args(tool: str, owner_text: str) -> dict[str, Any]:
    if tool == "create_spreadsheet":
        return default_spreadsheet_args(owner_text)
    if tool == "create_document":
        return default_document_args(owner_text)
    return default_note_args(owner_text)


def is_file_tool(name: str) -> bool:
    return name in _FILE_TOOLS


# Common Whisper slips in VOID's voice chat.
_ASR_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bin the channel\b", re.I), "in the chat"),
    (re.compile(r"\bhere in the channel\b", re.I), "here in the chat"),
    (re.compile(r"\bchat column\b", re.I), "chat"),
    (re.compile(r"\bthe chat column\b", re.I), "the chat"),
    (re.compile(r"\bin chat column\b", re.I), "in the chat"),
    (re.compile(r"\bvoid created\b", re.I), "VOID, create"),
    (re.compile(r"\bhey void created\b", re.I), "Hey VOID, create"),
)


def correct_asr(text: str) -> str:
    """Fix frequent mishearings before the text reaches the model."""
    fixed = text
    for pattern, repl in _ASR_FIXES:
        fixed = pattern.sub(repl, fixed)
    return fixed
