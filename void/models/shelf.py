"""Open models worth having, and which of them suits which PC. V.O.I.D. ships none: the owner fetches what they want.

The order in a list is how well a model does that work when the PC can carry it. Models that are not listed here work
too: they are judged by what they say about themselves.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from void.models.facts import SCRATCH_GB, Facts
from void.models.learned import Measured
from void.models.pc import DESKTOP_GB, Pc
from void.models.tune import WINDOW

APACHE = "Apache 2.0"
APACHE_URL = "https://www.apache.org/licenses/LICENSE-2.0"
MIT = "MIT"
MIT_URL = "https://opensource.org/license/mit"
LIBRARY = "https://ollama.com/library/"
QWEN_4 = "hf.co/bartowski/Qwen4-35B-A3B-GGUF:IQ2_M"
KIMI = "hf.co/bartowski/moonshotai_Kimi-Linear-48B-A3B-Instruct-GGUF:IQ3_M"


@dataclass(frozen=True)
class Book:
    id: str
    name: str
    maker: str
    about: str
    gb: float
    """What is fetched and what the weights need, in GB as Ollama counts them."""
    sparse: bool = False
    licence: str = APACHE
    licence_url: str = APACHE_URL
    rests: float = 0.0
    """What of it is never on the graphics card, but on the drive or in the PC's memory, in the same GB."""

    @property
    def page(self) -> str:
        where = self.id.partition(":")[0]
        return "https://huggingface.co/" + where[6:] if where.startswith("hf.co/") else LIBRARY + where

    def fits(self, pc: Pc) -> str:
        """`card`, `shared` or `no`, as for a model that is here."""
        needs = int((self.gb - self.rests) * 1e9)
        return Facts(self.id, needs, sparse=self.sparse, per_token=60_000).fits(pc, WINDOW)


SHELF: tuple[Book, ...] = (
    Book("gemma4:12b", "Gemma 4 12B", "Google", "Everyday talk, voice, documents and seeing the screen", 8.0),
    Book("gemma4:26b", "Gemma 4 26B", "Google", "The same, better, for a card with 20 GB or more", 16.0, True),
    Book("gemma4:e4b", "Gemma 4 E4B", "Google", "The same for a graphics card with 8 to 10 GB", 6.6, rests=2.3),
    Book("gemma4:e2b", "Gemma 4 E2B", "Google", "The same for a small graphics card, or for none", 4.6, rests=1.9),
    Book("inkling-2-mini:26b-a5b", "Inkling 2 Mini", "Thinking Machines", "Pages, code and long work", 19.0, True),
    Book("qwen4:35b-a3b", "Qwen 4 35B", "Alibaba", "Code and long work, with much memory and a fast drive", 37.0, True),
    Book(QWEN_4, "Qwen 4 35B compact", "Alibaba", "The same for 16 GB cards and a fast SSD", 26.4, True, rests=11.5),
    Book(KIMI, "Kimi Linear 48B", "Moonshot AI", "Very long texts, with 32 GB of memory", 22.7, True, MIT, MIT_URL),
    Book("gpt-oss:20b", "gpt-oss 20B", "OpenAI", "Pages and code on a 16 GB graphics card", 13.8, True),
    Book("qwen3:14b", "Qwen3 14B", "Alibaba", "Deep research and code on a 12 GB graphics card", 9.3),
    Book("ornith:9b", "Ornith 9B", "Ornith", "Code on a graphics card with 8 to 10 GB", 5.6),
    Book("qwen3:8b", "Qwen3 8B", "Alibaba", "Answers while a game or an editor needs the card", 5.2),
    Book("qwen3.5:4b", "Qwen3.5 4B", "Alibaba", "Answers at once, until a larger model is loaded", 3.3),
)  # fmt: skip
STARTER = "qwen3.5:4b"
"""Small enough to come from a slow drive in under a minute, and it uses tools."""
SMALL_GB = 4.0

ROLES: dict[str, str] = {
    "chat": "Talking",
    "code": "Pages and code",
    "documents": "Documents and tasks",
    "deep": "Deep research",
    "seeing": "Looking at the screen",
    "light": "While a game or an editor needs the graphics card",
}
"""What a language model does for V.O.I.D., and what the owner reads for it."""
BEST: dict[str, tuple[str, ...]] = {
    "chat": ("gemma4:12b", "gemma4:e4b", "gemma4:e2b", "qwen3:8b"),
    "code": ("gpt-oss:20b", "qwen3:14b", "ornith:9b", "qwen3:8b", "gemma4:12b"),
    "documents": ("gemma4:12b", "gemma4:e4b", "qwen3:14b", "qwen3:8b", "gemma4:e2b"),
    "deep": ("qwen3:14b", "gpt-oss:20b", "gemma4:12b", "gemma4:e4b", "qwen3:8b"),
    "seeing": ("gemma4:12b", "gemma4:e4b", "gemma4:e2b"),
    "light": ("qwen3:8b", "gemma4:e4b", "gemma4:e2b"),
}

LARGE: dict[str, tuple[str, ...]] = dict.fromkeys(("chat", "documents", "deep", "seeing"), ("gemma4:26b",))
"""Better than the first one of `BEST`, where the whole of it is on the graphics card. Elsewhere that one is quicker."""


def _plain(model: str) -> str:
    return model.removeprefix("ollama/")


def _tier(facts: Facts | None, pc: Pc) -> int:
    """0 runs well here, 1 slowly, 2 not at all. One that says nothing about itself is given the benefit."""
    if facts is None:
        return 0
    fit = facts.fits(pc, WINDOW)
    return 2 if fit == "no" else 0 if fit == "card" or facts.sparse or not pc.card_gb else 1


BRISK: dict[str, float] = {"chat": 25.0, "code": 12.0, "documents": 15.0, "deep": 10.0, "seeing": 10.0}
"""Tokens a second that feel quick for this work. Slower than that costs a model some of its marks."""


def worth(role: str, measured: Measured) -> float | None:
    """How good a model turned out to be at this work here, 0 to 1. None when that was not measured."""
    mark, brisk = measured.marks.get(role), BRISK.get(role)
    if mark is None or brisk is None:
        return None
    return mark * (0.6 + 0.4 * min(1.0, measured.writes / brisk))


def best(
    role: str,
    installed: Mapping[str, Facts | None],
    pc: Pc,
    measured: Mapping[str, Measured] | None = None,
) -> list[str]:
    """The models that are here, best first for this work on this PC. Those that cannot do it are left out.

    A model that "Optimise" measured stands by what it showed. The others stand by the list, or by their size.
    """
    able = {
        name: facts
        for name, facts in ((_plain(n), f) for n, f in installed.items())
        if facts is None or (facts.talks and (role != "seeing" or facts.vision))
    }
    if role == "seeing":
        able = {n: f for n, f in able.items() if f is not None or n in BEST["seeing"]}
    order = BEST.get(role, ())
    large = [
        n for n in LARGE.get(role, ()) if (f := able.get(n)) is not None and f.fits(pc, WINDOW) == "card"
    ]

    def rank(name: str) -> tuple[int, float, int, float, str]:
        facts = able[name]
        listed = -1 if name in large else order.index(name) if name in order else len(order)
        shown = worth(role, m) if (m := (measured or {}).get(name)) is not None else None
        # What the list promises, between the first place and a model nobody listed.
        value = shown if shown is not None else 0.9 - 0.08 * listed
        # Among models nobody listed, the larger one that still runs well knows more.
        return _tier(facts, pc), -round(value, 2), listed, -(facts.parameters if facts else 0.0), name

    return sorted(able, key=rank)


def advice(pc: Pc) -> dict[str, str]:
    """The model to fetch for each kind of work on this PC, also when none is here yet."""
    room = max(0.0, pc.card_gb - DESKTOP_GB - SCRATCH_GB)
    found: dict[str, str] = {}
    for role, order in BEST.items():
        books = [b for name in order for b in SHELF if b.id == name]
        well = [b for b in SHELF if b.id in LARGE.get(role, ()) and b.fits(pc) == "card"]
        well += [b for b in books if b.fits(pc) == "card" or (b.sparse and b.fits(pc) == "shared")]
        # Without a card that holds any of them the smallest one is the only one that is not a torment.
        choice = well[0] if well else min(books, key=lambda b: b.gb) if books else None
        if choice is not None and (room > 0 or choice.gb <= 7 or choice.sparse):
            found[role] = choice.id
        elif books:
            found[role] = min(books, key=lambda b: b.gb).id
    if found.get("chat") in BEST["light"]:
        # It is small enough to stay when a game needs the card. Another one would only cost room on the drive.
        found["light"] = found["chat"]
    return found


def book(model: str) -> Book | None:
    name = _plain(model)
    return next((b for b in SHELF if b.id == name), None)


def called(model: str) -> str:
    """What the owner reads instead of `ollama/hf.co/maker/Some-Model-GGUF:Q4_K_M`."""
    if model in ("", "auto"):
        return model
    listed = book(model)
    return listed.name if listed else spoken(_plain(model))


def names(models: Iterable[str]) -> dict[str, str]:
    """A readable name for each model. Two sizes of the same one also show which."""
    found = {m: called(m) for m in models}
    twice = {n for n in found.values() if list(found.values()).count(n) > 1}
    return {m: f"{n} ({_plain(m).rpartition(':')[2]})" if n in twice else n for m, n in found.items()}


def spoken(name: str) -> str:
    """`hf.co/maker/Some-Model-GGUF:Q4_K_M` as a person would say it."""
    base, _, tag = name.partition(":")
    short = re.sub(r"[-_]?gguf$", "", base.rsplit("/", 1)[-1], flags=re.IGNORECASE)
    return f"{short} ({tag})" if tag and tag != "latest" else short


def known(names: Iterable[str]) -> list[Book]:
    wanted = {_plain(n) for n in names}
    return [b for b in SHELF if b.id in wanted]
