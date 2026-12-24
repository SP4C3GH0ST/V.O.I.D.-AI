"""Build the desktop face from USC ICT-FaceKit (MIT), a face model made from light-stage scans of real people.

    git clone https://github.com/ICT-VGL/ICT-FaceKit references/ICT-FaceKit   (commit da5f95a)
    uv run python scripts/build_head.py

Writes apps/desktop/src/core/head.bin: one invented person (a mix of the model's shape components, not a scan of
anybody) with the expression shapes the face uses. Layout, little-endian:

    u32 header length, JSON header padded with spaces to 4 bytes, then the arrays it lists, each padded to 4 bytes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "references" / "ICT-FaceKit" / "FaceXModel"
TARGET = ROOT / "apps" / "desktop" / "src" / "core" / "head.bin"

# Inclusive vertex ranges from the model's README.
PARTS = {
    "skin": [(0, 11247), (13294, 14061)],
    "mouth": [(11248, 13293)],
    "gums": [(14062, 17038)],
    "teeth": [(17039, 21450)],
    "eyeL": [(21451, 23020)],
    "eyeR": [(23021, 24590)],
}
BOTH = ("L", "R")
SHAPES: dict[str, list[str]] = {
    "jawOpen": ["jawOpen"],
    "mouthClose": ["mouthClose"],
    "funnel": ["mouthFunnel"],
    "pucker": ["mouthPucker"],
    "rollLower": ["mouthRollLower"],
    "rollUpper": ["mouthRollUpper"],
    **{
        short: [f"{name}_{side}" for side in BOTH]
        for short, name in {
            "smile": "mouthSmile",
            "frown": "mouthFrown",
            "stretch": "mouthStretch",
            "lowerDown": "mouthLowerDown",
            "upperUp": "mouthUpperUp",
            "press": "mouthPress",
            "dimple": "mouthDimple",
            "browInnerUp": "browInnerUp",
            "browOuterUp": "browOuterUp",
            "browDown": "browDown",
            "cheekSquint": "cheekSquint",
            "squint": "eyeSquint",
            "wide": "eyeWide",
            "blink": "eyeBlink",
            "lookUp": "eyeLookUp",
            "lookDown": "eyeLookDown",
        }.items()
    },
    "lookLeft": ["eyeLookOut_L", "eyeLookIn_R"],
    "lookRight": ["eyeLookIn_L", "eyeLookOut_R"],
}
# Chosen by eye among random mixes; see `--seed`.
SEED = 5
STRENGTH = 0.75


# Landmarks (Multi-PIE numbering) from the model's README.
MARKS = {
    "browR": [268, 493, 1914, 2044, 1401],
    "browL": [3615, 4240, 4114, 2734, 2509],
    "upperLidR": [1507, 1542, 1537, 1528],
    "upperLidL": [3742, 3751, 3756, 3721],
    "lowerLidR": [1507, 1511, 1518, 1528],
    "lowerLidL": [3742, 3732, 3725, 3721],
}
LIPS = [5708, 5695, 2081, 0, 4275, 6200, 6213, 6346, 6461, 5518, 5957, 5841]


def lip_mask(base: np.ndarray) -> np.ndarray:
    """1 on the lips, 0 on the skin around them, from the outline seen from the front."""
    p = base[LIPS][:, :2]
    ring: list[np.ndarray] = []
    for i in range(len(p)):
        a, b, c, d = (p[(i + k) % len(p)] for k in (-1, 0, 1, 2))
        for t in np.linspace(0, 1, 8, endpoint=False):
            ring.append(
                0.5
                * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3)
            )
    outline = np.array(ring)
    x, y = base[:, 0], base[:, 1]
    inside = np.zeros(len(base), dtype=bool)
    nearest = np.full(len(base), np.inf)
    for (x0, y0), (x1, y1) in zip(outline, np.roll(outline, -1, axis=0), strict=True):
        crosses = (y0 > y) != (y1 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            inside ^= crosses & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
        along = np.clip(
            ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / ((x1 - x0) ** 2 + (y1 - y0) ** 2), 0, 1
        )
        nearest = np.minimum(nearest, np.hypot(x - x0 - along * (x1 - x0), y - y0 - along * (y1 - y0)))
    signed = np.where(inside, nearest, -nearest)
    mask: np.ndarray = np.clip(signed / 0.022 + 0.45, 0, 1) * (base[:, 2] > base[LIPS][:, 2].min() - 0.15)
    return mask


def vertices(name: str) -> np.ndarray:
    with (SOURCE / f"{name}.obj").open(encoding="ascii", errors="ignore") as f:
        rows = [line.split()[1:4] for line in f if line.startswith("v ")]
    return np.array(rows, dtype=np.float64)


def triangles() -> np.ndarray:
    out: list[tuple[int, int, int]] = []
    with (SOURCE / "generic_neutral_mesh.obj").open(encoding="ascii", errors="ignore") as f:
        for line in f:
            if line.startswith("f "):
                c = [int(p.split("/")[0]) - 1 for p in line.split()[1:]]
                out.extend((c[0], c[i], c[i + 1]) for i in range(1, len(c) - 1))
    return np.array(out, dtype=np.int64)


def identity(neutral: np.ndarray, seed: int, strength: float) -> np.ndarray:
    if strength == 0:
        return np.zeros_like(neutral)
    rng = np.random.default_rng(seed)
    weights = rng.normal(size=30) * strength
    return sum(w * (vertices(f"identity{i:03d}") - neutral) for i, w in enumerate(weights))  # type: ignore[return-value]


def build(seed: int, strength: float, target: Path) -> None:
    neutral = vertices("generic_neutral_mesh")
    base = neutral + identity(neutral, seed, strength)
    faces = triangles()
    face = base[:9409]
    centre, scale = (face.max(axis=0) + face.min(axis=0)) / 2, 2 / np.ptp(face[:, 1])
    base = (base - centre) * scale

    keep = np.concatenate([np.arange(a, b + 1) for ranges in PARTS.values() for a, b in ranges])
    where = np.full(len(base), -1)
    where[keep] = np.arange(len(keep))
    marks = {name: base[index].round(4).tolist() for name, index in MARKS.items()}
    header: dict[str, object] = {"count": len(keep), "arrays": {}, "parts": {}, "shapes": {}, "marks": marks}
    arrays: list[tuple[str, np.ndarray]] = [
        ("position", base[keep].astype("<f4")),
        ("lips", lip_mask(base)[keep].astype("<f4")),
    ]
    for part, ranges in PARTS.items():
        inside = np.zeros(len(base), dtype=bool)
        for a, b in ranges:
            inside[a : b + 1] = True
        arrays.append((part, where[faces[inside[faces].all(axis=1)]].astype("<u2")))
        header["parts"][part] = len(arrays[-1][1]) * 3  # type: ignore[index]
    for shape, names in SHAPES.items():
        delta = sum((vertices(n) - neutral for n in names), np.zeros_like(neutral))[keep] * scale
        moved = np.flatnonzero(np.abs(delta).max(axis=1) > 2e-4)
        step = float(np.abs(delta).max()) / 32767
        header["shapes"][shape] = {"step": step, "count": len(moved)}  # type: ignore[index]
        arrays.append((f"{shape}.index", moved.astype("<u2")))
        arrays.append((f"{shape}.delta", np.rint(delta[moved] / step).astype("<i2")))
    offset, chunks = 0, []
    for name, a in arrays:
        data = a.tobytes()
        header["arrays"][name] = [offset, a.size]  # type: ignore[index]
        data += b"\0" * (-len(data) % 4)
        chunks.append(data)
        offset += len(data)
    text = json.dumps(header, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    target.write_bytes(len(text).to_bytes(4, "little") + text + b"".join(chunks))
    print(f"{target}: {target.stat().st_size / 1e6:.1f} MB, {len(keep)} vertices")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args:  # seed strength target: try another person
        build(int(args[0]), float(args[1]), Path(args[2]))
    else:
        build(SEED, STRENGTH, TARGET)
