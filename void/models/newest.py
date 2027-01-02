"""Models that came out after the ones V.O.I.D. was tried with, for a PC like this one.

`scripts/new-models.ps1` does the looking, because the setup program needs it too, before there is any Python. Here it
is asked at most once a day, and only when the owner opens the list of models.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from void.models import table
from void.models.pc import Pc
from void.models.shelf import LIBRARY
from void.version import VERSION

log = logging.getLogger("void.models")

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "new-models.ps1"
DAY_S = 24 * 3600.0
WAIT_S = 90.0
UNREACHABLE = "The library of Ollama could not be read, so newer models are not listed."
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,60}:[a-z0-9._-]{1,40}")


@dataclass(frozen=True)
class New:
    id: str
    name: str
    gb: float
    why: str
    licence: str
    about: str
    page: str


@dataclass(frozen=True)
class Newest:
    at: float = 0.0
    """When it was looked up. 0: not yet."""
    models: tuple[New, ...] = ()
    error: str = ""


def _ask(pc: Pc) -> tuple[New, ...]:
    """Raises OSError or ValueError when the library cannot be reached or read."""
    shell = (
        Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    with tempfile.TemporaryDirectory(prefix="void-new-models-") as folder:
        known, out = Path(folder, "models.tsv"), Path(folder, "new.tsv")
        lines = ["\t".join(row) for row in (table.COLUMNS, *table.rows())]
        known.write_text("\n".join(lines), encoding="utf-8")
        command = [
            str(shell),
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "RemoteSigned",
            "-File",
            str(SCRIPT),
        ]
        command += ["-Table", str(known), "-Out", str(out)]
        command += ["-Card", str(round(pc.card_gb)), "-Memory", str(round(pc.memory_gb))]
        if library := os.environ.get("VOID_MODEL_LIBRARY"):
            command += ["-Library", library]
        try:
            ran = subprocess.run(  # noqa: S603
                command, capture_output=True, text=True, errors="replace", timeout=WAIT_S, check=False,
                stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )  # fmt: skip
        except subprocess.TimeoutExpired as e:
            raise OSError("the library did not answer in time") from e
        if ran.returncode != 0 or not out.is_file():
            raise OSError((ran.stderr.strip() or "no answer")[-300:])
        with out.open(encoding="ascii", errors="replace", newline="") as text:
            rows = list(csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE))
    return tuple(
        New(
            id=r["id"], name=r["name"], gb=float(r["gb"]), why=r["why"], licence=r["terms"], about=r["about"],
            page=LIBRARY + r["id"].partition(":")[0],
        )
        for r in rows
        if _NAME.fullmatch(r["id"])
    )  # fmt: skip


def _kept(cache: Path, mark: list[object]) -> Newest:
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data["for"] != mark:
            return Newest()
        return Newest(float(data["at"]), tuple(New(**m) for m in data["models"]))
    except (OSError, ValueError, KeyError, TypeError):
        return Newest()


def newest(
    cache: Path, pc: Pc, now: Callable[[], float] = time.time, ask: Callable[[Pc], tuple[New, ...]] = _ask
) -> Newest:
    """What is new for this PC. Without the internet the last answer stays, with a word about it."""
    if os.name != "nt" or os.environ.get("VOID_MODEL_LIBRARY") == "off":
        return Newest()
    # Another card or another V.O.I.D. means another answer.
    mark: list[object] = [VERSION, round(pc.card_gb), round(pc.memory_gb)]
    kept = _kept(cache, mark)
    if 0 <= now() - kept.at < DAY_S:
        return kept
    try:
        found = Newest(now(), ask(pc))
    except (OSError, ValueError, KeyError) as e:
        log.info("newer models could not be looked up: %s", e)
        return Newest(kept.at, kept.models, UNREACHABLE)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        kept_as = {"for": mark, "at": found.at, "models": [asdict(m) for m in found.models]}
        cache.write_text(json.dumps(kept_as), encoding="utf-8")
    except OSError as e:
        log.info("the list of newer models could not be kept: %s", e)
    return found
