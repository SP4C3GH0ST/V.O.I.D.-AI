"""What to suggest for every size of PC, as a table for the setup program, which runs before there is any Python.

`python -m void.models.table` prints it: one line for each model, with a tab between the columns. The advice is the one
the program itself gives; nothing is decided here.
"""

from __future__ import annotations

from collections.abc import Iterator

from void.models.__main__ import wanted
from void.models.pc import MODEL_CARD_GB, Pc
from void.pictures.catalog import OFFERED

CARDS = (0, 4, 6, 8, 10, 11, 12, 16, 20, 24, 32, 48, 96)
MEMORY = (8, 16, 24, 32, 48, 64, 96, 128)
"""In GB. A PC between two of them is counted as the smaller one."""
COLUMNS = ("card", "memory", "kind", "id", "name", "gb", "level", "why", "terms", "barred", "about")
"""`level`: 1 needed, 2 recommended, 3 good to have. scripts/new-models.ps1 adds 4, new and not tried yet."""


def _terms(licence: str, terms: str) -> str:
    return f"{licence}. {terms}" if terms else licence


def rows() -> Iterator[tuple[str, ...]]:
    for card in CARDS:
        for memory in MEMORY:
            pc = Pc("a card" if card >= MODEL_CARD_GB else "", float(card), float(memory), 8)
            for line in wanted(pc, set()):
                yield (
                    str(card), str(memory), "language", str(line["name"]), str(line["title"]), f"{line['gb']:.1f}",
                    str(line["level"]), str(line["why"]), str(line["licence"]), "", str(line["about"]),
                )  # fmt: skip
            for model in OFFERED:
                if model.card_gb <= card:
                    yield (
                        str(card), str(memory), model.kind, model.id, model.name, f"{model.size / 1e9:.1f}",
                        "3", f"{model.kind}s", _terms(model.licence, model.terms), ",".join(sorted(model.barred)),
                        f"Makes {model.kind}s from a description",
                    )  # fmt: skip


def main() -> None:
    print("\t".join(COLUMNS))
    for row in rows():
        print("\t".join(" ".join(cell.split()) for cell in row))


if __name__ == "__main__":
    main()
