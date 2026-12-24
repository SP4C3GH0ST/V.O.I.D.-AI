"""Generate VOID's original tray and window icons (procedural PNGs, no third-party art).

Usage: uv run python scripts/make_icons.py
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "apps" / "desktop" / "assets"


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def icon(size: int) -> bytes:
    centre = (size - 1) / 2
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d = math.hypot(x - centre, y - centre) / (size / 2)
            core = max(0.0, 1 - d / 0.55)
            ring = max(0.0, 1 - abs(d - 0.78) / 0.09)
            alpha = min(1.0, core * 1.4 + ring * 0.9)
            row += bytes([int(40 + 180 * core), int(170 + 80 * core), 255, int(255 * alpha)])
        rows.append(bytes(row))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + _chunk(b"IEND", b"")
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tray.png").write_bytes(icon(32))
    (OUT / "icon.png").write_bytes(icon(256))


if __name__ == "__main__":
    main()
