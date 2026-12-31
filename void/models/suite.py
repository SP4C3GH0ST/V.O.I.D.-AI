"""The owner's view of the models: who does what on this PC, and which others are worth having."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict
from typing import Any

from void.models import collection, fetch, learned
from void.models.choice import PICTURES, load_choices
from void.models.facts import Facts
from void.models.pc import slow, this_pc
from void.models.shelf import ROLES, SHELF, SMALL_GB, STARTER, advice, best, book

_MADE = {"picture": "Pictures", "video": "Videos"}


def _name(model: str) -> str:
    known = book(model)
    return known.name if known is not None else model


def overview(
    facts: Mapping[str, Facts | None],
    pictures: Iterable[Mapping[str, Any]],
    speech: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """`facts`: every language model that is here. `pictures`: the studio's models, as its own status tells them.
    `speech`: the names of the speech recognition models to what each is for."""
    pc, picked, advised = this_pc(), load_choices(), advice(this_pc())
    measured, everything = learned.valid(facts, pc), learned.all_measured()
    roles = []
    for role, label in ROLES.items():
        able = best(role, facts, pc, measured)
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
    used = {str(r["id"]): str(r["now"]) for r in roles}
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
    store = fetch.store()
    # From a slow drive the talking model takes minutes. A small one can answer until then.
    quick = [f for f in facts.values() if f and f.talks and f.tools and 0 < f.size < SMALL_GB * 1e9]
    lacks_starter = store is not None and not quick and slow(store)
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
            "advised": [ROLES[role] for role, model in advised.items() if model == b.id]
            + (["Quick answers after the start"] if b.id == STARTER and lacks_starter else []),
        }
        for b in SHELF
    ]
    shown = {
        m["id"]: kept
        for m in made
        if (kept := learned.counts(everything.get(m["id"]), m["size"], pc)) is not None
    }
    items = [
        *collection.language(facts, measured, used, pc, store),
        *collection.pictures(made, shown),
        *collection.speech(speech or {}),
    ]
    return {
        "items": [asdict(i) | {"group": collection.KINDS[i.kind]} for i in items],
        "pc": {"card": pc.card, "card_gb": pc.card_gb, "memory_gb": pc.memory_gb},
        "roles": roles,
        "shelf": shelf,
    }
