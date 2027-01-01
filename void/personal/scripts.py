"""Owner-specific task scripts. VOID may write them; they cannot touch VOID, Windows, or the wider PC.

Two things hold that up. `scan` refuses what leads out of plain calculating, and each run has a process of its own
(script_runner.py) without V.O.I.D.'s secrets, which ends after TIMEOUT_S.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from void.personal.profile import personal_dir

MAX_SCRIPT_CHARS = 20_000
TIMEOUT_S = 15
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_RUNNER = Path(__file__).with_name("script_runner.py")
# Names beginning with "_", and those of frames and code objects, lead from any value to the whole of Python.
_INSIDES = re.compile(r"^(_.*|(gi|cr|ag|tb|co|func)_\w+|f_(back|builtins|code|globals|locals)|mro)$")
_BANNED = (
    "subprocess",
    "socket",
    "ctypes",
    "multiprocessing",
    "os.system",
    "os.popen",
    "eval(",
    "exec(",
    "__import__",
    "winreg",
    "pickle",
    "importlib",
    "requests",
    "httpx",
    "urllib",
    "shutil.rmtree",
    "pathlib.Path('/",
    "C:\\\\Windows",
    "AppData\\\\Local\\\\VOID",
)


class PersonalScriptError(ValueError):
    """Safe to show the owner."""


def scripts_dir() -> Path:
    folder = personal_dir() / "scripts"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def scan(source: str) -> None:
    text = source or ""
    if not text.strip():
        raise PersonalScriptError("the script is empty")
    if len(text) > MAX_SCRIPT_CHARS:
        raise PersonalScriptError("the script is too long")
    low = text.lower()
    for banned in _BANNED:
        if banned.lower() in low:
            raise PersonalScriptError(f"personal scripts cannot use {banned}")
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        raise PersonalScriptError(f"the script is not valid Python: {e.msg}") from e
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name not in {"json", "re", "math", "datetime", "statistics", "typing"}:
                    raise PersonalScriptError(f"personal scripts cannot import {name}")
        named = (
            node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
        )
        if named != "_" and _INSIDES.match(named):
            raise PersonalScriptError(f"personal scripts cannot use {named}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"open", "exec", "eval"}
        ):
            raise PersonalScriptError("personal scripts cannot open files or run dynamic code")


def save_script(name: str, source: str, *, purpose: str = "") -> dict[str, str]:
    key = (name or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not _NAME.match(key):
        raise PersonalScriptError("use a short script name of letters, numbers, and underscores")
    scan(source)
    path = scripts_dir() / f"{key}.py"
    path.write_text(source, encoding="utf-8")
    meta = {"name": key, "purpose": (purpose or "").strip()[:300], "path": str(path)}
    (scripts_dir() / f"{key}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def list_scripts() -> list[dict[str, str]]:
    rows = []
    for path in sorted(scripts_dir().glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("name"):
            rows.append(
                {
                    "name": str(data["name"]),
                    "purpose": str(data.get("purpose") or ""),
                }
            )
    return rows


def run_script(name: str) -> dict[str, Any]:
    key = (name or "").strip().lower()
    path = scripts_dir() / f"{key}.py"
    if not path.is_file():
        raise PersonalScriptError(f"no personal script named {key}")
    source = path.read_text(encoding="utf-8")
    scan(source)
    try:
        done = subprocess.run(  # noqa: S603
            [sys.executable, "-I", str(_RUNNER)],
            input=source,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=TIMEOUT_S,
            env={"SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "PYTHONUTF8": "1"},
            creationflags=_NO_WINDOW,
            check=False,
        )
        answer = json.loads(done.stdout)
    except subprocess.TimeoutExpired as e:
        raise PersonalScriptError(f"the script was stopped after {TIMEOUT_S} seconds") from e
    except (OSError, ValueError) as e:
        raise PersonalScriptError("the script could not be run") from e
    if "error" in answer:
        raise PersonalScriptError(f"the script failed: {answer['error']}")
    return {"ok": True, "name": key, "result": str(answer["result"])}
