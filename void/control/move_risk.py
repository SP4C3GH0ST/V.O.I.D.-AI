"""Judge whether a file or folder can be moved safely on this PC.

Read-only. Paths are discovered on the machine VOID is running on, so the same
rules work on another PC. The report names risk, whether something is in use,
and whether the path is critical to Windows, an app, or VOID itself.
"""

from __future__ import annotations

import ctypes
import os
import re
from pathlib import Path
from typing import Any

import psutil

from void.control.storage import void_roots

_ASK = re.compile(
    r"\b(safe to (move|copy|migrate|relocate)|"
    r"(move|migrate|relocate|copy)\b.{0,60}\b(file|folder|directory|database|path|to)\b|"
    r"(move|migrate|relocate)\b.{0,40}\b(from|to)\b|"
    r"can you (move|migrate|relocate))\b",
    re.I,
)
_PATH = re.compile(r"([A-Za-z]:\\[^\"'\n]+|\\\\[^\"'\n]+)")
_MAX_LOCK_SAMPLES = 12


def owner_wants_move_risk(text: str) -> bool:
    return bool(_ASK.search(text or ""))


def _norm(path: Path) -> Path:
    try:
        return path.expanduser().resolve()
    except OSError:
        return path.expanduser()


def _under(path: Path, root: Path) -> bool:
    try:
        resolved = _norm(path)
        base = _norm(root)
        return resolved == base or base in resolved.parents
    except (OSError, ValueError):
        return False


def _windows_roots() -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    windir = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
    if windir:
        out.append(("Windows", Path(windir)))
    for key, label in (
        ("ProgramFiles", "Program Files"),
        ("ProgramFiles(x86)", "Program Files (x86)"),
        ("ProgramData", "ProgramData"),
    ):
        raw = os.environ.get(key)
        if raw:
            out.append((label, Path(raw)))
    return out


def _void_roles(path: Path) -> list[str]:
    roles: list[str] = []
    roots = void_roots()
    labels = {
        "install": "VOID program files",
        "data": "VOID local data and database support files",
        "workspace": "VOID workspace",
        "models": "local model files VOID uses",
    }
    for key, label in labels.items():
        root = roots.get(key)
        if root and _under(path, root):
            roles.append(label)
    home_ws = Path.home() / "Downloads" / "VOID"
    if home_ws.exists() and _under(path, home_ws):
        roles.append("VOID owner workspace")
    return roles


def _system_role(path: Path) -> str | None:
    for label, root in _windows_roots():
        if root.exists() and _under(path, root):
            return label
    return None


def _app_role(path: Path) -> str | None:
    parts = [p.casefold() for p in _norm(path).parts]
    for marker in ("appdata",):
        if marker in parts:
            idx = parts.index(marker)
            # .../AppData/Local|Roaming/<App>/...
            if idx + 2 < len(parts):
                return parts[idx + 2]
    return None


def _locked(path: Path) -> bool:
    if os.name != "nt" or not path.is_file():
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    invalid = ctypes.c_void_p(-1).value
    if handle is None or handle == invalid:
        return ctypes.get_last_error() in {32, 33}  # sharing / lock violation
    kernel32.CloseHandle(handle)
    return False


def _holders(path: Path) -> list[str]:
    found: list[str] = []
    target = _norm(path)
    scanned = 0
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        scanned += 1
        if scanned > 400:
            break
        name = str(proc.info.get("name") or "process")
        exe = proc.info.get("exe")
        try:
            if exe:
                exe_path = _norm(Path(exe))
                if target.is_file() and exe_path == target:
                    found.append(f"{name} is running this program")
                elif target.is_dir() and _under(exe_path, target):
                    found.append(f"{name} is running from this folder")
        except (OSError, ValueError):
            pass
        if len(found) >= 8:
            break
    # Unique, stable order.
    out: list[str] = []
    for item in found:
        if item not in out:
            out.append(item)
    return out


def _lock_samples(path: Path) -> list[str]:
    locked: list[str] = []
    if path.is_file():
        if _locked(path):
            locked.append(str(path))
        return locked
    if not path.is_dir():
        return locked
    seen = 0
    try:
        for child in path.rglob("*"):
            if not child.is_file():
                continue
            seen += 1
            if _locked(child):
                locked.append(str(child))
            if seen >= _MAX_LOCK_SAMPLES or len(locked) >= 4:
                break
    except OSError:
        pass
    return locked


def resolve_asked_path(raw: str, owner_text: str) -> Path:
    text = (raw or "").strip().strip('"')
    if not text:
        match = _PATH.search(owner_text or "")
        if match:
            text = match.group(1).strip().rstrip("\\/")
    low = (text or owner_text or "").casefold()
    roots = void_roots()
    if re.search(r"\bvoid\b", low) and re.search(r"\b(database|docker|data|install|program)\b", low):
        if "database" in low or "docker" in low or "data" in low:
            return roots["data"]
        return roots["install"]
    if not text:
        raise FileNotFoundError("name the file or folder to check")
    path = Path(text)
    if not path.is_absolute():
        for base in (Path.home(), roots["workspace"], roots["install"], Path.cwd()):
            cand = base / text
            if cand.exists():
                return _norm(cand)
        path = Path.home() / text
    return _norm(path)


def assess(path: Path, *, destination: str = "") -> dict[str, Any]:
    """Return a risk report for moving `path`. Does not move anything."""
    target = _norm(path)
    reasons: list[str] = []
    score = 5
    exists = target.exists()
    if not exists:
        return {
            "path": str(target),
            "exists": False,
            "risk": "unknown",
            "score": 0,
            "safe_to_move": False,
            "reasons": ["that path was not found on this PC"],
            "in_use": False,
            "holders": [],
            "critical_to": [],
        }

    kind = "folder" if target.is_dir() else "file"
    void_roles = _void_roles(target)
    system = _system_role(target)
    app = _app_role(target)
    holders = _holders(target)
    locked = _lock_samples(target)
    critical: list[str] = []

    if void_roles:
        critical.extend(void_roles)
        score = max(score, 92)
        reasons.append("this path belongs to VOID itself")
        if any("database" in role or "data" in role or "program" in role for role in void_roles):
            reasons.append("VOID is using this store or program while it runs")
    if system:
        critical.append(system)
        score = max(score, 88)
        reasons.append(f"this path is inside {system}, which this PC or an installed app needs")
    if app and app not in {"void", "temp", "tmp"}:
        critical.append(f"app data for {app}")
        score = max(score, 55)
        reasons.append(f"this looks like stored data for {app}")
    if holders:
        score = max(score, 80)
        reasons.append("a running program is using this path")
    if locked:
        score = max(score, 78)
        reasons.append("Windows reports the file is in use")
    if target.suffix.casefold() in {".exe", ".dll", ".sys", ".msi"} and (system or holders):
        score = max(score, 85)
        reasons.append("this is a program or system file")

    dest_note = ""
    if destination.strip():
        dest = Path(destination.strip().strip('"'))
        if not dest.is_absolute():
            dest = Path.home() / dest
        dest_note = str(dest)
        if dest.exists():
            score = max(score, 40)
            reasons.append("the destination already exists")
        drive = dest.drive or target.drive
        if drive:
            try:
                usage = psutil.disk_usage(drive + "\\")
                size = target.stat().st_size if target.is_file() else 0
                if size and usage.free < size:
                    score = max(score, 70)
                    reasons.append("the destination drive does not have enough free space")
            except OSError:
                reasons.append("free space on the destination could not be read")

    if score >= 85:
        risk = "critical"
    elif score >= 70:
        risk = "high"
    elif score >= 40:
        risk = "medium"
    else:
        risk = "low"
        if not reasons:
            reasons.append("no running program or critical role was found for this path")

    safe = risk == "low" and not holders and not locked and not critical
    return {
        "path": str(target),
        "exists": True,
        "kind": kind,
        "risk": risk,
        "score": score,
        "safe_to_move": safe,
        "reasons": reasons,
        "in_use": bool(holders or locked),
        "holders": holders,
        "locked_samples": locked,
        "critical_to": critical,
        "destination": dest_note,
    }


def report(data: dict[str, Any]) -> str:
    lines = [
        f"Path: {data.get('path')}",
        f"Risk: {data.get('risk')} ({data.get('score')}/100)",
        f"Safe to move: {'yes' if data.get('safe_to_move') else 'no'}",
        f"In use: {'yes' if data.get('in_use') else 'no'}",
    ]
    critical = data.get("critical_to") or []
    if critical:
        lines.append("Critical to: " + ", ".join(str(x) for x in critical))
    for reason in data.get("reasons") or []:
        lines.append(f"- {reason}")
    for holder in data.get("holders") or []:
        lines.append(f"- {holder}")
    if data.get("destination"):
        lines.append(f"Destination checked: {data['destination']}")
    lines.append("This check did not move anything. Quote this risk; do not invent a safer answer.")
    return "\n".join(lines)
