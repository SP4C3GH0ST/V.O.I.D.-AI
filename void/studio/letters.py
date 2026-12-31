"""How wide words are, so that text fits the place it is set in.

Measured with the real typeface where the PC has it, else with the one Pillow brings along.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL.ImageFont import FreeTypeFont, ImageFont

_FILES = {
    ("Segoe UI", False): "segoeui.ttf",
    ("Segoe UI", True): "segoeuib.ttf",
    ("Georgia", False): "georgia.ttf",
    ("Georgia", True): "georgiab.ttf",
    ("Bahnschrift", False): "bahnschrift.ttf",
    ("Bahnschrift", True): "bahnschrift.ttf",
    ("Consolas", False): "consola.ttf",
    ("Consolas", True): "consolab.ttf",
}


@lru_cache(maxsize=256)
def font(family: str, size: int, bold: bool = False) -> FreeTypeFont | ImageFont:
    from PIL import ImageFont

    folder = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Fonts"
    try:
        found = ImageFont.truetype(str(folder / _FILES.get((family, bold), "segoeui.ttf")), size)
        if family == "Bahnschrift" and bold:
            found.set_variation_by_name("SemiBold")
        return found
    except OSError:
        return ImageFont.load_default(size)


def width(text: str, family: str, size: float, bold: bool = False) -> float:
    return float(font(family, 40, bold).getlength(text)) * size / 40


def wrap(text: str, family: str, size: float, room: float, bold: bool = False) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        longer = f"{line} {word}" if line else word
        if line and width(longer, family, size, bold) > room:
            lines.append(line)
            line = word
        else:
            line = longer
    return [*lines, line] if line else lines


def fit(
    text: str,
    family: str,
    sizes: tuple[float, ...],
    room: float,
    tall: float,
    bold: bool = False,
    leading: float = 1.25,
) -> float:
    """The largest of `sizes` at which the text stays inside; the smallest when none does."""
    for size in sizes:
        lines = [x for part in text.split("\n") for x in (wrap(part, family, size, room, bold) or [""])]
        if len(lines) * size * leading <= tall and all(
            width(w, family, size, bold) <= room for w in text.split()
        ):
            return size
    return sizes[-1]
