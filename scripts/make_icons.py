"""Generate VOID brain icons (legacy procedural path — DO NOT use for the app mark).

The shipping favicon is the wireframe mesh brain from scripts/make_mesh_icon.py.
This script only rebuilds splash/frames for the old organic gold brain.

Usage: uv run python scripts/make_icons.py
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "apps" / "desktop" / "assets"
FRAMES = 24
RENDER = 512
GOLD = np.array([1.0, 0.66, 0.2])
DEEP = np.array([0.5, 0.17, 0.02])
CYAN = np.array([0.25, 0.88, 1.0])

Array = np.ndarray


def _ellipsoid(p: Array, c: tuple[float, ...], r: tuple[float, ...]) -> Array:
    q = p - np.array(c)
    k0 = np.linalg.norm(q / np.array(r), axis=-1)
    k1 = np.linalg.norm(q / np.array(r) ** 2, axis=-1)
    return np.asarray(k0 * (k0 - 1) / np.maximum(k1, 1e-9))


def _union(a: Array, b: Array, k: float) -> Array:
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.asarray(np.minimum(a, b) - h * h * k / 4)


def _cerebrum(p: Array) -> Array:
    d = _ellipsoid(p, (0.27, 0.12, -0.02), (0.5, 0.64, 0.98))
    d = _union(d, _ellipsoid(p, (0.24, 0.08, 0.58), (0.4, 0.48, 0.47)), 0.12)
    d = _union(d, _ellipsoid(p, (0.23, 0.02, -0.68), (0.37, 0.43, 0.4)), 0.12)
    return _union(d, _ellipsoid(p, (0.5, -0.36, 0.2), (0.24, 0.23, 0.56)), 0.05)


def _cerebellum(p: Array) -> Array:
    return _ellipsoid(p, (0, -0.52, -0.66), (0.56, 0.27, 0.36))


def _stem(p: Array) -> Array:
    t = np.clip((-0.3 - p[..., 1]) / 0.85, 0, 1)
    d = np.hypot(p[..., 0], p[..., 2] + 0.22 + 0.2 * t) - (0.17 - 0.07 * t)
    return np.asarray(np.maximum(np.maximum(d, -1.05 - p[..., 1]), p[..., 1] + 0.25))


def _noise(p: Array) -> Array:
    """Smooth value noise on a fixed random lattice."""
    grid = np.random.default_rng(1977).random((32, 32, 32))
    i = np.floor(p).astype(int)
    f = p - i
    f = f * f * f * (f * (f * 6 - 15) + 10)
    total = np.zeros(p.shape[:-1])
    for corner in np.ndindex(2, 2, 2):
        c = np.array(corner)
        weight = np.prod(np.where(c == 1, f, 1 - f), axis=-1)
        j = (i + c) % 32
        total += weight * grid[j[..., 0], j[..., 1], j[..., 2]]
    return total


def _smoothstep(a: float, b: float, x: Array) -> Array:
    t = np.clip((x - a) / (b - a), 0, 1)
    return np.asarray(t * t * (3 - 2 * t))


def _surface(coarse: bool) -> tuple[Array, Array, Array, Array]:
    """Mask, light, folds and position of the brain facing the viewer. `coarse` has fewer, bolder folds."""
    axis = (np.arange(RENDER) + 0.5) / RENDER * 2 - 1
    # Tighter crop so the brain fills the icon (readable on dark taskbars).
    px, py = np.meshgrid(-axis * 0.98, -axis * 0.98 - 0.08)
    depth = np.full(px.shape, 1.3)
    part = np.zeros(px.shape, dtype=int)
    for _ in range(70):
        p = np.stack([depth, py, px], axis=-1)
        fields = np.stack([_cerebrum(p), _cerebellum(p), _stem(p)])
        part = np.argmin(fields, axis=0)
        depth = depth - np.min(fields, axis=0) * 0.8
    mask = (np.min(fields, axis=0) < 0.01) & (depth > -1.3)
    p = np.stack([depth, py, px], axis=-1)

    scale, waves = (1.7, 9.0) if coarse else (2.4, 13.0)
    warped = p + 0.22 * np.stack([_noise(p * 3 + k) for k in (7.0, 19.0, 31.0)], axis=-1)
    cortex = np.abs(np.sin(_noise(warped * scale + 5) * waves))
    leaves = np.abs(np.sin(p[..., 1] * (22 if coarse else 38) + p[..., 2] * 8))
    top = np.choose(part, [_smoothstep(0, 0.7, cortex), _smoothstep(0, 0.8, leaves), np.full(px.shape, 0.6)])

    height = np.where(mask, depth + 0.05 * top, 0)
    gy, gx = np.gradient(height, 2.4 / RENDER)
    normal = np.stack([-gx, gy, np.ones_like(gx)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    key = np.clip(normal @ (np.array([-0.45, 0.65, 0.6]) / math.hypot(0.45, 0.65, 0.6)), 0, 1)
    return mask, key, top, p


def _frame(surface: tuple[Array, Array, Array, Array], phase: float) -> Image.Image:
    """One moment of the loop: a band of cyan activity sweeps from forehead to back; phase 0 equals phase 1."""
    mask, key, top, p = surface
    along = (1.05 - p[..., 2]) / 2.1 + 0.12 * p[..., 1]
    distance = np.abs((along - phase + 0.5) % 1 - 0.5)
    wave = np.exp(-((distance / 0.13) ** 2))
    breath = 0.92 + 0.08 * math.sin(phase * 2 * math.pi)
    light = ((0.2 + 0.9 * key) * (0.25 + 0.75 * top) * breath)[..., None]
    color = DEEP * (1 - top[..., None]) * 0.7 + GOLD * light
    active = (wave * (0.35 + 0.65 * top))[..., None]
    color = color * (1 - 0.8 * active) + CYAN * active * (0.55 + 0.7 * key[..., None])
    rgba = np.dstack([np.clip(color, 0, 1), mask.astype(float)])
    brain = Image.fromarray((rgba * 255).astype(np.uint8), "RGBA")

    alpha = brain.getchannel("A")
    glow = Image.new("RGBA", brain.size, (70, 200, 255, 0))
    glow.putalpha(alpha.filter(ImageFilter.GaussianBlur(RENDER // 26)).point(lambda a: int(a * 0.55)))
    # A dark edge keeps the shape readable on light taskbars and wallpapers.
    edge = Image.new("RGBA", brain.size, (5, 12, 20, 0))
    edge.putalpha(alpha.filter(ImageFilter.MaxFilter(RENDER // 64 * 2 + 1)))
    return Image.alpha_composite(Image.alpha_composite(glow, edge), brain)


def _resize(image: Image.Image, size: int) -> Image.Image:
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fine, bold = _surface(coarse=False), _surface(coarse=True)
    still = 0.42
    large, small = _frame(fine, still), _frame(bold, still)
    # 512 window/favicon mark; 48 tray so the shape stays clear when scaled down.
    _resize(large, 512).save(OUT / "icon.png")
    _resize(small, 48).save(OUT / "tray.png")
    sizes = [256, 128, 64, 48, 32, 24, 16]
    images = [_resize(large if s > 48 else small, s) for s in sizes]
    images[0].save(OUT / "void.ico", sizes=[(s, s) for s in sizes], append_images=images[1:])
    # Browser tab favicon (index.html links public/favicon.ico via Vite publicDir).
    public = OUT.parent / "public"
    public.mkdir(parents=True, exist_ok=True)
    images[0].save(public / "favicon.ico", sizes=[(s, s) for s in sizes], append_images=images[1:])
    _resize(large, 512).save(OUT.parent / "public" / "icon.png")

    # One strip per use; the desktop shell cuts it into square frames.
    strip = Image.new("RGBA", (48 * FRAMES, 48))
    splash = []
    for i in range(FRAMES):
        strip.paste(_resize(_frame(bold, i / FRAMES), 48), (48 * i, 0))
        card = Image.new("RGBA", (200, 200), (5, 7, 10, 255))
        card.alpha_composite(_resize(_frame(fine, i / FRAMES), 200))
        splash.append(card.convert("RGB").quantize(128))
    strip.save(OUT / "icon-frames.png", optimize=True)
    splash[0].save(OUT / "splash.gif", save_all=True, append_images=splash[1:], duration=90, loop=0)


if __name__ == "__main__":
    main()
