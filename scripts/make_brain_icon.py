"""Draw V.O.I.D.'s 3D brain for the taskbar, the tray, the shortcuts, the browser tab and the start screen.

Every size is drawn on its own. Large ones carry a fine net over gold folds. Small ones have no room for a net: they get
fewer and deeper folds, so that even at 16 pixels it is plainly a brain. A thin dark edge keeps it visible on a light
taskbar. The brain in the window is only read for its outline, and icon.png, the mark in the window, is not touched.

Needs Node, the installed packages of apps/desktop and Microsoft Edge. Takes about a minute.

Usage: uv run python scripts/make_brain_icon.py
"""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "apps" / "desktop" / "assets"
PUBLIC = ROOT / "apps" / "desktop" / "public"
# 100 to 300 percent of the sizes Windows uses for the tray, the taskbar, the desktop and large tiles.
SIZES = (256, 128, 96, 72, 64, 48, 40, 36, 32, 30, 24, 20, 16)
TAB = (256, 64, 48, 32, 24, 16)
EDGE = (24, 14, 0)
# The start screen: one turn in so many pictures, side by side in one file. launch.ps1 has the same numbers.
STEPS, ACROSS, CELL = 120, 12, 384
BACK = "#05070a"

Look = dict[str, Any]
SIDE = -math.pi / 2
GOLD: Look = {
    "yaw": SIDE + 0.45,
    "pitch": 0.2,
    "net": 0,
    "line": 0,
    "node": 0,
    "ink": 0,
    "gloss": 0.1,
    "rim": 0.3,
}
SMALL = GOLD | {"size": 768, "detail": 70, "small": True, "stem": 0.34, "seed": 3, "deep": 0.2}
NET = GOLD | {
    "size": 1024, "detail": 90, "folds": 10, "seed": 11, "wide": 0.9, "deep": 0.15, "temple": 0.09, "stem": 0.4,
    "tone": 0.62, "ink": 0.1, "cut": 0.85, "gloss": 0.5, "rim": 1, "net": 6, "line": 5, "node": 0.021,
}  # fmt: skip


def look(size: int) -> Look:
    """How the brain is drawn for an icon of this many pixels."""
    if size <= 16:
        return SMALL | {"folds": 3.6, "wide": 1.0, "cut": 1.25, "temple": 0.2, "tone": 1.5}
    if size <= 24:
        return SMALL | {"folds": 5.5, "wide": 1.2, "cut": 1.2, "temple": 0.18, "tone": 1.5}
    if size < 48:
        return SMALL | {"folds": 8.5, "seed": 11, "wide": 0.95, "cut": 1.1, "temple": 0.11, "tone": 1.35}
    if size < 96:
        return NET | {"net": 0, "line": 0, "tone": 1.15, "ink": 0.02, "cut": 1.0, "wide": 1.0, "deep": 0.17}
    # A line of the net is never thinner than a pixel of the finished icon.
    return NET | {"line": max(5.0, 1024 / size * 1.05), "node": 0.021 if size > 96 else 0.026}


def draw(wanted: dict[str, Look]) -> dict[str, Image.Image]:
    with tempfile.TemporaryDirectory() as folder:
        files = {n: Path(folder) / f"{n}.png" for n in wanted}
        jobs = [{"out": str(files[n]), "look": v} for n, v in wanted.items()]
        listed = Path(folder) / "jobs.json"
        listed.write_text(json.dumps(jobs), encoding="utf-8")
        script = ROOT / "scripts" / "brain_icon" / "draw.mjs"
        subprocess.run(["node", str(script), str(listed)], check=True)  # noqa: S603, S607
        return {n: Image.open(f).copy() for n, f in files.items()}


def icon(drawn: Image.Image, size: int) -> Image.Image:
    """Made small, with the dark edge around it."""
    fine = 8
    edge = round(fine * (0.5 if size <= 48 else 0.8))
    inner = size * fine - 2 * edge
    brain = Image.new("RGBA", (size * fine, size * fine))
    brain.paste(drawn.convert("RGBA").resize((inner, inner), Image.Resampling.LANCZOS), (edge, edge))
    under = Image.new("RGBA", brain.size, (*EDGE, 255))
    under.putalpha(brain.getchannel("A").filter(ImageFilter.MaxFilter(2 * edge + 1)))
    under.alpha_composite(brain)
    return under.resize((size, size), Image.Resampling.BOX)


def save(path: Path, icons: dict[int, Image.Image], sizes: tuple[int, ...]) -> None:
    first, *rest = (icons[s] for s in sizes)
    first.save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=rest)


def main() -> None:
    drawn = draw({str(s): look(s) for s in SIZES} | {"whole": NET})
    icons = {s: icon(drawn[str(s)], s) for s in SIZES}
    save(ASSETS / "void.ico", icons, SIZES)
    save(PUBLIC / "favicon.ico", icons, TAB)
    icons[64].save(ASSETS / "tray.png", optimize=True)
    icons[256].save(PUBLIC / "favicon.png", optimize=True)
    drawn["whole"].resize((512, 512), Image.Resampling.LANCZOS).save(
        ASSETS / "icon-taskbar.png", optimize=True
    )

    # Drawn twice as large, so that the lines stay smooth while it turns.
    turning = NET | {"size": CELL * 2, "line": 3.4, "node": 0.02, "pitch": 0.16, "back": BACK}
    steps = draw({str(n): turning | {"spin": 2 * math.pi * n / STEPS} for n in range(STEPS)})
    sheet = Image.new("RGB", (ACROSS * CELL, STEPS // ACROSS * CELL), BACK)
    for n in range(STEPS):
        small = steps[str(n)].convert("RGB").resize((CELL, CELL), Image.Resampling.LANCZOS)
        sheet.paste(small, (n % ACROSS * CELL, n // ACROSS * CELL))
    sheet.save(ASSETS / "splash.jpg", quality=80, subsampling=2, optimize=True, progressive=True)
    print(f"wrote the icons and the start screen in {ASSETS}, and the favicon in {PUBLIC}")


if __name__ == "__main__":
    main()
