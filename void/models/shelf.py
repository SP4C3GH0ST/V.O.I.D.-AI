"""Open models worth having, and which of them suits which PC. V.O.I.D. ships none: the owner fetches what they want.

The order in a list is how well a model does that work when the PC can carry it. Models that are not listed here work
too: they are judged by what they say about themselves.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from void.models.facts import SCRATCH_GB, Facts
from void.models.pc import DESKTOP_GB, Pc
from void.models.tune import WINDOW

APACHE = "Apache 2.0"
APACHE_URL = "https://www.apache.org/licenses/LICENSE-2.0"
LIBRARY = "https://ollama.com/library/"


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

    @property
    def page(self) -> str:
        return LIBRARY + self.id.partition(":")[0]

    def fits(self, pc: Pc) -> str:
        """`card`, `shared` or `no`, as for a model that is here."""
        return Facts(self.id, int(self.gb * 1e9), sparse=self.sparse, per_token=60_000).fits(pc, WINDOW)


SHELF: tuple[Book, ...] = (
    Book("gemma4:12b", "Gemma 4 12B", "Google", "Everyday talk, voice, documents and seeing the screen", 8.0),
    Book("gemma4:e4b", "Gemma 4 E4B", "Google", "The same for a graphics card with 8 to 10 GB", 6.6),
    Book("gemma4:e2b", "Gemma 4 E2B", "Google", "The same for a small graphics card, or for none", 4.6),
    Book("inkling-2-mini:26b-a5b", "Inkling 2 Mini", "Thinking Machines", "Pages, code and long work", 19.0, True),
    Book("qwen4:35b-a3b", "Qwen 4 35B", "Alibaba", "Code and long work, with much memory and a fast drive", 37.0, True),
    Book("gpt-oss:20b", "gpt-oss 20B", "OpenAI", "Pages and code on a 16 GB graphics card", 13.8, True),
    Book("qwen3:14b", "Qwen3 14B", "Alibaba", "Deep research and code on a 12 GB graphics card", 9.3),
    Book("ornith:9b", "Ornith 9B", "Ornith", "Code on a graphics card with 8 to 10 GB", 5.6),
    Book("qwen3:8b", "Qwen3 8B", "Alibaba", "Answers while a game or an editor needs the card", 5.2),
)  # fmt: skip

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


def _plain(model: str) -> str:
    return model.removeprefix("ollama/")


def _tier(facts: Facts | None, pc: Pc) -> int:
    """0 runs well here, 1 slowly, 2 not at all. One that says nothing about itself is given the benefit."""
    if facts is None:
        return 0
    fit = facts.fits(pc, WINDOW)
    return 2 if fit == "no" else 0 if fit == "card" or facts.sparse or not pc.card_gb else 1


def best(role: str, installed: Mapping[str, Facts | None], pc: Pc) -> list[str]:
    """The models that are here, best first for this work on this PC. Those that cannot do it are left out."""
    able = {
        name: facts
        for name, facts in ((_plain(n), f) for n, f in installed.items())
        if facts is None or (facts.talks and (role != "seeing" or facts.vision))
    }
    if role == "seeing":
        able = {n: f for n, f in able.items() if f is not None or n in BEST["seeing"]}
    order = BEST.get(role, ())

    def rank(name: str) -> tuple[int, int, float, str]:
        facts = able[name]
        listed = order.index(name) if name in order else len(order)
        # Among models nobody listed, the larger one that still runs well knows more.
        return _tier(facts, pc), listed, -(facts.parameters if facts else 0.0), name

    return sorted(able, key=rank)


def advice(pc: Pc) -> dict[str, str]:
    """The model to fetch for each kind of work on this PC, also when none is here yet."""
    room = max(0.0, pc.card_gb - DESKTOP_GB - SCRATCH_GB)
    found: dict[str, str] = {}
    for role, order in BEST.items():
        books = [b for name in order for b in SHELF if b.id == name]
        well = [b for b in books if b.fits(pc) == "card" or (b.sparse and b.fits(pc) == "shared")]
        # Without a card that holds any of them the smallest one is the only one that is not a torment.
        choice = well[0] if well else min(books, key=lambda b: b.gb) if books else None
        if choice is not None and (room > 0 or choice.gb <= 7 or choice.sparse):
            found[role] = choice.id
        elif books:
            found[role] = min(books, key=lambda b: b.gb).id
    return found


def book(model: str) -> Book | None:
    name = _plain(model)
    return next((b for b in SHELF if b.id == name), None)


def known(names: Iterable[str]) -> list[Book]:
    wanted = {_plain(n) for n in names}
    return [b for b in SHELF if b.id in wanted]
