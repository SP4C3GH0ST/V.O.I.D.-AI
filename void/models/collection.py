"""Every model on this PC in one list, whatever it does and whichever program runs it, with the place it lies in."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from void.models import fetch, gguf
from void.models.facts import Facts
from void.models.learned import Measured, worth_showing
from void.models.pc import Pc, slow
from void.models.shelf import ROLES, book
from void.models.tune import WINDOW
from void.personal.models import folder_for

KINDS = {
    "talk": "Language",
    "picture": "Pictures",
    "video": "Videos",
    "hearing": "Listening",
    "voice": "Speaking",
    "voiceprint": "Knowing voices",
    "search": "Finding in memory",
}


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    name: str
    path: str
    """The file, or the folder of a model with several."""
    size: int
    used_for: tuple[str, ...] = ()
    can: tuple[str, ...] = ()
    fits: str = ""
    """`card`, `shared`, `no`, or "" when that does not matter."""
    slow: bool = False
    """It lies on a slow drive."""
    licence: str = ""
    tuned: Mapping[str, Any] | None = None
    """What "Optimise" found out: speed, marks and the day."""
    optimise: bool = False
    """It can be measured."""


_LAYER = "application/vnd.ollama.image."
_NAME = re.compile(r"[\w.-]+")


def manifest(store: Path, name: str) -> Path | None:
    """Where Ollama wrote down which files a model consists of."""
    base, _, tag = name.partition(":")
    parts = base.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library", *parts]
    elif len(parts) == 2:
        parts = ["registry.ollama.ai", *parts]
    if not all(_NAME.fullmatch(p) and p.strip(".") for p in (*parts, tag or "latest")):
        return None
    return store.joinpath("manifests", *parts, tag or "latest")


def files_of(store: Path | None, name: str) -> dict[str, list[Path]]:
    """The files of a model in Ollama's store by what they are: model, projector, draft. Empty when unknown."""
    note = manifest(store, name) if store is not None else None
    if note is None or store is None:
        return {}
    try:
        layers = json.loads(note.read_text(encoding="utf-8")).get("layers") or []
        found: dict[str, list[Path]] = {}
        for layer in layers:
            what, held = str(layer["mediaType"]), str(layer["digest"])
            if what.startswith(_LAYER) and re.fullmatch(r"sha256:[0-9a-f]{64}", held):
                path = store / "blobs" / held.replace(":", "-")
                found.setdefault(what.removeprefix(_LAYER), []).append(path)
        return found
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def weights_of(store: Path | None, name: str) -> list[Path]:
    """The large files, which take the time to load."""
    found = files_of(store, name)
    return [p for what in ("model", "projector", "draft") for p in found.get(what, [])]


PER_LAYER = ".embedding_length_per_layer_input"
"""A model that says this has a table in which it looks up every word. It can be larger than all the rest."""


def resting_of(name: str) -> int:
    """Bytes of the model that stay on the drive while it works. 0 when its file cannot be read."""
    files = files_of(fetch.store(), name).get("model", [])
    try:
        return sum(gguf.resting(p) for p in files)
    except (OSError, gguf.NotGguf):
        return 0


def _abilities(facts: Facts | None) -> tuple[str, ...]:
    if facts is None or not facts.known:
        return ()
    told = {"tools": "uses tools", "vision": "sees pictures", "thinking": "thinks first"}
    return tuple(words for key, words in told.items() if key in facts.abilities)


def language(
    facts: Mapping[str, Facts | None],
    measured: Mapping[str, Measured],
    used: Mapping[str, str],
    pc: Pc,
    store: Path | None,
) -> list[Item]:
    """The models Ollama runs. `used`: kind of work to the model that does it."""
    items: list[Item] = []
    on_slow = slow(store) if store is not None else False
    for name, known in sorted(facts.items()):
        listed, talks = book(name), known is None or known.talks
        files = files_of(store, name).get("model", [])
        items.append(
            Item(
                id=name,
                kind="talk" if talks else "search",
                name=listed.name if listed else _spoken(name),
                path=str(files[0]) if files else str(store or ""),
                size=known.size if known else 0,
                used_for=tuple(ROLES[role] for role in ROLES if used.get(role) == name),
                can=_abilities(known),
                fits=known.fits(pc, WINDOW) if known else "",
                slow=on_slow,
                licence=(known.licence if known else "") or (listed.licence if listed else ""),
                tuned=worth_showing(measured.get(name)),
                optimise=talks and known is not None,
            )
        )
    return items


def _spoken(name: str) -> str:
    """`hf.co/maker/Some-Model-GGUF:Q4_K_M` as a person would say it."""
    base, _, tag = name.partition(":")
    short = re.sub(r"[-_]?gguf$", "", base.rsplit("/", 1)[-1], flags=re.IGNORECASE)
    return f"{short} ({tag})" if tag and tag != "latest" else short


def _bytes_in(folder: Path) -> int:
    try:
        return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    except OSError:
        return 0


def speech(uses: Mapping[str, str]) -> list[Item]:
    """What V.O.I.D. hears and speaks with. The program sets them up by itself, so they need no measuring.

    `uses`: the name of a speech recognition model to what it is taken for.
    """
    items: list[Item] = []
    heard = folder_for("whisper")
    if heard is not None and heard.is_dir():
        for note in sorted({*heard.glob("*/model.bin"), *heard.glob("*/snapshots/*/model.bin")}):
            home = note.parent
            name = re.sub(r"^models--.+?--(faster-)?(whisper-)?", "", home.relative_to(heard).parts[0])
            use = uses.get(name)
            items.append(
                Item(
                    id=f"hearing/{name}",
                    kind="hearing",
                    name=f"Whisper {name}",
                    path=str(home),
                    size=_bytes_in(home),
                    used_for=(use,) if use else (),
                    slow=slow(home),
                    licence="MIT",
                )
            )
    voice = folder_for("kokoro")
    if voice is not None and (spoken := voice / "kokoro-v1.0.onnx").is_file():
        size = sum(p.stat().st_size for p in (spoken, voice / "voices-v1.0.bin") if p.is_file())
        items.append(
            Item(
                id="voice/kokoro",
                kind="voice",
                name="Kokoro",
                path=str(voice),
                size=size,
                used_for=("Speaking",),
                slow=slow(voice),
                licence="Apache 2.0",
            )
        )
    known = folder_for("speaker")
    if known is not None and known.is_dir():
        for file in sorted(known.glob("*.onnx")):
            items.append(
                Item(
                    id=f"voiceprint/{file.stem}",
                    kind="voiceprint",
                    name=file.stem,
                    path=str(file),
                    size=file.stat().st_size,
                    used_for=("Telling voices apart",),
                    slow=slow(file),
                )
            )
    return items


def pictures(made: Iterable[Mapping[str, Any]], measured: Mapping[str, Measured]) -> list[Item]:
    """Those picture and video models that are here whole. `made`: the studio's own account of them."""
    items: list[Item] = []
    for m in made:
        if not m["folder"]:
            continue
        what = "Making videos" if m["kind"] == "video" else "Painting pictures"
        items.append(
            Item(
                id=m["id"],
                kind=m["kind"],
                name=m["name"],
                path=m["folder"],
                size=m["size"],
                used_for=(what,) if m["used"] else ("Changing a finished picture",) if m.get("edits") else (),
                fits="card" if m["fits"] else "shared",
                slow=m["slow"],
                licence=m["licence"],
                tuned=worth_showing(measured.get(m["id"])),
                optimise=bool(m["ready"] and m["allowed"]),
            )
        )
    return items
