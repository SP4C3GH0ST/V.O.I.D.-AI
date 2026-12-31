"""What V.O.I.D. found out about the models on this very PC: how fast each is, how well it does each kind of work,
and how long its drive takes. Kept in the owner's personal folder, never in the program, and worth nothing elsewhere.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from void.models.facts import Facts
from void.models.pc import Pc
from void.personal.models import models_path

log = logging.getLogger("void.models")

_LOCK = threading.Lock()
_MOST = 200
"""Models remembered. The ones measured longest ago go first."""


@dataclass(frozen=True)
class Measured:
    """One model after "Optimise"."""

    model: str
    at: str
    """The day it was measured."""
    for_pc: str
    """The PC and the file it was measured with. For another one it does not count."""
    load_s: float = 0.0
    reads: float = 0.0
    """Tokens a second of what it is given."""
    writes: float = 0.0
    """Tokens a second of what it answers."""
    window: int = 0
    """The conversation it runs best with. 0: the usual one."""
    options: Mapping[str, Any] = field(default_factory=dict)
    """The settings that were fastest here."""
    marks: Mapping[str, float] = field(default_factory=dict)
    """Kind of work to 0 (cannot) to 1 (all right)."""


def worth_showing(measured: Measured | None) -> dict[str, Any] | None:
    """For the Settings page."""
    if measured is None:
        return None
    marks = {k: round(v, 2) for k, v in measured.marks.items()}
    return {"at": measured.at, "load_s": measured.load_s, "writes": measured.writes, "marks": marks}


def signature(facts: Facts, pc: Pc) -> str:
    return f"{pc.card or 'no card'} {round(pc.card_gb)} GB, {round(pc.memory_gb)} GB, {facts.size}"


def _path() -> Path:
    return models_path().with_name("measured.json")


def _read() -> dict[str, Any]:
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.warning("what was measured could not be read, so it is measured anew")
        return {}
    return raw if isinstance(raw, dict) else {}


def _change(change: Callable[[dict[str, Any]], None]) -> None:
    with _LOCK:
        now = _read()
        change(now)
        path = _path()
        fresh = path.with_suffix(".tmp")
        fresh.write_text(json.dumps(now, indent=1), encoding="utf-8")
        fresh.replace(path)


def _part(raw: Mapping[str, Any], name: str) -> dict[str, Any]:
    found = raw.get(name)
    return found if isinstance(found, dict) else {}


def _measured(name: str, raw: object) -> Measured | None:
    try:
        return Measured(**{**raw, "model": name}) if isinstance(raw, dict) else None
    except TypeError:
        return None


def all_measured() -> dict[str, Measured]:
    rows = _part(_read(), "models").items()
    return {name: m for name, raw in rows if (m := _measured(name, raw)) is not None}


def keep(measured: Measured) -> None:
    def change(now: dict[str, Any]) -> None:
        rows = _part(now, "models")
        rows[measured.model] = {k: v for k, v in asdict(measured).items() if k != "model"}
        for old in sorted(rows, key=lambda n: str(rows[n].get("at")))[: max(0, len(rows) - _MOST)]:
            del rows[old]
        now["models"] = rows

    _change(change)


def forget(model: str) -> None:
    def change(now: dict[str, Any]) -> None:
        for part in ("models", "loads"):
            _part(now, part).pop(model, None)

    _change(change)


def counts(measured: Measured | None, size: int, pc: Pc) -> Measured | None:
    """`measured`, when it was taken on this PC with a model of this size."""
    return measured if measured and measured.for_pc == signature(Facts(measured.model, size), pc) else None


def valid(facts: Mapping[str, Facts | None], pc: Pc) -> dict[str, Measured]:
    """What was measured of the models that are here, on this PC and with these files."""
    found: dict[str, Measured] = {}
    for name, m in all_measured().items():
        known = facts.get(name)
        if known is not None and m.for_pc == signature(known, pc):
            found[name] = m
    return found


# How long a model takes to come from its drive


def drive_speed(drive: str) -> float:
    """Bytes a second that were really read from this drive. 0 when it was never seen."""
    speed = _part(_read(), "drives").get(drive.casefold(), 0)
    return float(speed) if isinstance(speed, int | float) else 0.0


def saw_drive(drive: str, size: int, seconds: float) -> None:
    """A large file was read from the drive itself.

    A drive that somebody else reads from too looks slower than it is, and never faster. So a faster reading counts at
    once, and a slower one only when it stays so.
    """
    if size < 200_000_000 or seconds <= 0.05:
        return
    speed = size / seconds

    def change(now: dict[str, Any]) -> None:
        rows = _part(now, "drives")
        old = rows.get(drive.casefold()) or speed
        new = 0.8 if speed > old else 0.2
        rows[drive.casefold()] = round(old * (1 - new) + speed * new)
        now["drives"] = rows

    _change(change)
