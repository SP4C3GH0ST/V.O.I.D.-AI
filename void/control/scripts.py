"""Run owner-created scripts from the VOID workspace and return their output."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ALLOWED = frozenset({".py"})
TIMEOUT_S = 20
OUT_CHARS = 8_000


class ScriptError(RuntimeError):
    """Safe to show to the owner."""


def run_file(workspace: Path, path: Path, *, timeout_s: float = TIMEOUT_S) -> dict[str, str | int | bool]:
    """Execute a workspace script. Returns exit code, stdout, stderr (truncated)."""
    target = path.resolve()
    root = workspace.resolve()
    try:
        target.relative_to(root)
    except ValueError as e:
        raise ScriptError("only files in the VOID workspace can be run") from e
    if not target.is_file():
        raise ScriptError(f"{target.name} was not found")
    suffix = target.suffix.lower()
    if suffix not in ALLOWED:
        raise ScriptError(f"{suffix or 'this file'} cannot be run yet — use a .py script")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    try:
        done = subprocess.run(  # noqa: S603
            [sys.executable, str(target)],
            cwd=str(target.parent),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or "") if isinstance(e.stdout, str) else ""
        err = (e.stderr or "") if isinstance(e.stderr, str) else f"timed out after {timeout_s:.0f}s"
        return {
            "ok": False,
            "code": 124,
            "stdout": out[:OUT_CHARS],
            "stderr": err[:OUT_CHARS],
            "name": target.name,
        }
    except OSError as e:
        raise ScriptError(f"could not start the script: {e}") from e
    return {
        "ok": done.returncode == 0,
        "code": int(done.returncode),
        "stdout": (done.stdout or "")[:OUT_CHARS],
        "stderr": (done.stderr or "")[:OUT_CHARS],
        "name": target.name,
    }
