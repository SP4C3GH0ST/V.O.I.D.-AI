"""Colours, letters and the kind of picture that suit a subject.

The owner's words decide: a colour or a mood they name comes first, then what the document is about. The same subject
always gets the same look, so the slides and the page of one report belong together.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Look:
    name: str
    dark: bool
    paper: str
    card: str
    ink: str
    soft: str
    """Text that steps back."""
    line: str
    accent: str
    second: str
    third: str
    on_accent: str
    display: str
    """Heading typeface; both come with Windows, and with Office on a Mac."""
    text: str
    marks: tuple[str, str, str]
    """What charts are painted with, in this order. Checked on `card`: told apart by colour-blind readers, never too pale."""
    art: str = "waves"

    @property
    def chart(self) -> tuple[str, ...]:
        """More parts than three are steps of the same three colours."""
        return (*self.marks, *(mix(c, self.card, 0.42) for c in self.marks))


def rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def mix(a: str, b: str, share: float) -> str:
    """`a` with `share` of `b` in it."""
    x, y = rgb(a), rgb(b)
    return "#" + "".join(f"{round(p + (q - p) * share):02x}" for p, q in zip(x, y, strict=True))


def _bright(colour: str) -> float:
    parts = [
        (c / 255) / 12.92 if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb(colour)
    ]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a: str, b: str) -> float:
    x, y = sorted((_bright(a), _bright(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


_SERIF, _SANS, _TECH = "Georgia", "Segoe UI", "Bahnschrift"
LOOKS: dict[str, Look] = {
    look.name: look
    for look in (
        Look(
            "volt",
            True,
            "#0a0a0b",
            "#151517",
            "#f4f3ee",
            "#a3a29b",
            "#2b2b2e",
            "#ffe014",
            "#2ee6ff",
            "#ff7a45",
            "#0a0a0b",
            _TECH,
            _SANS,
            ("#c49500", "#0f9bb8", "#d9552b"),
        ),
        Look(
            "solar",
            False,
            "#fbf6ec",
            "#ffffff",
            "#1d1a14",
            "#6d6557",
            "#e4dac6",
            "#c2410c",
            "#0f766e",
            "#d99a1c",
            "#ffffff",
            _SERIF,
            _SANS,
            ("#c2410c", "#0b8a72", "#b7791f"),
        ),
        Look(
            "tide",
            True,
            "#071a24",
            "#0e2733",
            "#eaf6f7",
            "#93b4bd",
            "#1d3e4c",
            "#4fd1c5",
            "#f6ad55",
            "#7aa7ff",
            "#04141b",
            _SANS,
            _SANS,
            ("#149e94", "#c97a1e", "#4f7fe0"),
        ),
        Look(
            "forest",
            False,
            "#f4f6ef",
            "#ffffff",
            "#15221a",
            "#5c6b5f",
            "#d6decf",
            "#1f7a4d",
            "#b45309",
            "#2b6cb0",
            "#ffffff",
            _SERIF,
            _SANS,
            ("#177a48", "#cf7a12", "#2b6cb0"),
        ),
        Look(
            "ledger",
            False,
            "#f7f8fa",
            "#ffffff",
            "#121826",
            "#5b6478",
            "#dbe0ea",
            "#1d4ed8",
            "#0f9f6e",
            "#d97706",
            "#ffffff",
            _SANS,
            _SANS,
            ("#1d4ed8", "#0f9f6e", "#d97706"),
        ),
        Look(
            "ember",
            True,
            "#170c0c",
            "#241312",
            "#fbeee8",
            "#c09d92",
            "#3d2320",
            "#ff5a36",
            "#ffb224",
            "#7ad3c4",
            "#170c0c",
            _TECH,
            _SANS,
            ("#e5482a", "#1f9d8c", "#b98308"),
        ),
        Look(
            "orbit",
            True,
            "#0c0b1e",
            "#17152f",
            "#efeefb",
            "#a5a2cc",
            "#2b2850",
            "#9d8cff",
            "#ff8fb1",
            "#5fd6e8",
            "#0c0b1e",
            _SANS,
            _SANS,
            ("#7f6be8", "#d9730f", "#1591a8"),
        ),
        Look(
            "clinic",
            False,
            "#f5fafa",
            "#ffffff",
            "#12262b",
            "#587076",
            "#d3e4e5",
            "#0e7490",
            "#be3455",
            "#6d5bd0",
            "#ffffff",
            _SANS,
            _SANS,
            ("#0284a8", "#be3455", "#6d5bd0"),
        ),
        Look(
            "archive",
            False,
            "#f6f0e4",
            "#fffcf5",
            "#2a2118",
            "#75664f",
            "#ddd0b6",
            "#8a2f1d",
            "#33556b",
            "#9a7b1f",
            "#ffffff",
            _SERIF,
            _SERIF,
            ("#a33a22", "#2f6f9f", "#9a7b1f"),
        ),
        Look(
            "signal",
            True,
            "#0b1016",
            "#141c26",
            "#e9f0f7",
            "#94a6b8",
            "#253140",
            "#38bdf8",
            "#a3e635",
            "#f472b6",
            "#07111a",
            _TECH,
            _SANS,
            ("#1c8fce", "#5f9e16", "#d4559a"),
        ),
    )
}

_SUBJECTS: tuple[tuple[str, str, str], ...] = (
    (
        r"solar|sunlight|photovoltaic|renewab|energy|electric|power (grid|plant|sector)|wind (farm|power)|summer|desert",
        "solar",
        "sun",
    ),
    (r"ocean|sea\b|water|river|marine|climate|weather|rain|ship|fish|travel|tourism|beach", "tide", "waves"),
    (
        r"forest|farm|agricult|plant|garden|nature|wildlife|ecolog|environment|sustainab|food|recipe|cook|tea|coffee",
        "forest",
        "leaves",
    ),
    (
        r"formula ?1|\bf1\b|racing|motogp|\bcars?\b|football|cricket|sport|olympic|fitness|gym|fire|war\b|military|gaming|\bgames?\b",
        "ember",
        "speed",
    ),
    (
        r"space|astronom|planet|galaxy|rocket|satellite|nasa|isro|physics|quantum|music|film|movie|art\b|philosoph",
        "orbit",
        "orbit",
    ),
    (
        r"health|medic|hospital|disease|vaccin|biolog|genetic|nutrition|sleep|psycholog|brain|patient",
        "clinic",
        "cells",
    ),
    (
        r"histor|ancient|empire|century|heritage|museum|literature|poet|religio|mytholog|archaeolog|law\b|constitution|legal",
        "archive",
        "strata",
    ),
    (
        r"\bai\b|artificial intell|machine learning|software|comput|cyber|robot|semiconductor|chip|internet|network|cloud|data|program|code|tech",
        "signal",
        "network",
    ),
    (
        r"financ|bank|invest|stock|market|econom|budget|business|sales|compan|trade|tax|insurance|startup|strategy|polic|government|report",
        "ledger",
        "city",
    ),
)
_ASKED: tuple[tuple[str, str], ...] = (
    (r"cyberpunk|neon|yellow|black and yellow|void('s)? (style|look|colou?rs?)", "volt"),
    (r"\bnavy|\bblue", "ledger"),
    (r"\bgreen", "forest"),
    (r"\bred\b|\bfiery", "ember"),
    (r"\bpurple|violet|lilac", "orbit"),
    (r"\bteal|turquoise|aqua", "tide"),
    (r"\borange|\bwarm\b", "solar"),
    (r"vintage|classic|old[- ]fashioned|antique", "archive"),
)
_STYLE = re.compile(
    r"\b(theme|style|styled|look|colou?rs?|palette|design(ed)?|background|mode|in|with)\b", re.I
)


def choose(subject: str, wanted: str = "") -> Look:
    """The look for `subject`. `wanted` is the name of one, or empty."""
    low = subject.lower()
    art = next((motif for pattern, _, motif in _SUBJECTS if re.search(pattern, low)), "")
    name = wanted if wanted in LOOKS else ""
    if not name and _STYLE.search(low):
        name = next((look for pattern, look in _ASKED if re.search(pattern, low)), "")
    if not name:
        name = next((look for pattern, look, _ in _SUBJECTS if re.search(pattern, low)), "")
    spread = int(hashlib.sha256(low.encode()).hexdigest(), 16)
    if not name:
        name = sorted(LOOKS)[spread % len(LOOKS)]
    if (
        re.search(r"\bdark (theme|mode|look|background|design|style)|\bin dark\b", low)
        and not LOOKS[name].dark
    ):
        name = {"solar": "ember", "forest": "tide", "ledger": "signal", "clinic": "tide", "archive": "ember"}[
            name
        ]
    elif (
        re.search(r"\b(light|white|bright|clean) (theme|mode|look|background|design|style)", low)
        and LOOKS[name].dark
    ):
        name = {"volt": "solar", "tide": "clinic", "ember": "archive", "orbit": "ledger", "signal": "ledger"}[
            name
        ]
    look = LOOKS[name]
    motifs = ("waves", "orbit", "network", "strata", "cells", "city", "sun", "leaves", "speed")
    return replace(look, art=art or motifs[spread % len(motifs)])


def restyle(wish: str, now: str) -> str:
    """The name of the look for "make it blue", "darker" or "another style", given the look it has."""
    low = wish.lower()
    name = next((look for pattern, look in _ASKED if re.search(pattern, low)), "")
    if name:
        return name
    dark = re.search(r"\b(dark(er)?|black|night)\b", low)
    if dark or re.search(r"\b(light(er)?|white|bright(er)?)\b", low):
        return choose("dark mode" if dark else "light mode", now).name
    names = sorted(LOOKS)
    return names[(names.index(now) + 1) % len(names)] if now in names else names[0]


_KIN = {
    "sun": ("waves", "leaves", "city"),
    "waves": ("strata", "sun", "cells"),
    "orbit": ("network", "waves", "cells"),
    "network": ("orbit", "cells", "city"),
    "strata": ("waves", "leaves", "sun"),
    "cells": ("leaves", "orbit", "waves"),
    "city": ("network", "strata", "waves"),
    "leaves": ("sun", "waves", "cells"),
    "speed": ("strata", "orbit", "network"),
}


def turn(look: Look, n: int) -> Look:
    """The same colours with a related picture, so the pictures in one document are not all alike. 0 is the subject's own."""
    own = (look.art, *_KIN[look.art])
    return replace(look, art=own[n % len(own)])
