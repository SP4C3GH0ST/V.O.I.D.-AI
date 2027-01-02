"""Draw the icon for the taskbar, the tray and the shortcuts: V.O.I.D.'s own yellow net on a black tile.

Source: apps/desktop/assets/_mesh_source.jpg, the picture the yellow brain in the window (icon.png) comes from too.
Each size is drawn on its own, with thicker lines the smaller it gets, so that the net can still be seen at 16 pixels.
Does not touch icon.png.

Usage: uv run python scripts/make_taskbar_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "apps" / "desktop" / "assets"
SIDE = 1024
YELLOW = (255, 226, 0)
BLACK = (6, 6, 8)
SIZES = (256, 128, 64, 48, 32, 16)
# How thick a line of the net is in the finished icon, in pixels of that size.
LINE = {256: 0.9, 128: 1.0, 64: 1.1, 48: 1.15, 32: 1.2, 16: 1.1}


def net() -> Image.Image:
    """The lines of the brain, white on black, whole and centred in a square."""
    grey = Image.open(OUT / "_mesh_source.jpg").convert("L").point(lambda v: min(255, max(0, (v - 16) * 5)))
    lines = grey.crop(grey.getbbox())
    longest = max(lines.size)
    side = longest + 2 * round(longest * 0.07)
    square = Image.new("L", (side, side), 0)
    square.paste(lines, ((side - lines.width) // 2, (side - lines.height) // 2))
    return square.resize((SIDE, SIDE), Image.Resampling.LANCZOS)


def icon(lines: Image.Image, size: int) -> Image.Image:
    thick = max(1, round(SIDE / size * LINE.get(size, 0.9)) | 1)
    tile = Image.new("L", (SIDE, SIDE), 0)
    ImageDraw.Draw(tile).rounded_rectangle((20, 20, SIDE - 20, SIDE - 20), 200, fill=255)
    picture = Image.new("RGBA", (SIDE, SIDE), (0, 0, 0, 0))
    picture.paste(Image.new("RGB", picture.size, BLACK), mask=tile)
    picture.paste(
        Image.new("RGB", picture.size, YELLOW), mask=lines.filter(ImageFilter.MaxFilter(min(thick, 15)))
    )
    return picture.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    lines = net()
    icon(lines, SIDE).save(OUT / "icon-taskbar.png")
    icon(lines, 64).save(OUT / "tray.png")
    icons = [icon(lines, size) for size in SIZES]
    icons[0].save(OUT / "void.ico", format="ICO", sizes=[(s, s) for s in SIZES], append_images=icons[1:])
    print(f"wrote void.ico, tray.png and icon-taskbar.png in {OUT}")


if __name__ == "__main__":
    main()
