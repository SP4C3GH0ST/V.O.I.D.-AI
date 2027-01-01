"""Build taskbar / shortcut icons from the shipping neural-brain PNG.

Source: apps/desktop/assets/_taskbar_source.png, or the picture it was copied from. It is a stock picture that may not
be passed on as a file, so it is not in the repository: see docs/THIRD_PARTY.md.

Fits the full picture in the square — never crops the sides.
Does not touch the in-app yellow window brand (icon.png) — only void.ico + tray.png.

Usage: uv run python scripts/make_taskbar_icon.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "apps" / "desktop" / "assets"
SRC_CANDIDATES = [
    OUT / "_taskbar_source.png",
    ROOT / "pngtree-digital-neural-network-brain-structure-png-image_16209524.png",
]


def _fit_square(mesh: Image.Image, *, margin: float = 0.14) -> Image.Image:
    """Contain the full visible image in a square — never crop."""
    bbox = mesh.getbbox()
    content = mesh.crop(bbox) if bbox else mesh
    w, h = content.size
    if w <= 0 or h <= 0:
        raise SystemExit("empty image after alpha punch")
    inner = max(w, h)
    pad = max(8, round(inner * margin))
    side = inner + 2 * pad
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(content, ((side - w) // 2, (side - h) // 2), content)
    return canvas


def main() -> None:
    src = next((p for p in SRC_CANDIDATES if p.is_file()), None)
    if src is None:
        raise SystemExit("taskbar source PNG missing")
    OUT.mkdir(parents=True, exist_ok=True)
    local = OUT / "_taskbar_source.png"
    if src.resolve() != local.resolve():
        shutil.copy(src, local)

    im = Image.open(src).convert("RGBA")
    arr = np.asarray(im).astype(np.float32)
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    alpha = np.where(lum > 8, 255, np.where(lum > 2, ((lum - 2) / 6 * 255), 0)).astype(np.uint8)
    # Preserve source RGB (colored brain PNG) with punched alpha.
    mesh = Image.fromarray(np.dstack([arr[..., :3].astype(np.uint8), alpha]), "RGBA")
    master = _fit_square(mesh, margin=0.20).resize((1024, 1024), Image.Resampling.LANCZOS)
    r, g, b, a = master.split()
    master = Image.merge("RGBA", (r, g, b, a.filter(ImageFilter.MaxFilter(3))))

    master.save(OUT / "icon-taskbar.png")
    master.resize((64, 64), Image.Resampling.LANCZOS).save(OUT / "tray.png")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    icons = [master.resize(s, Image.Resampling.LANCZOS) for s in sizes]
    icons[0].save(OUT / "void.ico", format="ICO", sizes=sizes, append_images=icons[1:])
    print(f"wrote {OUT / 'void.ico'} + tray.png from {src.name} (full fit)")


if __name__ == "__main__":
    main()
