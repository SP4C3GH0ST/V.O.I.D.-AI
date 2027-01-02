"""A small copy of how the library of Ollama looks, with invented models: `python tests/model_library.py <folder>`.

For tests of scripts/new-models.ps1, which then asks nobody on the internet.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

SEES = ("vision", "tools", "thinking")
# Newest first, as in the library: name, abilities and sizes, downloads, days since the last change, and what it is for.
MODELS: tuple[tuple[str, tuple[str, ...], str, int, str], ...] = (
    (
        "aurora-3",
        (*SEES, "9b", "27b"),
        "900.5K",
        20,
        "Aurora 3 is made for everyday work, coding &amp; agents \U0001f426",
    ),
    ("far-away", (*SEES, "cloud"), "3M", 20, "A large model for coding that runs somewhere else."),
    ("medbot", (*SEES, "9b"), "900K", 20, "A model for clinical work."),
    ("tiny-new", (*SEES, "1b"), "900K", 20, "A very small model for coding."),
    ("rare", (*SEES, "9b"), "3,211", 20, "Nobody has tried this model for coding yet."),
    ("codesmith", ("tools", "12b"), "700K", 40, "For software development."),
    ("aurora-2.5", (*SEES, "9b", "27b"), "8M", 60, "Aurora 2.5 is made for everyday work and coding."),
    ("stale", (*SEES, "9b"), "5M", 700, "A model for coding from long ago."),
    ("words-only", ("9b",), "5M", 30, "A model for coding that uses no tools."),
    *((f"vectors-{n}", ("embedding", "2b"), "5M", 30, "Turns text into numbers.") for n in range(12)),
    ("gemma4", (*SEES, "e4b", "12b"), "33M", 90, "Gemma 4."),
    ("gpt-oss", ("tools", "20b"), "17M", 90, "gpt-oss."),
    ("qwen3", ("tools", "8b", "14b"), "50M", 90, "Qwen3."),
    ("older", (*SEES, "9b"), "40M", 30, "Out before all that V.O.I.D. was tried with, and for coding."),
)
SIZES = {"aurora-3.9b": 6.1, "aurora-3.27b": 17.0, "aurora-2.5.9b": 6.0, "codesmith.12b": 7.9}
LICENCES = {
    "aurora-3": "  Apache License\n Version 2.0, January 2004",
    "codesmith": "Codesmith Community Terms",
}


def page() -> str:
    def label(text: str) -> str:
        return f'<span  class="inline-flex items-center px-2">{text}</span>'

    def item(name: str, labels: tuple[str, ...], pulls: str, days: int, about: str) -> str:
        day = datetime.now(UTC) - timedelta(days=days)
        return f"""<li  class="flex items-baseline border-b py-6"><a href="/library/{name}" class="group">
            <p class="max-w-lg break-words text-md">{about}</p>{"".join(map(label, labels))}
            <span >{pulls}</span>
            <span class="hidden sm:flex">&nbsp;Pulls</span>
            <span class="flex items-center" title="{day:%b} {day.day}, {day.year} 4:00 PM UTC"></span></a></li>"""

    return "<html><ul>" + "\n".join(item(*m) for m in MODELS) + "</ul></html>"


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "library.html").write_text(page(), encoding="utf-8")
    for name, size in SIZES.items():
        layers: list[dict[str, object]] = [
            {
                "mediaType": "application/vnd.ollama.image.model",
                "digest": "sha256:1",
                "size": int(size * 1e9),
            },
            {"mediaType": "application/vnd.ollama.image.draft", "digest": "sha256:2", "size": 10**12},
            {"mediaType": "application/vnd.ollama.image.license", "digest": "sha256:3", "size": 10},
        ]
        (folder / f"{name}.json").write_text(json.dumps({"layers": layers}), encoding="utf-8")
    for name, text in LICENCES.items():
        (folder / f"{name}.licence.txt").write_text(text, encoding="utf-8")
    return folder


if __name__ == "__main__":
    write(Path(sys.argv[1]))
