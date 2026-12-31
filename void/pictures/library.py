"""Where the files of the picture model are on this PC, and bringing them into V.O.I.D.'s own model folder.

A model that another program already downloaded is used where it lies. Only the owner moves it.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import re
import shutil
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from void.personal import models
from void.pictures.catalog import MODEL, Part, PictureModel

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
    parts: dict[str, Path]

    @property
    def complete(self) -> bool:
        return len(self.parts) == len(MODEL.parts)


def own_folder() -> Path | None:
    """The folder chosen for pictures under Settings, Model folders."""
    chosen = models.load_models().get("image") or ""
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
    listed: list[Path] = []
    if (own := own_folder()) is not None:
        listed.append(own)
    listed += [root / "image" for root in models.candidates()]
    listed.append(models._data_dir() / "models" / "image")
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
            if path.stat().st_size == part.size:
                return path
        except OSError:
            continue
    return None


def look_in(folder: Path, model: PictureModel = MODEL) -> Found:
    return Found(folder, {p.role: path for p in model.parts if (path := _part_in(folder, p)) is not None})


def find(model: PictureModel = MODEL) -> Found | None:
    """The best copy on this PC: complete, and on a fast drive before a slow one."""
    copies = [found for place in places() if (found := look_in(place, model)).parts]
    if not copies:
        return None
    return min(copies, key=lambda f: (not f.complete, -len(f.parts), slow(f.folder)))


# Drives

_QUERY = 0x002D1400
_BUS_USB = 7


class _Query(ctypes.Structure):
    _fields_ = [("property", ctypes.c_int), ("kind", ctypes.c_int), ("more", ctypes.c_byte * 4)]


class _Device(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_ulong), ("size", ctypes.c_ulong), ("type", ctypes.c_ubyte), ("modifier", ctypes.c_ubyte),
        ("removable", ctypes.c_ubyte), ("queueing", ctypes.c_ubyte), ("vendor", ctypes.c_ulong),
        ("product", ctypes.c_ulong), ("revision", ctypes.c_ulong), ("serial", ctypes.c_ulong), ("bus", ctypes.c_int),
    ]  # fmt: skip


class _Seek(ctypes.Structure):
    _fields_ = [("version", ctypes.c_ulong), ("size", ctypes.c_ulong), ("penalty", ctypes.c_ubyte)]


def slow(folder: Path) -> bool:
    """A drive on the USB port, or one with turning discs: a picture model takes minutes to read from it."""
    if sys.platform != "win32" or not folder.drive:
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    # No access rights are asked for, so this needs no administrator.
    handle = k32.CreateFileW(rf"\\.\{folder.drive}", 0, 3, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return False
    try:
        got = ctypes.c_ulong()

        def ask[S: ctypes.Structure](which: int, answer: S) -> S | None:
            query = _Query(property=which, kind=0)
            size = ctypes.sizeof(answer)
            fine = k32.DeviceIoControl(
                ctypes.c_void_p(handle), _QUERY, ctypes.byref(query), ctypes.sizeof(query),
                ctypes.byref(answer), size, ctypes.byref(got), None,
            )  # fmt: skip
            return answer if fine else None

        device = ask(0, _Device())
        seek = ask(7, _Seek())
        return bool((device and device.bus == _BUS_USB) or (seek and seek.penalty))
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))


def graphics_memory_gb() -> float:
    """The memory of the largest graphics card, or 0 when it cannot be read."""
    if sys.platform != "win32":
        return 0.0
    import winreg

    cards = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    best = 0
    for number in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{cards}\{number:04d}") as card:
                size, _ = winreg.QueryValueEx(card, "HardwareInformation.qwMemorySize")
        except OSError:
            continue
        best = max(best, size if isinstance(size, int) else 0)
    return best / 1024**3


def screen() -> tuple[int, int] | None:
    """The main screen, for a wallpaper that fits it."""
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    width, height = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    return (width, height) if width > 0 and height > 0 else None


def fixed_drives() -> list[Path]:
    """The drives built into this PC or always on it. A stick or a network folder can be gone tomorrow."""
    if sys.platform != "win32":
        return []
    kind = ctypes.windll.kernel32.GetDriveTypeW
    return [Path(f"{letter}:/") for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ" if kind(f"{letter}:\\") == 3]


def _volume(path: Path) -> str:
    return path.drive.casefold() if path.drive else path.anchor


def free(folder: Path) -> int:
    at = folder
    while not at.exists() and at != at.parent:
        at = at.parent
    try:
        return shutil.disk_usage(at).free
    except OSError:
        return 0


def targets(found: Found | None, model: PictureModel = MODEL) -> list[Path]:
    """Folders of V.O.I.D.'s own that can take the model, best first: fast drives, and no copying when it is here."""
    options = [root / "image" for root in models.candidates()]
    options.append(models._data_dir() / "models" / "image")
    if found is not None and found.folder.drive:
        options.insert(0, Path(f"{found.folder.drive}/") / "VOID models" / "image")
    covered = {_volume(option) for option in options}
    options += [d / "VOID models" / "image" for d in fixed_drives() if _volume(d) not in covered]
    fitting: list[Path] = []
    for option in options:
        here = found is not None and _volume(option) == _volume(found.folder)
        needs = 0 if here and found is not None and found.complete else model.size + SPARE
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


def bring(found: Found, to: Path, progress: Progress, model: PictureModel = MODEL) -> Found:
    """Move the model's files into `to`. Each original goes only after its copy was checked, so none is ever lost."""
    done, total = 0, sum(p.size for p in model.parts if p.role in found.parts)
    same = _volume(to) == _volume(found.folder)
    if not same and free(to) < total + SPARE:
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
            if same:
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
            source.unlink()
            done += part.size
        except PermissionError as e:
            raise LibraryError(f"{part.name} is in use by another program. Close it and try again.") from e
        except OSError as e:
            raise LibraryError(f"{part.name} could not be moved: {e.strerror or type(e).__name__}.") from e
    models.save_models({"image": str(to)})
    return look_in(to, model)
