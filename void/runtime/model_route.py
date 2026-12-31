"""Pick the local model for a turn: the owner's own pick first, then what does this work best on this PC."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from void.models.facts import Facts
from void.models.learned import Measured
from void.models.pc import Pc, this_pc
from void.models.shelf import BEST, best

AUTO = "auto"
FALLBACK = "ollama/gemma4:12b"


def is_auto(model: str | None) -> bool:
    if not model:
        return False
    name = model.removeprefix("ollama/").strip().lower()
    return name == AUTO


def _full(model: str) -> str:
    return model if model.startswith("ollama/") else f"ollama/{model}"


def for_role(
    role: str,
    installed: Iterable[str],
    *,
    loaded: Iterable[str] = (),
    facts: Mapping[str, Facts | None] | None = None,
    pc: Pc | None = None,
    picked: Mapping[str, str] | None = None,
    measured: Mapping[str, Measured] | None = None,
) -> str | None:
    """The best installed model for one kind of work on this PC. None when none can do it.

    A coder that is loaded already is taken first: reading another one from the disk can take minutes, and the
    pages and scripts they write are of the same quality. A model the owner picked for this work is worth the wait.
    """
    have = {_full(m) for m in installed}
    if (mine := _full((picked or {}).get(role, ""))) in have:
        return mine
    known = {m: (facts or {}).get(m.removeprefix("ollama/")) for m in have}
    ranked = [_full(m) for m in best(role, known, pc or this_pc(), measured)]
    if role == "code":
        ready = {_full(m) for m in loaded}
        if warm := next(
            (m for m in ranked if m in ready and m.removeprefix("ollama/") in BEST["code"]), None
        ):
            return warm
    return ranked[0] if ranked else None


def pick_model(
    asked: str,
    installed: Iterable[str],
    *,
    spoken: bool = False,
    code: bool = False,
    loaded: Iterable[str] = (),
    facts: Mapping[str, Facts | None] | None = None,
    pc: Pc | None = None,
    picked: Mapping[str, str] | None = None,
) -> str:
    """Best installed model for this turn. Spoken turns stay on the chat model."""
    role = "code" if code and not spoken else "chat"
    return for_role(role, installed, loaded=loaded, facts=facts, pc=pc, picked=picked) or FALLBACK


def wants_code_model(asked: str) -> bool:
    from void.runtime.file_intent import requested_file_tools, wants_page

    return wants_page(asked) or bool(requested_file_tools(asked))
