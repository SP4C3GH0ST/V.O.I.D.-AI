"""The owner's view of the models: who does what on this PC, and which others are worth having."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from void.models.choice import PICTURES, load_choices
from void.models.facts import Facts
from void.models.pc import this_pc
from void.models.shelf import ROLES, SHELF, advice, best, book

_MADE = {"picture": "Pictures", "video": "Videos"}


def _name(model: str) -> str:
    known = book(model)
    return known.name if known is not None else model


def overview(facts: Mapping[str, Facts | None], pictures: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """`facts`: every language model that is here. `pictures`: the studio's models, as its own status tells them."""
    pc, picked, advised = this_pc(), load_choices(), advice(this_pc())
    roles = []
    for role, label in ROLES.items():
        able = best(role, facts, pc)
        mine = picked.get(role, "")
        roles.append(
            {
                "id": role,
                "label": label,
                "choice": mine if mine in able else "",
                "now": mine if mine in able else next(iter(able), ""),
                "options": [{"id": m, "name": _name(m)} for m in able],
            }
        )
    made = list(pictures)
    for role in PICTURES:
        here = [m for m in made if m["kind"] == role and m["ready"] and m["allowed"]]
        mine = picked.get(role, "")
        roles.append(
            {
                "id": role,
                "label": _MADE[role],
                "choice": mine if mine in {m["id"] for m in here} else "",
                "now": next((m["id"] for m in here if m["used"]), ""),
                "options": [{"id": m["id"], "name": m["name"]} for m in here],
            }
        )
    shelf = [
        {
            "id": b.id,
            "name": b.name,
            "maker": b.maker,
            "about": b.about,
            "gb": b.gb,
            "licence": b.licence,
            "licence_url": b.licence_url,
            "page": b.page,
            "installed": b.id in facts,
            "fits": b.fits(pc),
            "advised": [ROLES[role] for role, model in advised.items() if model == b.id],
        }
        for b in SHELF
    ]
    return {
        "pc": {"card": pc.card, "card_gb": pc.card_gb, "memory_gb": pc.memory_gb},
        "roles": roles,
        "shelf": shelf,
    }
