"""Where the files of the picture and video models are on this PC, and bringing them into V.O.I.D.'s own folder.

A model that another program already downloaded is used where it lies. Only the owner moves it.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from void.models.pc import fixed_drives, free, slow
from void.models.pc import volume as _volume
from void.personal import models
from void.pictures.catalog import Kind, Part, PictureModel, Role

log = logging.getLogger("void.pictures")

Progress = Callable[[int, int], None]
"""Bytes done, bytes in all. Raising from it stops the work."""
SPARE = 2 * 1024**3
"""Left free on a drive after a model was put there."""
_CHUNK = 8 * 1024 * 1024


class LibraryError(Exception):
    """What went wrong, in words for the owner."""


@dataclass(frozen=True)
class Found:
    folder: Path
    """Where most of it lies. A part it shares with another model can lie beside that one."""
    parts: dict[Role, Path]
    complete: bool


FOLDERS: dict[Kind, str] = {"picture": "image", "video": "video"}


def own_folder(kind: Kind = "picture") -> Path | None:
    """The folder chosen for these models under Settings, Models."""
    chosen = models.load_models().get(FOLDERS[kind]) or ""
    return Path(chosen) if chosen else None


def _from_comfy() -> Iterator[Path]:
    """The model folders that ComfyUI's own desktop app wrote down."""
    roaming = os.environ.get("APPDATA")
    if not roaming:
        return
    for note in Path(roaming).glob("Comfy*/*model_paths.yaml"):
        try:
            text = note.read_text(encoding="utf-8")
        except OSError:
            continue
        for match in re.finditer(r"^\s*base_path:\s*['\"]?(.+?)['\"]?\s*$", text, re.MULTILINE):
            yield Path(match.group(1))


def places() -> list[Path]:
    """Folders worth looking in, V.O.I.D.'s own first."""
    listed = [own for kind in FOLDERS if (own := own_folder(kind)) is not None]
    for name in FOLDERS.values():
        listed += [root / name for root in models.candidates()]
        listed.append(models._data_dir() / "models" / name)
    listed += models.more_places()
    listed += _from_comfy()
    seen: list[Path] = []
    for place in listed:
        if place not in seen and place.is_dir():
            seen.append(place)
    return seen


def _part_in(folder: Path, part: Part) -> Path | None:
    for path in (
        folder / part.folder / part.name,
        folder / "models" / part.folder / part.name,
        folder / part.name,
    ):
        try:
            # A link only points at a copy, which is found where it lies.
            if not path.is_symlink() and path.stat().st_size == part.size:
                return path
        except OSError:
            continue
    return None


def look_in(folder: Path, model: PictureModel) -> Found:
    parts = {p.role: path for p in model.parts if (path := _part_in(folder, p)) is not None}
    return Found(folder, parts, len(parts) == len(model.parts))


def find(model: PictureModel) -> Found | None:
    """The best copy on this PC: complete, and on a fast drive before a slow one."""
    copies = [found for place in places() if (found := look_in(place, model)).parts]
    if not copies:
        return None
    copies.sort(
        key=lambda f: (not f.complete, -sum(p.stat().st_size for p in f.parts.values()), slow(f.folder))
    )
    best = copies[0]
    if best.complete:
        return best
    parts = dict(best.parts)
    for other in copies[1:]:
        # Models share parts: what another one brought along is not fetched again.
        for role, path in other.parts.items():
            parts.setdefault(role, path)
    return Found(best.folder, parts, len(parts) == len(model.parts))


def screen() -> tuple[int, int] | None:
    """The main screen, for a wallpaper that fits it."""
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    width, height = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    return (width, height) if width > 0 and height > 0 else None


def targets(found: Found | None, model: PictureModel) -> list[Path]:
    """Folders of V.O.I.D.'s own that can take the model, best first: fast drives, and no copying when it is here."""
    name = FOLDERS[model.kind]
    options = [root / name for root in models.candidates()]
    options.append(models._data_dir() / "models" / name)
    if found is not None and found.folder.drive:
        options.insert(0, Path(f"{found.folder.drive}/") / "VOID models" / name)
    covered = {_volume(option) for option in options}
    options += [d / "VOID models" / name for d in fixed_drives() if _volume(d) not in covered]
    fitting: list[Path] = []
    room = model.size + SPARE
    if found is not None and not found.complete:
        # Only the rest is fetched. What is here stays where it lies.
        room -= sum(p.size for p in model.parts if p.role in found.parts)
    for option in options:
        here = found is not None and _volume(option) == _volume(found.folder)
        needs = 0 if here and found is not None and found.complete else room
        if option not in fitting and free(option) >= needs:
            fitting.append(option)
    return sorted(fitting, key=slow)


def digest(path: Path, progress: Progress | None = None, done: int = 0, total: int = 0) -> str:
    seen = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(_CHUNK):
            seen.update(block)
            done += len(block)
            if progress is not None:
                progress(done, total)
    return seen.hexdigest()


def bring(found: Found, to: Path, progress: Progress, model: PictureModel, *, keep: bool = False) -> Found:
    """Move the model's files into `to`. Each original goes only after its copy was checked, so none is ever lost.

    `keep` leaves the originals: a second copy on a fast drive is what the engine then reads.
    """
    done, total = 0, sum(p.size for p in model.parts if p.role in found.parts)
    same = _volume(to) == _volume(found.folder)
    if (keep or not same) and free(to) < total + SPARE:
        raise LibraryError(f"There is not enough room on {to.drive or to}.")
    for part in model.parts:
        source = found.parts.get(part.role)
        if source is None:
            continue
        target = to / part.folder / part.name
        if source == target:
            done += part.size
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if same and not keep:
                os.replace(source, target)
                done += part.size
                progress(done, total)
                continue
            copy = target.with_name(target.name + ".part")
            try:
                with source.open("rb") as old, copy.open("wb") as new:
                    at = done
                    while block := old.read(_CHUNK):
                        new.write(block)
                        at += len(block)
                        progress(at, total)
                if digest(copy) != part.sha256:
                    raise LibraryError(f"The copy of {part.name} was not right, so nothing was removed.")
                os.replace(copy, target)
            finally:
                copy.unlink(missing_ok=True)
            if not keep:
                source.unlink()
            done += part.size
        except PermissionError as e:
            raise LibraryError(f"{part.name} is in use by another program. Close it and try again.") from e
        except OSError as e:
            raise LibraryError(f"{part.name} could not be moved: {e.strerror or type(e).__name__}.") from e
    if not keep:
        models.save_models({FOLDERS[model.kind]: str(to)})
    return look_in(to, model)
