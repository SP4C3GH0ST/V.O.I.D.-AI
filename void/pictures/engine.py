"""Runs the picture engine: a program of its own that listens on this PC only, and only while a picture is made.

It is fetched once, when the owner agrees, and used only when its checksum is the pinned one. Its process belongs to
V.O.I.D.: it ends with it, also after a crash, and gives the graphics card back after every picture.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from collections.abc import AsyncGenerator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import httpx

from void.pictures.catalog import MODEL, Build, Part, engine_for
from void.pictures.library import LibraryError, Progress, digest
from void.winjob import CREATE_SUSPENDED, KillOnCloseJob

log = logging.getLogger("void.pictures")

START_S = 90.0
STUCK_S = 900.0
"""Nothing new from the engine for this long means it hangs. Reading a model from a slow drive takes minutes."""
ASK_EVERY_S = 0.4


class EngineError(Exception):
    """What went wrong, in words for the owner."""


@dataclass(frozen=True)
class Job:
    prompt: str
    width: int
    height: int
    seed: int


@dataclass(frozen=True)
class Step:
    """How far a picture is. `done` of `total` steps while it is painted."""

    stage: str
    done: int = 0
    total: int = 0


@dataclass(frozen=True)
class Painted:
    png: bytes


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

    def _command(self, program: Path, parts: Mapping[str, Path], port: int, key_file: Path) -> list[str]:
        return [
            str(program),
            *("--listen-ip", "127.0.0.1", "--listen-port", str(port), "--api-key-file", str(key_file)),
            *("--diffusion-model", str(parts["diffusion_model"])),
            *("--llm", str(parts["llm"]), "--vae", str(parts["vae"])),
            "--no-media-view",
        ]

    async def _start(self, parts: Mapping[str, Path]) -> httpx.AsyncClient:
        program = await asyncio.to_thread(self.program)
        if program is None:
            raise EngineError("The picture engine is not set up yet.")
        port, key = _port(), secrets.token_urlsafe(32)
        key_file = self._root / f"key-{port}"
        flags = CREATE_SUSPENDED | 0x08000000 if sys.platform == "win32" else 0

        def spawn() -> None:
            key_file.write_text(key, encoding="utf-8")
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log = self._log_path.open("wb")
            self._job = KillOnCloseJob()
            self._proc = subprocess.Popen(  # noqa: S603 - the pinned program, checked by its SHA-256
                self._command(program, parts, port, key_file),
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

    def _last_words(self) -> str:
        """Why it ended, from its own log."""
        try:
            lines = self._log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        telling = [line for line in lines if "error" in line.casefold()] or lines
        return telling[-1].strip()[:200] if telling else ""

    async def paint(self, job: Job, parts: Mapping[str, Path]) -> AsyncGenerator[Step | Painted]:
        """One picture. The engine is gone again afterwards, whatever happened."""
        try:
            yield Step("starting")
            client = await self._start(parts)
            body = {
                "prompt": job.prompt,
                "width": job.width,
                "height": job.height,
                "seed": job.seed,
                "batch_count": 1,
                "sample_params": {
                    "sample_method": MODEL.method,
                    "sample_steps": MODEL.steps,
                    "guidance": {"txt_cfg": MODEL.guidance},
                },
                "output_format": "png",
            }
            asked = await client.post("/sdcpp/v1/img_gen", json=body)
            if asked.status_code != 202:
                raise EngineError(f"The picture engine refused the order ({asked.status_code}).")
            url = f"/sdcpp/v1/jobs/{asked.json()['id']}"
            last, changed = Step(""), time.monotonic()
            while True:
                answer = await client.get(url)
                answer.raise_for_status()
                state: dict[str, Any] = answer.json()
                if state["status"] == "completed":
                    yield Painted(_picture(state))
                    return
                if state["status"] in ("failed", "cancelled"):
                    why = str((state.get("error") or {}).get("message") or "no reason given")[:200]
                    raise EngineError(f"The picture engine gave up: {why}.")
                now = _step(state.get("progress") or {})
                if now != last:
                    last, changed = now, time.monotonic()
                    yield now
                elif time.monotonic() - changed > STUCK_S:
                    raise EngineError("The picture engine got stuck.")
                await asyncio.sleep(ASK_EVERY_S)
        except httpx.HTTPError as e:
            raise EngineError(f"The picture engine broke off. {self._last_words()}".strip()) from e
        finally:
            await asyncio.shield(self.stop())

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


def _picture(state: Mapping[str, Any]) -> bytes:
    try:
        png = base64.b64decode(state["result"]["images"][0]["b64_json"], validate=True)
    except (KeyError, IndexError, TypeError, binascii.Error) as e:
        raise EngineError("The picture engine finished without a picture.") from e
    if not png.startswith(b"\x89PNG"):
        raise EngineError("The picture engine finished without a picture.")
    return png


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
