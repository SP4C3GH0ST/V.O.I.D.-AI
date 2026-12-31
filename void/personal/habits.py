"""What V.O.I.D. learns from use on this PC: which window the owner prefers, which way of searching works in an
app, and which tasks come back. Kept beside the personal profile, never in the product and never in the push.

It is a small cache, not a log: no message text beyond one short sample per repeated task.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

from void.memory import looks_like_secret
from void.personal.profile import personal_dir

log = logging.getLogger("void.habits")

SAME_ANSWERS = 3
"""After this many equal answers in a row the question is not asked again."""
REPEATS = 3
"""How often a task must come back before a personal script for it is worth writing."""
MAX_TASKS = 200
_LOCK = threading.Lock()
_EMPTY: dict[str, Any] = {"windows": {}, "routes": {}, "tasks": {}, "told": {}}


def _path() -> Path:
    return personal_dir() / "habits.json"


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    kept = data if isinstance(data, dict) else {}
    return {k: dict(v) if isinstance(v := kept.get(k), dict) else {} for k in _EMPTY}


def _save(data: dict[str, Any]) -> None:
    path = _path()
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        log.warning("could not keep a habit: %s", e)


def preferred_window(app: str) -> str | None:
    """ "here" or "new" once the owner has settled on one for this app or site."""
    with _LOCK:
        entry = _load()["windows"].get(app.casefold()) or {}
    if entry.get("always"):
        return str(entry["always"])
    return str(entry["last"]) if int(entry.get("times") or 0) >= SAME_ANSWERS else None


def note_window(app: str, place: str, *, always: bool = False) -> None:
    with _LOCK:
        data = _load()
        entry = dict(data["windows"].get(app.casefold()) or {})
        entry["times"] = int(entry.get("times") or 0) + 1 if entry.get("last") == place else 1
        entry["last"] = place
        if always:
            entry["always"] = place
        elif entry.get("always") not in (None, place):
            entry.pop("always")
        data["windows"][app.casefold()] = entry
        _save(data)


def forget_window(app: str) -> None:
    with _LOCK:
        data = _load()
        if data["windows"].pop(app.casefold(), None) is not None:
            _save(data)


def route_for(app: str) -> str | None:
    """The way of searching that last worked in this app."""
    with _LOCK:
        route = _load()["routes"].get(app.casefold())
    return str(route) if route else None


def note_route(app: str, route: str) -> None:
    with _LOCK:
        data = _load()
        if data["routes"].get(app.casefold()) != route:
            data["routes"][app.casefold()] = route
            _save(data)


def first_time_told(what: str) -> bool:
    """True once for each piece of news, also across restarts."""
    with _LOCK:
        data = _load()
        if data["told"].get("last") == what:
            return False
        data["told"] = {"last": what}
        _save(data)
    return True


_NOISE = re.compile(
    r"\b(?:please|sir|void|hey|ok|okay|can|could|would|you|the|a|an|my|me|for|now|just|and|then|to|it|is|of|in|on|"
    r"at|with|that|this|again|also)\b|[^a-z0-9 ]+",
    re.IGNORECASE,
)


def _key(asked: str) -> str:
    words = _NOISE.sub(" ", asked.casefold()).split()
    return " ".join(sorted(set(words)))[:160]


MAX_STEPS = 10


def note_task(asked: str, steps: list[str] | None = None) -> int:
    """Count a finished PC task and keep the steps that worked. Returns how many times it has come up."""
    key = _key(asked)
    if len(key) < 6 or looks_like_secret(asked):
        return 0
    with _LOCK:
        data = _load()
        tasks = data["tasks"]
        entry = dict(tasks.get(key) or {})
        entry["times"] = int(entry.get("times") or 0) + 1
        entry["at"] = int(time.time())
        entry.setdefault("sample", " ".join(asked.split())[:120])
        kept = [" ".join(s.split())[:160] for s in steps or [] if s.strip() and not looks_like_secret(s)]
        if kept:
            entry["steps"] = kept[:MAX_STEPS]
        tasks[key] = entry
        if len(tasks) > MAX_TASKS:
            oldest = sorted(tasks, key=lambda k: int(tasks[k].get("at") or 0))[: len(tasks) - MAX_TASKS]
            for stale in oldest:
                del tasks[stale]
        _save(data)
        return int(entry["times"])


def steps_for(asked: str) -> list[str]:
    """What worked the last time this was asked, in order."""
    with _LOCK:
        return [str(s) for s in (_load()["tasks"].get(_key(asked)) or {}).get("steps") or []]


def times_done(asked: str) -> int:
    with _LOCK:
        return int((_load()["tasks"].get(_key(asked)) or {}).get("times") or 0)


def is_repeated(asked: str) -> bool:
    """True when this task has already been done often enough that a script for it saves work."""
    return times_done(asked) >= REPEATS
