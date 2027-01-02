"""Runs the picture engine: a program of its own that listens on this PC only, and only while it paints or films.

It is fetched once, when the owner agrees, and used only when its checksum is the pinned one. Its process belongs to
V.O.I.D.: it ends with it, also after a crash, and gives the graphics card back after every order.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import mmap
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import AsyncGenerator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import httpx

from void.models import pc
from void.pictures.catalog import Build, Part, PictureModel, Role, engine_for
from void.pictures.library import LibraryError, Progress, digest
from void.winjob import CREATE_SUSPENDED, KillOnCloseJob

log = logging.getLogger("void.pictures")

START_S = 90.0
STUCK_S = 900.0
"""Nothing new from the engine for this long means it hangs. Reading a model from a slow drive takes minutes."""
ASK_EVERY_S = 0.4
SPARE_GB = 0.75
"""Left free on the graphics card."""
LEAST_GB = 2.0
IDLE_GB = 3.0
"""What Windows and open windows hold. With more than that in use, a model may still be leaving the card."""
_FLAGS: dict[Role, str] = {
    "diffusion_model": "--diffusion-model",
    "llm": "--llm",
    "vae": "--vae",
    "audio_vae": "--audio-vae",
    "connector": "--embeddings-connectors",
}


_IN_BITS: tuple[Role, ...] = ("llm", "connector")
"""The files that the engine reads in many small pieces. It reads the painting itself in one go, at full speed."""
MEMORY_LEFT = 3 * pc.GB
"""What the other programs of this PC keep while a model is read ahead."""
_PIECE = 8 * 1024 * 1024
ITS_OWN = 4 * pc.GB
"""What the engine itself keeps in the memory while it films."""
LEFT_OVER = 2 * pc.GB
"""What stays free beside that."""
FROM_THE_FILE = ("--params-backend", "disk")
"""It gives back what it has used, and looks into the file again at the next step."""

_COUNTED = re.compile(r"\|\s*(\d+)/(\d+) - +[\d.]+(?:s/it|it/s)")


class EngineError(Exception):
    """What went wrong, in words for the owner."""


@dataclass(frozen=True)
class Job:
    model: PictureModel
    prompt: str
    width: int
    height: int
    seed: int
    source: bytes = b""
    """A finished picture: the one to change, or the first moment of a video."""
    frames: int = 0
    """How many pictures a video has."""


@dataclass(frozen=True)
class Step:
    """How far it is. `done` of `total` steps while it is painted."""

    stage: str
    done: int = 0
    total: int = 0


@dataclass(frozen=True)
class Painted:
    data: bytes
    """A PNG picture, or a WebM video."""


async def read_ahead(parts: Mapping[Role, Path]) -> AsyncGenerator[Step]:
    """Bring what reads the words from a slow drive into memory that nobody needs, where the engine finds it.

    The engine picks its pieces one by one, and a turning disc then gives less than half of its speed. Not more than
    that: whatever comes later would push it out again.
    """

    def far() -> tuple[list[tuple[Path, int]], int]:
        files = [p for role in _IN_BITS if (p := parts.get(role)) is not None and p.is_file() and pc.slow(p)]
        return [(p, p.stat().st_size) for p in files], pc.free_memory() - MEMORY_LEFT

    files, room = await asyncio.to_thread(far)
    total, done = min(sum(size for _, size in files), room), 0
    for path, _ in files:
        if done >= total:
            return
        file = await asyncio.to_thread(path.open, "rb", 0)
        try:
            while done < total and (got := len(await asyncio.to_thread(file.read, _PIECE))):
                done += got
                yield Step("reading", min(99, done * 100 // total), 100)
        finally:
            file.close()


def to_keep(model: PictureModel, parts: Mapping[Role, Path]) -> tuple[Path, int] | None:
    """The file of a video model that is looked into again at every step, and how much of it can stay in the memory.

    That happens when it is larger than the graphics card. From a slow drive it takes minutes each time: Windows
    forgets the beginning while it reads the end, unless all of it fits.
    """
    path = parts.get("diffusion_model")
    if model.kind != "video" or path is None or not path.is_file() or not pc.slow(path):
        return None
    size = path.stat().st_size
    card = (pc.graphics_memory_gb() - pc.card_in_use_gb() - SPARE_GB) * pc.GB
    most = min(size, pc.free_memory() - ITS_OWN - LEFT_OVER)
    return (path, most) if size + 2 * pc.GB > card and most > size / 3 else None


def keep(path: Path, most: int, here: threading.Event, enough: threading.Event) -> None:
    """Read the first part of a file in one go, say that it is `here`, and hold on to it until that is enough.

    The engine finds this part in the memory at every step. Windows may still take it back at any time when another
    program needs the room.
    """
    with (
        contextlib.suppress(OSError, ValueError),
        path.open("rb", 0) as file,
        mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as held,
    ):
        at = 0
        while at < most and not enough.is_set() and (got := len(file.read(_PIECE))):
            _ = held[at : at + got : mmap.PAGESIZE]
            at += got
        here.set()
        enough.wait()


async def fetch(
    url: str, to: Path, size: int, sha256: str, progress: Progress, client: httpx.AsyncClient | None = None
) -> None:
    """A large file from the internet. What is there of it already is not fetched twice; a wrong one is thrown away."""
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(to.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    own = client or httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30.0, read=60.0))
    try:
        if have < size:
            headers = {"Range": f"bytes={have}-"} if have else {}
            async with own.stream("GET", url, headers=headers) as answer:
                if answer.status_code not in (200, 206):
                    raise EngineError(
                        f"{to.name} could not be fetched: the server answered {answer.status_code}."
                    )
                if answer.status_code == 200:
                    have = 0
                with part.open("ab" if have else "wb") as file:
                    async for block in answer.aiter_bytes(1024 * 1024):
                        await asyncio.to_thread(file.write, block)
                        have += len(block)
                        if have > size:
                            break
                        progress(have, size)
    except httpx.HTTPError as e:
        raise EngineError(
            f"{to.name} could not be fetched: {type(e).__name__}. Is the internet there?"
        ) from e
    finally:
        if client is None:
            await own.aclose()
    if part.stat().st_size != size or await asyncio.to_thread(digest, part) != sha256:
        part.unlink(missing_ok=True)
        raise EngineError(f"{to.name} was not the file it should be, so it was thrown away.")
    os.replace(part, to)


def _unpack(archive: Path, into: Path) -> None:
    root = into.resolve()
    with zipfile.ZipFile(archive) as packed:
        for name in packed.namelist():
            if not (root / name).resolve().is_relative_to(root):
                raise EngineError("The engine's archive is not in order, so it was not unpacked.")
        packed.extractall(root)


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Engine:
    def __init__(self, data_dir: Path, build: Build | None = None) -> None:
        self.build = build or engine_for()
        self._root = data_dir / "engines" / "pictures"
        self._log_path = data_dir / "logs" / "pictures.log"
        self._proc: subprocess.Popen[bytes] | None = None
        self._job: KillOnCloseJob | None = None
        self._log: IO[bytes] | None = None
        self._client: httpx.AsyncClient | None = None

    # On the disk

    @property
    def home(self) -> Path:
        return self._root / (self.build.version if self.build else "none")

    def program(self) -> Path | None:
        """The engine, once it is here complete."""
        if self.build is None or not (self.home / "ready.json").is_file():
            return None
        return next(iter(self.home.rglob(self.build.program)), None)

    async def install(self, progress: Progress, client: httpx.AsyncClient | None = None) -> None:
        build = self.build
        if build is None:
            raise EngineError("There is no picture engine for this system yet.")
        archive = self._root / "engine.zip"
        await fetch(build.url, archive, build.size, build.sha256, progress, client)
        fresh = self._root / "new"

        def unpack() -> None:
            shutil.rmtree(fresh, ignore_errors=True)
            fresh.mkdir(parents=True)
            _unpack(archive, fresh)
            if next(iter(fresh.rglob(build.program)), None) is None:
                raise EngineError("The engine's archive does not hold the program.")
            (fresh / "ready.json").write_text(
                json.dumps({"version": build.version, "sha256": build.sha256}), encoding="utf-8"
            )
            shutil.rmtree(self.home, ignore_errors=True)
            os.replace(fresh, self.home)
            archive.unlink(missing_ok=True)

        await asyncio.to_thread(unpack)

    # Running

    def _command(
        self,
        program: Path,
        parts: Mapping[Role, Path],
        port: int,
        key_file: Path,
        flags: tuple[str, ...] = (),
    ) -> list[str]:
        files = [word for role, flag in _FLAGS.items() if role in parts for word in (flag, str(parts[role]))]
        if (adapter := parts.get("adapter")) is not None:
            files += ["--lora-model-dir", str(adapter.parent)]
        # Many readers at once make a hard disk jump about, and it then gives a twentieth of its speed.
        readers = ["--threads", "1"] if any(pc.slow(path) for path in parts.values()) else []
        return [
            str(program),
            *("--listen-ip", "127.0.0.1", "--listen-port", str(port), "--api-key-file", str(key_file)),
            *files,
            *self._limit(),
            *flags,
            *readers,
            "--no-media-view",
        ]

    def _limit(self) -> list[str]:
        """How much of the graphics card it may take: what is really free there, less a little.

        The engine takes the whole card for itself otherwise, and Windows then moves part of the model out of it
        again: a picture that takes half a minute takes eight. It hands over parts of a model that does not fit.
        """
        whole = pc.graphics_memory_gb()
        if not whole:
            return []
        return ["--max-vram", f"{max(LEAST_GB, whole - pc.card_in_use_gb() - SPARE_GB):.1f}"]

    async def _until_it_is_free(self) -> None:
        """A model that was told to go takes a moment to leave the card, and the engine is given only what is free."""
        least, calm = await asyncio.to_thread(pc.card_in_use_gb), 0
        for _ in range(20):
            if least < IDLE_GB or calm >= 4:
                return
            await asyncio.sleep(ASK_EVERY_S)
            now = await asyncio.to_thread(pc.card_in_use_gb)
            calm = 0 if now < least - 0.1 else calm + 1
            least = min(least, now)

    async def _start(self, parts: Mapping[Role, Path], more: tuple[str, ...] = ()) -> httpx.AsyncClient:
        program = await asyncio.to_thread(self.program)
        if program is None:
            raise EngineError("The picture engine is not set up yet.")
        await self._until_it_is_free()
        port, key = _port(), secrets.token_urlsafe(32)
        key_file = self._root / f"key-{port}"
        flags = CREATE_SUSPENDED | 0x08000000 if sys.platform == "win32" else 0

        def spawn() -> None:
            key_file.write_text(key, encoding="utf-8")
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = self._log_path.open("wb")
            self._job = KillOnCloseJob()
            self._proc = subprocess.Popen(  # noqa: S603 - the pinned program, checked by its SHA-256
                self._command(program, parts, port, key_file, more),
                cwd=program.parent,
                stdin=subprocess.DEVNULL,
                stdout=self._log,
                stderr=subprocess.STDOUT,
                creationflags=flags,
            )
            self._job.assign_and_resume(self._proc)

        try:
            await asyncio.to_thread(spawn)
            client = httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}",
                headers={"Authorization": f"Bearer {key}"},
                timeout=30.0,
                trust_env=False,
            )
            self._client = client
            until = time.monotonic() + START_S
            while time.monotonic() < until:
                if self._proc is None or self._proc.poll() is not None:
                    raise EngineError(f"The picture engine ended at once. {self._last_words()}".strip())
                with contextlib.suppress(httpx.HTTPError):
                    if (await client.get("/sdcpp/v1/capabilities")).status_code == 200:
                        return client
                await asyncio.sleep(ASK_EVERY_S)
            raise EngineError("The picture engine did not answer.")
        finally:
            await asyncio.to_thread(key_file.unlink, missing_ok=True)

    def _painted_steps(self, total: int) -> int:
        """How many steps its log counts.

        A model that is larger than the card is handed over in parts at every step, and the engine then tells
        only of that.
        """
        try:
            with self._log_path.open("rb") as log_file:
                log_file.seek(max(0, self._log_path.stat().st_size - 8_192))
                said = log_file.read().decode("utf-8", "replace")
        except OSError:
            return 0
        return max((int(done) for done, of in _COUNTED.findall(said) if int(of) == total), default=0)

    def _last_words(self) -> str:
        """Why it ended, from its own log."""
        try:
            lines = self._log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        telling = [line for line in lines if "error" in line.casefold()] or lines
        return telling[-1].strip()[:200] if telling else ""

    async def paint(self, job: Job, parts: Mapping[Role, Path]) -> AsyncGenerator[Step | Painted]:
        """One picture or video. The engine is gone again afterwards, whatever happened."""
        here, enough, keeping = threading.Event(), threading.Event(), None
        try:
            async with contextlib.aclosing(read_ahead(parts)) as reading:
                async for step in reading:
                    yield step
            if kept := await asyncio.to_thread(to_keep, job.model, parts):
                yield Step("loading")
                keeping = threading.Thread(
                    target=keep, args=(*kept, here, enough), name="keep-model", daemon=True
                )
                keeping.start()
                # Not at the same time as the engine: two that read from one hard disk make it jump about.
                while keeping.is_alive() and not here.is_set():  # noqa: ASYNC110
                    await asyncio.sleep(ASK_EVERY_S)
            yield Step("starting")
            client = await self._start(parts, (*job.model.flags, *(FROM_THE_FILE if kept else ())))
            films = job.model.kind == "video"
            order = _order(job, parts.get("adapter"))
            asked = await client.post(f"/sdcpp/v1/{'vid' if films else 'img'}_gen", json=order)
            if asked.status_code != 202:
                raise EngineError(f"The picture engine refused the order ({asked.status_code}).")
            url = f"/sdcpp/v1/jobs/{asked.json()['id']}"
            last, changed = Step(""), time.monotonic()
            while True:
                answer = await client.get(url)
                answer.raise_for_status()
                state: dict[str, Any] = answer.json()
                if state["status"] == "completed":
                    yield Painted(_video(state) if films else _picture(state))
                    return
                if state["status"] in ("failed", "cancelled"):
                    why = str((state.get("error") or {}).get("message") or "no reason given")[:200]
                    raise EngineError(f"The picture engine gave up: {why}.")
                now = _step(state.get("progress") or {})
                if now.stage == "loading" and (
                    done := await asyncio.to_thread(self._painted_steps, job.model.steps)
                ):
                    now = Step("sampling", done, job.model.steps)
                if now != last:
                    last, changed = now, time.monotonic()
                    yield now
                elif time.monotonic() - changed > STUCK_S:
                    raise EngineError("The picture engine got stuck.")
                await asyncio.sleep(ASK_EVERY_S)
        except httpx.HTTPError as e:
            raise EngineError(f"The picture engine broke off. {self._last_words()}".strip()) from e
        finally:
            enough.set()
            await asyncio.shield(self.stop())
            if keeping is not None:
                await asyncio.to_thread(keeping.join, 5)

    async def stop(self) -> None:
        client, self._client = self._client, None
        proc, self._proc = self._proc, None
        job, self._job = self._job, None
        written, self._log = self._log, None
        if client is not None:
            await client.aclose()

        def end() -> None:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            if job is not None:
                job.close()
            if written is not None:
                written.close()

        await asyncio.to_thread(end)


def _step(progress: Mapping[str, Any]) -> Step:
    done, total = progress.get("completed"), progress.get("total")
    counted = isinstance(done, int) and isinstance(total, int) and progress.get("unit") == "steps"
    return Step(
        str(progress.get("stage") or ""), int(done or 0) if counted else 0, int(total or 0) if counted else 0
    )


def _order(job: Job, adapter: Path | None) -> dict[str, Any]:
    model = job.model
    order: dict[str, Any] = {
        "prompt": job.prompt,
        "width": job.width,
        "height": job.height,
        "seed": job.seed,
        "sample_params": {
            "sample_method": model.method,
            "sample_steps": model.steps,
            "guidance": {"txt_cfg": model.guidance},
        },
    }
    if adapter is not None:
        order["lora"] = [{"path": adapter.name, "multiplier": 1.0}]
    source = base64.b64encode(job.source).decode() if job.source else ""
    if model.kind == "video":
        order |= {"video_frames": job.frames, "fps": model.fps, "output_format": "webm"}
        return order | ({"init_image": source} if source else {})
    order |= {"batch_count": 1, "output_format": "png"}
    return order | ({"ref_images": [source]} if source else {})


def _picture(state: Mapping[str, Any]) -> bytes:
    try:
        png = base64.b64decode(state["result"]["images"][0]["b64_json"], validate=True)
    except (KeyError, IndexError, TypeError, binascii.Error) as e:
        raise EngineError("The picture engine finished without a picture.") from e
    if not png.startswith(b"\x89PNG"):
        raise EngineError("The picture engine finished without a picture.")
    return png


def _video(state: Mapping[str, Any]) -> bytes:
    try:
        webm = base64.b64decode(state["result"]["b64_json"], validate=True)
    except (KeyError, TypeError, binascii.Error) as e:
        raise EngineError("The picture engine finished without a video.") from e
    if not webm.startswith(b"\x1a\x45\xdf\xa3"):
        raise EngineError("The picture engine finished without a video.")
    return webm


async def fetch_parts(
    missing: tuple[Part, ...], to: Path, progress: Progress, client: httpx.AsyncClient | None = None
) -> None:
    """The model's files that are not on this PC yet."""
    done, total = 0, sum(p.size for p in missing)
    for part in missing:
        before = done
        await fetch(
            part.url,
            to / part.folder / part.name,
            part.size,
            part.sha256,
            lambda have, _size, before=before: progress(before + have, total),  # type: ignore[misc]
            client,
        )
        done += part.size


__all__ = ["Engine", "EngineError", "Job", "LibraryError", "Painted", "Step", "fetch", "fetch_parts"]
