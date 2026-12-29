"""Measure folder disk use on this PC (VOID install, workspace, or owner-profile paths only)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any


def _human(n: int) -> str:
    for unit, div in (("TB", 1024**4), ("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
        if n >= div:
            return f"{n / div:.2f} {unit}"
    return f"{n} B"


def void_roots() -> dict[str, Path]:
    """Known VOID-related roots the owner usually means by 'VOID'."""
    install = Path(__file__).resolve().parents[2]  # .../VOID repo
    data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "VOID"
    workspace = data / "workspace"
    out = {"install": install, "data": data, "workspace": workspace}
    models = os.environ.get("OLLAMA_MODELS")
    out["models"] = Path(models) if models else data / "models"
    return out


def _allowed(path: Path) -> bool:
    """Only measure under VOID installs/data or the owner's profile."""
    try:
        resolved = path.resolve()
    except OSError:
        return False
    home = Path.home().resolve()
    allowed = [home, *void_roots().values()]
    for root in allowed:
        try:
            if not root:
                continue
            r = root.resolve()
            if resolved == r or r in resolved.parents or resolved in r.parents or resolved.is_relative_to(r):
                return True
        except (OSError, ValueError):
            continue
    return False


def measure(path: Path, *, max_files: int = 500_000) -> dict[str, Any]:
    """Walk `path` and sum file sizes. Skips common huge dependency dirs' nested noise still counted once."""
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist")
    if not path.is_dir():
        size = path.stat().st_size
        return {
            "path": str(path.resolve()),
            "bytes": size,
            "human": _human(size),
            "files": 1,
            "dirs": 0,
            "skipped": 0,
        }
    if not _allowed(path):
        raise PermissionError(f"path not allowed for size measurement: {path}")

    total = 0
    files = 0
    dirs = 0
    skipped = 0
    largest: list[tuple[int, str]] = []

    for root, _dirnames, filenames in os.walk(path, topdown=True, followlinks=False):
        dirs += 1
        # Still count node_modules/.venv size (they matter for VOID footprint) — do not prune.
        for name in filenames:
            if files >= max_files:
                skipped += 1
                continue
            fp = Path(root) / name
            try:
                size = fp.stat().st_size
            except OSError:
                skipped += 1
                continue
            total += size
            files += 1
            largest.append((size, str(fp)))
            if len(largest) > 40:
                largest.sort(reverse=True)
                largest = largest[:20]

    largest.sort(reverse=True)
    top = [{"path": p, "bytes": s, "human": _human(s)} for s, p in largest[:12]]
    return {
        "path": str(path.resolve()),
        "bytes": total,
        "human": _human(total),
        "files": files,
        "dirs": dirs,
        "skipped": skipped,
        "largest": top,
    }


def resolve_target(wanted: str, workspace: Path) -> Path:
    """Map owner words / relative path to a measurable directory."""
    raw = (wanted or "").strip().strip('"')
    low = raw.casefold()
    roots = void_roots()
    if not raw or low in {
        "void",
        "v.o.i.d.",
        "v.o.i.d",
        "entirety of void",
        "the void",
        "void folder",
        "void directory",
    }:
        # Whole product = install + LocalAppData data (dedupe if nested).
        return roots["install"]
    if low in {"void data", "void appdata", "local void"}:
        return roots["data"]
    if low in {"workspace", "void workspace"}:
        return roots["workspace"] if roots["workspace"].is_dir() else workspace
    if low in {"models", "ollama models"}:
        return roots["models"] if roots["models"] else roots["data"]
    path = Path(raw)
    if not path.is_absolute():
        # Prefer workspace-relative, then install-relative.
        for base in (workspace, roots["install"], Path.home()):
            cand = (base / raw).resolve()
            if cand.exists():
                return cand
        path = (workspace / raw).resolve()
    else:
        path = path.resolve()
    return path


def void_total() -> dict[str, Any]:
    """Install + data roots, summed, with a per-root breakdown."""
    roots = void_roots()
    parts: list[dict[str, Any]] = []
    seen: set[str] = set()
    total = 0
    for key in ("install", "data"):
        path = roots[key]
        if not path.is_dir():
            continue
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        # Skip data if it lives inside install (unusual).
        if key == "data":
            try:
                if path.resolve().is_relative_to(roots["install"].resolve()):
                    continue
            except (OSError, ValueError):
                pass
        seen.add(resolved)
        part = measure(path)
        part["role"] = key
        parts.append(part)
        total += int(part["bytes"])
    return {
        "path": "VOID (install + LocalAppData data)",
        "bytes": total,
        "human": _human(total),
        "parts": parts,
        "files": sum(int(p.get("files") or 0) for p in parts),
        "dirs": sum(int(p.get("dirs") or 0) for p in parts),
        "largest": sorted(
            (item for p in parts for item in (p.get("largest") or [])),
            key=lambda x: int(x.get("bytes") or 0),
            reverse=True,
        )[:12],
    }


_VOID_WORDS = re.compile(r"\b(void|v\.?o\.?i\.?d\.?)\b", re.IGNORECASE)
_SIZE_WORDS = re.compile(
    r"\b(how much space|disk\s*(space|footprint|usage)|folder size|taking up|how big|footprint|"
    r"size of|space is|space does|occupies|occupying)\b",
    re.IGNORECASE,
)
_SIZE_FOLLOWUP = re.compile(
    r"\b(find it|measure it|check (it|that)|look it up|get (me )?the (size|number)|do it|go ahead)\b",
    re.IGNORECASE,
)


def owner_wants_size(text: str, history: list[Any] | None = None) -> bool:
    if _SIZE_WORDS.search(text) or (
        _VOID_WORDS.search(text) and re.search(r"\b(space|size|big|taking)\b", text, re.I)
    ):
        return True
    if not _SIZE_FOLLOWUP.search(text or ""):
        return False
    blob = "\n".join(
        str(m.get("content") or "") for m in (history or [])[-8:] if isinstance(m, dict)
    ).casefold()
    return bool(
        "space" in blob
        or "footprint" in blob
        or "folder size" in blob
        or ("void" in blob and "size" in blob)
        or "taking" in blob
    )
