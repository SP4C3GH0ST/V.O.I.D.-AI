"""`python -m void.models`: which models suit this PC, for the installer and the doctor. One line each, as JSON."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from void.models.pc import Pc, this_pc
from void.models.shelf import ROLES, advice, book

NEEDED = ("chat",)
"""Without a model for this V.O.I.D. cannot answer. The others make it better."""
SPARE = ("light",)
"""Good to have: the model for talking does this too, only not as well."""


def wanted(pc: Pc, installed: set[str]) -> list[dict[str, object]]:
    work: dict[str, list[str]] = {}
    for role, model in advice(pc).items():
        work.setdefault(model, []).append(role)
    lines: list[dict[str, object]] = []
    for model, roles in work.items():
        known = book(model)
        lines.append(
            {
                "name": model,
                "title": known.name if known else model,
                "gb": known.gb if known else 0,
                "why": ", ".join(ROLES[r] for r in roles).lower(),
                "needed": any(r in NEEDED for r in roles),
                "level": 1 if any(r in NEEDED for r in roles) else 3 if set(roles) <= set(SPARE) else 2,
                "about": f"By {known.maker}. {known.about}" if known else "",
                "installed": model in installed,
                "licence": known.licence if known else "",
            }
        )
    return sorted(lines, key=lambda line: int(str(line["level"])))


def _installed() -> set[str]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as answer:
            return {str(m["name"]) for m in json.loads(answer.read()).get("models", [])}
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return set()


if __name__ == "__main__":
    for line in wanted(this_pc(), _installed()):
        print(json.dumps(line))
