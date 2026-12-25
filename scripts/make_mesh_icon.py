"""Build VOID mesh-brain marks (two variants).

- icon.png (+ public favicon): neon yellow mesh for the in-app window brand — full brain, no crop
- void.ico + tray.png: black mesh — taskbar, tray, Desktop/Start shortcuts (full brain)

Do not use make_icons.py for the app mark (that rebuilds the old procedural gold brain).

Usage: uv run python scripts/make_mesh_icon.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "apps" / "desktop" / "assets"
PUB = ROOT / "apps" / "desktop" / "public"
DIST = ROOT / "apps" / "desktop" / "dist"
SRC_CANDIDATES = [
    OUT / "_mesh_source.jpg",
    Path(r"C:\Users\pc\.cursor\projects\d-Personal-AI\assets\void-brain-icon.jpg"),
]


def _load_src() -> tuple[Path, np.ndarray]:
    src = next((p for p in SRC_CANDIDATES if p.is_file()), None)
    if src is None:
        raise SystemExit("mesh source missing — expected _mesh_source.jpg or void-brain-icon.jpg")
    arr = np.asarray(Image.open(src).convert("RGBA")).astype(np.float32)
    return src, arr


def _luminance(arr: np.ndarray) -> np.ndarray:
    return 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]


def _fit_square(mesh: Image.Image, *, margin: float = 0.12) -> Image.Image:
    """Contain the full visible brain in a square — never crop left/right/top/bottom."""
    bbox = mesh.getbbox()
    content = mesh.crop(bbox) if bbox else mesh
    w, h = content.size
    if w <= 0 or h <= 0:
        return Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    # Square large enough for the whole silhouette, plus margin so OS chrome cannot clip edges.
    inner = max(w, h)
    pad = max(8, int(round(inner * margin)))
    side = inner + 2 * pad
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(content, ((side - w) // 2, (side - h) // 2), content)
    return canvas


def yellow_window(arr: np.ndarray) -> Image.Image:
    """Neon yellow mesh for the window brand — full brain fitted, sides intact."""
    lum = _luminance(arr)
    # Keep faint outer strands so the silhouette is not eaten before fit.
    alpha = np.where(lum > 28, 255, np.where(lum > 14, ((lum - 14) / 14 * 200), 0)).astype(np.uint8)
    a = Image.fromarray(alpha, "L")
    a = a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MaxFilter(3))
    alpha = np.array(a)
    alpha = np.maximum(alpha, np.where(lum > 80, 255, 0).astype(np.uint8))
    rgb = arr[..., :3].astype(np.uint8)
    mesh = Image.fromarray(np.dstack([rgb, alpha]), "RGBA")
    return _fit_square(mesh, margin=0.20).resize((1024, 1024), Image.Resampling.LANCZOS)


def black_taskbar(arr: np.ndarray) -> Image.Image:
    """Black wire mesh — taskbar / tray / shortcuts (full brain fitted)."""
    lum = _luminance(arr)
    alpha = np.where(lum > 18, 255, np.where(lum > 8, ((lum - 8) / 10 * 255), 0)).astype(np.uint8)
    mesh = Image.fromarray(np.dstack([np.zeros((*alpha.shape, 3), np.uint8), alpha]), "RGBA")
    mesh = mesh.filter(ImageFilter.MaxFilter(5))
    return _fit_square(mesh, margin=0.20).resize((1024, 1024), Image.Resampling.LANCZOS)


def _write_ico(master: Image.Image, path: Path) -> None:
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    icons = [master.resize(s, Image.Resampling.LANCZOS) for s in sizes]
    icons[0].save(path, format="ICO", sizes=sizes, append_images=icons[1:])


def main() -> None:
    src, arr = _load_src()
    OUT.mkdir(parents=True, exist_ok=True)
    PUB.mkdir(parents=True, exist_ok=True)

    local = OUT / "_mesh_source.jpg"
    if src.resolve() != local.resolve():
        shutil.copy(src, local)

    window = yellow_window(arr)
    taskbar = black_taskbar(arr)

    window.save(OUT / "icon.png")
    taskbar.resize((64, 64), Image.Resampling.LANCZOS).save(OUT / "tray.png")
    _write_ico(taskbar, OUT / "void.ico")

    shutil.copy(OUT / "icon.png", PUB / "icon.png")
    _write_ico(window, PUB / "favicon.ico")

    if DIST.is_dir():
        shutil.copy(OUT / "icon.png", DIST / "icon.png")
        shutil.copy(PUB / "favicon.ico", DIST / "favicon.ico")

    for name in ("_preview_window.png", "_preview_taskbar.png", "_preview_dark.png", "_preview_light.png"):
        (OUT / name).unlink(missing_ok=True)

    print(f"window brand:  {OUT / 'icon.png'}  (yellow, full)")
    print(f"taskbar/shortcut: {OUT / 'void.ico'} + tray.png  (black, full)")


if __name__ == "__main__":
    main()
