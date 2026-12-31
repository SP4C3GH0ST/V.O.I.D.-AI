"""Which model the owner picked for which work. Theirs alone: kept in their personal folder, never in the program."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from void.models.shelf import ROLES
from void.personal.models import models_path

log = logging.getLogger("void.models")

PICTURES = ("picture", "video")
"""Chosen from the picture and video models, not from Ollama's."""
AUTO = ""


def _path() -> Path:
    return models_path().with_name("choices.json")


def load_choices() -> dict[str, str]:
    """Work to model. Work that is not in it is left to V.O.I.D."""
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.warning("the picked models could not be read, so V.O.I.D. picks")
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if (k in ROLES or k in PICTURES) and isinstance(v, str) and v}


def save_choice(role: str, model: str) -> dict[str, str]:
    """`model` "" leaves this work to V.O.I.D. again."""
    if role not in ROLES and role not in PICTURES:
        raise ValueError(f"there is no work called {role!r}")
    now = load_choices()
    if model:
        now[role] = model
    else:
        now.pop(role, None)
    path = _path()
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(now, indent=2), encoding="utf-8")
    fresh.replace(path)
    return now
