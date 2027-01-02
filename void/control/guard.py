"""Stop chat commands from deleting or rewriting VOID's own database and program files."""

from __future__ import annotations

import os
import re
from pathlib import Path

_DESTROY = re.compile(
    r"\b(remove-item|rmdir|\brd\b|\bdel\b|erase|\brm\b|ri\b|format-volume|clear-disk|"
    r"drop\s+(database|schema|table)|truncate(\s+table)?|delete\s+from|"
    r"shutil\.rmtree|os\.remove|os\.unlink|\.unlink\(|"
    r"docker\s+(rm|rmi|volume\s+rm|compose\s+down)|dropdb|pg_drop)\b",
    re.I,
)
_SCHEMA = re.compile(
    r"\b(drop\s+database|drop\s+schema|alter\s+system|drop\s+owned)\b",
    re.I,
)
# The updater replaces the program, so only the buttons in the window start it (void/updates.py).
_UPDATER = re.compile(r"\\void\\update\b|\bvoid-setup-\d|\bvoid_update_page\b", re.I)
_SECRET = re.compile(r"\b(db-password|void\.secrets|void_db_password)\b", re.I)


def _protected_roots() -> list[Path]:
    data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VOID"
    repo = Path(__file__).resolve().parents[2]
    return [data, repo]


def _mentions_protected(text: str) -> bool:
    lowered = text.casefold().replace("/", "\\")
    markers = [
        "appdata\\local\\void",
        "localappdata\\void",
        "$env:localappdata\\void",
        "\\void\\migrations",
        "void-postgres",
        "void_postgres",
    ]
    for root in _protected_roots():
        markers.append(str(root).casefold().replace("/", "\\"))
    return any(marker and marker in lowered for marker in markers)


def refuse_if_unsafe(text: str) -> None:
    """Raise Peripheral-style refusal text via ValueError if the command targets VOID itself."""
    body = text or ""
    if _SECRET.search(body):
        raise ValueError("that command would read VOID's own secrets, so it was not run")
    if _UPDATER.search(body.replace("/", "\\")) or (
        "update.ps1" in body.casefold() and _mentions_protected(body)
    ):
        raise ValueError("VOID is updated with the buttons in its window, not by a command")
    if _SCHEMA.search(body):
        raise ValueError("VOID cannot delete or rewrite its own database")
    if _mentions_protected(body) and _DESTROY.search(body):
        raise ValueError(
            "VOID cannot delete or rewrite its own database or program files. "
            "That needs a separate admin confirmation."
        )
    if _mentions_protected(body) and re.search(
        r"\b(set-content|add-content|out-file|move-item|rename-item|ni\b|new-item|"
        r"open\([^)]*['\"]w|write_text|write_bytes)\b",
        body,
        re.I,
    ):
        raise ValueError(
            "VOID cannot rewrite its own database or program files from a chat command. "
            "That needs a separate admin confirmation."
        )
