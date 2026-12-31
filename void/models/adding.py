"""Adding a model that is already on this PC: the owner names a file or a folder, V.O.I.D. finds out what it is.

Nothing is moved or deleted. A language model on the drive of Ollama's own store is linked in, so it takes no second
room; from another drive it is copied. Pictures, videos and speech are used where they lie.
"""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from void.awake import awake_for
from void.models.facts import licence_name
from void.models.fetch import SPARE, FetchError
from void.models.gguf import MAKERS_OF_PICTURES, Head, NotGguf, eyes_beside, read_head, shards
from void.models.pc import free, volume
from void.personal import models
from void.pictures.catalog import MODELS
from void.pictures.library import digest, find, look_in

Progress = Callable[[int, int], None]
_CHUNK = 8 * 1024 * 1024
_DEPTH = 3
_MOST_FOLDERS = 400


@dataclass(frozen=True)
class Look:
    """What a file or folder turned out to be."""

    kind: str
    """`language`, `store`, `pictures`, `hearing`, `voice`, `voiceprint` or `unknown`."""
    title: str
    """In words, for the owner."""
    detail: str = ""
    name: str = ""
    """What a language model will be called in Ollama."""
    size: int = 0
    files: tuple[Path, ...] = ()
    folder: Path | None = None
    others: tuple[Path, ...] = field(default_factory=tuple)
    """More language models in the same folder."""

    @property
    def known(self) -> bool:
        return self.kind != "unknown"


def _walk(folder: Path, depth: int = _DEPTH) -> Iterator[Path]:
    """The folder and those in it, nearest first, without links and without going on for ever."""
    level, seen = [folder], 0
    for _ in range(depth + 1):
        below: list[Path] = []
        for at in level:
            seen += 1
            if seen > _MOST_FOLDERS:
                return
            yield at
            try:
                below += sorted(p for p in at.iterdir() if p.is_dir() and not p.is_symlink())
            except OSError:
                continue
        level = below


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-.")


def called(head: Head, file: Path) -> str:
    """A name for Ollama: what the model calls itself, or its file."""
    base = _slug(head.name) or _slug(re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", file.name, flags=re.IGNORECASE))
    label = _slug(head.size_label)
    if label and label not in base:
        base = f"{base}-{label}"
    return f"{base[:80].strip('-.') or 'model'}:{head.quantisation.lower() or 'latest'}"


def _language(file: Path, others: tuple[Path, ...] = ()) -> Look:
    pieces = shards(file)
    missing = [p.name for p in pieces if not p.is_file()]
    if missing:
        return Look("unknown", f"A model in {len(pieces)} files, but {missing[0]} is missing.")
    try:
        head = read_head(pieces[0])
    except NotGguf as e:
        for model in MODELS:
            if any(p.name == file.name for p in model.parts):
                return _pictures(file.parent) or Look(
                    "unknown", f"One file of {model.name}. Name its folder."
                )
        return Look("unknown", f"V.O.I.D. cannot tell what this file is: {e}.")
    except OSError as e:
        return Look("unknown", f"The file cannot be read: {e.strerror or type(e).__name__}.")
    if head.kind == "mmproj":
        return Look("unknown", "These are only the eyes of a model. Name the model's own file beside it.")
    if head.arch in MAKERS_OF_PICTURES:
        return Look("unknown", f"A picture model ({head.arch}) that V.O.I.D. does not know yet.")
    eyes = eyes_beside(file)
    files = (*pieces, eyes) if eyes else tuple(pieces)
    told = [head.quantisation, licence_name(head.licence), "with eyes" if eyes else ""]
    if not head.template:
        told.append("made to go on with a text, not to talk")
    name = head.name or file.stem
    detail = ", ".join(t for t in told if t)
    size = sum(p.stat().st_size for p in files)
    return Look("language", name, detail, called(head, file), size, files, file.parent, others)


def _pictures(folder: Path) -> Look | None:
    for at in (folder, folder.parent):
        # The heavy part makes the model. What it shares with another one can lie elsewhere.
        here = [m for m in MODELS if "diffusion_model" in look_in(at, m).parts]
        if here:
            names = " and ".join(m.name for m in here)
            whole = all(look_in(at, m).complete or ((f := find(m)) is not None and f.complete) for m in here)
            detail = "pictures and videos" if whole else "some of its files are not here yet"
            return Look("pictures", names, detail, size=sum(m.size for m in here), folder=at)
    return None


def _whisper(folder: Path) -> bool:
    return (folder / "model.bin").is_file() and (folder / "config.json").is_file()


def look(path: Path) -> Look:
    """What lies there. Reads names and the first bytes of files only."""
    if path.is_file():
        if path.suffix.lower() == ".gguf":
            return _language(path)
        if path.name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
            return look(path.parent)
        return _pictures(path.parent) or Look("unknown", _why_not(path))
    if not path.is_dir():
        return Look("unknown", "There is nothing at this place.")
    if (path / "blobs").is_dir() and (path / "manifests").is_dir():
        return Look("store", "A folder of Ollama's models", "used after Ollama is started again", folder=path)
    for at in _walk(path):
        if (at / "kokoro-v1.0.onnx").is_file() and (at / "voices-v1.0.bin").is_file():
            return Look("voice", "Kokoro", "V.O.I.D.'s voice", folder=at)
        if _whisper(at):
            home = at.parent
            if home.name == "snapshots":
                home = home.parent.parent
            return Look("hearing", "Whisper", "speech recognition", folder=home)
        if found := _pictures(at):
            return found
        files = sorted(
            p for p in at.glob("*.gguf") if "mmproj" not in p.name.lower() and shards(p)[0].name == p.name
        )
        for n, file in enumerate(files):
            told = _language(file)
            if told.known:
                rest = tuple(files[:n] + files[n + 1 :])
                return Look(**{**told.__dict__, "others": rest})
        if any(p.name.startswith("campplus") for p in at.glob("*.onnx")):
            return Look("voiceprint", "Voiceprint", "tells voices apart", folder=at)
    return Look("unknown", _why_not(path))


def _why_not(path: Path) -> str:
    weights = path if path.is_file() else next(iter(path.glob("*.safetensors")), None)
    if weights is not None and weights.suffix.lower() in (".safetensors", ".bin", ".pt", ".pth", ".ckpt"):
        return (
            "This is not a form V.O.I.D. can run. Look for the same model as GGUF, for example on Hugging Face, and "
            "write its name here."
        )
    return "V.O.I.D. finds no model here that it can use."


# Bringing a language model into Ollama


def _linked(source: Path, blob: Path) -> bool:
    """The same file under a second name, which takes no room. Only on one drive."""
    try:
        os.link(source, blob)
        return True
    except OSError:
        return False


async def add_language(
    found: Look,
    base_url: str,
    store: Path | None,
    progress: Progress,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Give the files to Ollama. Returns the name it has there."""
    total = sum(p.stat().st_size for p in found.files) * 2
    done = 0
    held: dict[str, str] = {}
    timeout = httpx.Timeout(30.0, read=1_800.0, write=1_800.0)
    async with httpx.AsyncClient(
        base_url=base_url, timeout=timeout, transport=transport, trust_env=False
    ) as client:
        for file in found.files:
            size = file.stat().st_size
            sha = await asyncio.to_thread(digest, file, progress, done, total)
            done += size
            held[file.name] = f"sha256:{sha}"
            there = await client.head(f"/api/blobs/sha256:{sha}")
            blobs = store / "blobs" if store is not None else None
            if there.status_code != 200 and blobs is not None and blobs.is_dir():
                await asyncio.to_thread(_linked, file, blobs / f"sha256-{sha}")
                there = await client.head(f"/api/blobs/sha256:{sha}")
            if there.status_code != 200:
                if (
                    store is not None
                    and volume(store)
                    and await asyncio.to_thread(free, store) < size + SPARE
                ):
                    raise FetchError(f"There is not enough room for {found.title} on {store}.")
                sent = await client.post(
                    f"/api/blobs/sha256:{sha}", content=_pieces(file, progress, done, total)
                )
                if sent.status_code not in (200, 201):
                    raise FetchError(f"Ollama did not take {file.name} ({sent.status_code}).")
            done += size
            progress(done, total)
        order: dict[str, Any] = {"model": found.name, "files": held, "stream": False}
        made = await client.post("/api/create", json=order)
        if made.status_code != 200:
            raise FetchError(f"Ollama cannot use this model: {_told(made)}")
    return found.name


def _told(answer: httpx.Response) -> str:
    try:
        return str(answer.json().get("error") or answer.status_code)[:240]
    except ValueError:
        return str(answer.status_code)


async def _pieces(file: Path, progress: Progress, done: int, total: int) -> AsyncIterator[bytes]:
    with file.open("rb") as held:
        while block := await asyncio.to_thread(held.read, _CHUNK):
            yield block
            done += len(block)
            progress(done, total)


def use_folder(found: Look) -> None:
    """Pictures, videos and speech stay where they are: V.O.I.D. only remembers the folder."""
    if found.folder is None:
        raise FetchError("There is no folder to remember.")
    folder = str(found.folder)
    if found.kind == "pictures":
        models.remember_place(found.folder)
        return
    kind = {"hearing": "whisper", "voice": "kokoro", "voiceprint": "speaker", "store": "ollama"}[found.kind]
    models.save_models({kind: folder})


@dataclass
class Adding:
    """How far it is, for the Settings page."""

    what: str
    done: int = 0
    total: int = 0
    error: str = ""
    finished: bool = False
    note: str = ""


class Adder:
    """Adds one model at a time."""

    def __init__(
        self,
        base_url: str,
        store: Callable[[], Path | None],
        added: Callable[[], None],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url, self._store, self._added, self._transport = base_url, store, added, transport
        self.work: Adding | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self, found: Look) -> Adding:
        if self._task is not None and not self._task.done():
            raise FetchError("Another model is still being added.")
        if not found.known:
            raise FetchError(found.title)
        work = self.work = Adding(found.title)
        self._task = asyncio.create_task(self._run(found, work), name="add-model")
        awake_for(self._task, "adding a model")
        return work

    async def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _run(self, found: Look, work: Adding) -> None:
        def show(done: int, total: int) -> None:
            work.done, work.total = done, total

        try:
            if found.kind == "language":
                store = await asyncio.to_thread(self._store)
                name = await add_language(found, self._base_url, store, show, self._transport)
                work.note = f"{found.title} is here. Ollama knows it as {name}."
            else:
                await asyncio.to_thread(use_folder, found)
                later = found.kind in ("store", "hearing", "voice", "voiceprint")
                work.note = f"{found.title}: found and remembered." + (
                    " Start V.O.I.D. again to use it." if later else ""
                )
            self._added()
        except (FetchError, ValueError) as e:
            work.error = str(e)
        except httpx.HTTPError as e:
            work.error = f"Ollama did not answer ({type(e).__name__}). Is it running?"
        except OSError as e:
            work.error = f"A file could not be read: {e.strerror or type(e).__name__}."
        except asyncio.CancelledError:
            work.error = "Stopped. Nothing was changed."
            raise
        finally:
            work.finished = True
