"""Windows OCR for on-screen labels. Used when an app does not expose named controls."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

_PS1 = Path(__file__).with_name("ocr_win.ps1")


@dataclass(frozen=True)
class OcrLine:
    x: int
    y: int
    w: int
    h: int
    text: str

    @property
    def cx(self) -> int:
        return self.x + max(1, self.w) // 2

    @property
    def cy(self) -> int:
        return self.y + max(1, self.h) // 2


def read_lines(image_path: Path) -> list[OcrLine]:
    """OCR a screenshot. Coordinates are pixels in that image, origin top-left."""
    if not image_path.is_file():
        return []
    try:
        done = subprocess.run(  # noqa: S603
            [  # noqa: S607 - Windows' own PowerShell
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(_PS1),
                "-Path",
                str(image_path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    lines: list[OcrLine] = []
    for raw in (done.stdout or "").splitlines():
        if "|" not in raw:
            continue
        box, text = raw.split("|", 1)
        parts = box.split(",")
        if len(parts) != 4:
            continue
        try:
            x, y, w, h = (int(float(p)) for p in parts)
        except ValueError:
            continue
        label = text.strip()
        if label:
            lines.append(OcrLine(x, y, w, h, label))
    return lines


def find_label(lines: list[OcrLine], *needles: str) -> OcrLine | None:
    """First OCR line whose text contains any needle, ignoring case and OCR slips."""
    wants = [n.casefold() for n in needles if n]
    for line in lines:
        hay = "".join(ch for ch in line.text.casefold() if ch.isalnum() or ch.isspace())
        compact = hay.replace(" ", "")
        for needle in wants:
            n = needle.replace(" ", "")
            if needle in hay or n in compact:
                return line
            # Common OCR slips: Dynamic → Pyoamic, AmbientSync → Ambient5ync
            if n[:4] and n[:4] in compact and n[-3:] in compact:
                return line
    return None
