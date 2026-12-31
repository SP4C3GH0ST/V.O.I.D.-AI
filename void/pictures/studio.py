"""V.O.I.D.'s picture studio: what is there, fetching what is missing, moving the model, and making one picture."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from void.control import documents
from void.personal import models
from void.pictures import library
from void.pictures.catalog import MODEL, Part
from void.pictures.engine import Engine, EngineError, Job, Painted, Step, fetch_parts
from void.pictures.library import Found, LibraryError
from void.pictures.wish import (
    PLAN_FORM,
    REFUSALS,
    SETUP,
    Kind,
    Made,
    is_quick,
    not_allowed,
    plan_prompt,
    read_plan,
    shape_in,
    size_for,
)
from void.runtime.base import Chunk, Completed, Delta, Stage, ToolFinished, ToolStarted

log = logging.getLogger("void.pictures")

TOOL = "make_picture"
FOLDER = "images"
_STAGES = {
    "starting": "Starting the picture engine",
    "queued": "Starting the picture engine",
    "waiting": "Starting the picture engine",
    "preparing": f"Loading {MODEL.name}",
    "conditioning": "Reading the description",
    "vae_decode": "Developing the picture",
    "encoding": "Developing the picture",
}

Ask = Callable[[str, dict[str, Any]], Awaitable[str]]
"""The chat model fills in a form."""


@dataclass
class Work:
    """Something long: fetching or moving. The Settings page and the chat show how far it is."""

    what: str
    done: int = 0
    total: int = 0
    error: str = ""
    finished: bool = False


@dataclass(frozen=True)
class Missing:
    engine: bool
    parts: tuple[Part, ...]

    def __bool__(self) -> bool:
        return self.engine or bool(self.parts)


def _gb(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{round(size / 1e6)} MB"


class Studio:
    def __init__(self, data_dir: Path, engine: Engine | None = None) -> None:
        self.engine = engine or Engine(data_dir)
        self.work: Work | None = None
        self._task: asyncio.Task[None] | None = None
        self._one = asyncio.Lock()

    # What is there

    def found(self) -> Found | None:
        return library.find()

    def missing(self) -> Missing:
        found = self.found()
        have = found.parts if found is not None else {}
        return Missing(self.engine.program() is None, tuple(p for p in MODEL.parts if p.role not in have))

    def status(self) -> dict[str, Any]:
        found, build = self.found(), self.engine.build
        missing = self.missing()
        own = library.own_folder()
        return {
            "ready": build is not None and not missing,
            "supported": build is not None,
            "engine": {
                "name": build.name if build else "",
                "version": build.version if build else "",
                "licence": build.licence if build else "",
                "page": build.page if build else "",
                "size": build.size if build else 0,
                "installed": not missing.engine,
            },
            "model": {
                "name": MODEL.name,
                "maker": MODEL.maker,
                "about": MODEL.about,
                "licence": MODEL.licence,
                "licence_url": MODEL.licence_url,
                "size": MODEL.size,
                "to_fetch": sum(p.size for p in missing.parts),
                "folder": str(found.folder) if found else "",
                "own": found is not None and own is not None and found.folder == own,
                "slow": found is not None and library.slow(found.folder),
            },
            "targets": [
                {"path": str(t), "free": library.free(t), "slow": library.slow(t)}
                for t in library.targets(found)
                if found is None or t != found.folder
            ],
            "work": asdict(self.work) if self.work else None,
        }

    # Long work, one at a time

    def _begin(self, what: str, job: Callable[[Work], Awaitable[None]]) -> Work:
        if self._task is not None and not self._task.done():
            raise LibraryError("Something is still being fetched or moved.")
        work = self.work = Work(what)

        async def run() -> None:
            try:
                await job(work)
            except (EngineError, LibraryError) as e:
                work.error = str(e)
            except asyncio.CancelledError:
                work.error = "Stopped. What was fetched so far is kept."
                raise
            except Exception:
                log.exception("%s failed", what)
                work.error = "That did not work. The log has the details."
            finally:
                work.finished = True

        self._task = asyncio.create_task(run(), name="pictures")
        return work

    def set_up(self, to: Path | None = None) -> Work:
        """Fetch what is missing: the engine, and the model when no copy is on this PC."""

        async def job(work: Work) -> None:
            missing = await asyncio.to_thread(self.missing)
            build = self.engine.build
            work.total = (build.size if missing.engine and build else 0) + sum(p.size for p in missing.parts)

            def show(done: int, _total: int) -> None:
                work.done = before + done

            before = 0
            if missing.engine:
                await self.engine.install(show)
                before = build.size if build else 0
            if missing.parts:
                found = await asyncio.to_thread(self.found)
                options = await asyncio.to_thread(library.targets, found)
                folder = found.folder if found is not None else to or (options[0] if options else None)
                needs = sum(p.size for p in missing.parts) + library.SPARE
                if folder is None or await asyncio.to_thread(library.free, folder) < needs:
                    raise LibraryError(f"No drive has {_gb(needs)} free for {MODEL.name}.")
                await fetch_parts(missing.parts, folder, show)
                await asyncio.to_thread(models.save_models, {"image": str(folder)})
            work.done = work.total

        return self._begin("Setting up pictures", job)

    def move(self, to: Path) -> Work:
        """Bring the model into a folder of V.O.I.D.'s own, so that the program it came with can go."""

        async def job(work: Work) -> None:
            found = await asyncio.to_thread(self.found)
            if found is None or not found.complete:
                raise LibraryError(f"{MODEL.name} is not complete on this PC, so there is nothing to move.")
            if to not in await asyncio.to_thread(library.targets, found):
                raise LibraryError("That folder cannot take the model.")

            def show(done: int, total: int) -> None:
                work.done, work.total = done, total

            async with self._one:
                await asyncio.to_thread(library.bring, found, to, show)

        return self._begin("Moving the picture model", job)

    async def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def shutdown(self) -> None:
        await self.cancel()
        await self.engine.stop()

    # One picture

    async def paint(self, job: Job) -> AsyncGenerator[Step | Painted]:
        async with self._one:
            found = await asyncio.to_thread(self.found)
            if found is None or not found.complete:
                raise EngineError(f"{MODEL.name} is not on this PC.")
            async with contextlib.aclosing(self.engine.paint(job, found.parts)) as steps:
                async for step in steps:
                    yield step


def _note(workspace: Path, key: str) -> Path:
    return workspace / ".stories" / (re.sub(r"[^\w-]", "_", key)[:90] + "-picture.json")


def last(workspace: Path, key: str, history: list[dict[str, Any]]) -> Made | None:
    """The picture made in V.O.I.D.'s last answer, so that "make it darker" means it."""
    try:
        made = Made(**json.loads(_note(workspace, key).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None
    said = next((str(m.get("content") or "") for m in reversed(history) if m.get("role") == "assistant"), "")
    return made if made.title and made.title in said else None


def _keep(workspace: Path, key: str, made: Made) -> None:
    path = _note(workspace, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(made), ensure_ascii=False), encoding="utf-8")


def offer(missing: Missing, studio: Studio, text: str, sir: str) -> Completed:
    """What has to be fetched before the first picture, and from where. Nothing is fetched without a yes."""
    needs: list[str] = []
    build = studio.engine.build
    if missing.engine and build is not None:
        needs.append(f"a small picture engine ({build.name}, {_gb(build.size)}, from GitHub)")
    if missing.parts:
        needs.append(
            f"the picture model {MODEL.name} ({_gb(sum(p.size for p in missing.parts))}, from Hugging Face, "
            f"under the {MODEL.licence})"
        )
    said = (
        f"I can paint that{sir}. For the first picture I need to fetch {' and '.join(needs)}. "
        "It then runs on this PC only. Shall I?"
    )
    state = {"kind": "offer", "ask": SETUP + text}
    return Completed(said, extra={"dialogue": state, "options": ["Yes", "No"]})


async def make(
    kind: Kind,
    text: str,
    *,
    studio: Studio,
    ask: Ask,
    room: Callable[[], Awaitable[None]],
    workspace: Path,
    key: str,
    history: list[dict[str, Any]],
    before: Made | None = None,
    address: str = "",
    spoken: bool = False,
) -> AsyncIterator[Chunk]:
    """From the owner's words to a picture in the chat. `room` frees the graphics card before the engine starts."""
    sir = f", {address}" if address else ""
    prompt, title, shape = "", "", ""
    seed = random.randrange(1, 2**31)  # noqa: S311 - a picture, not a secret
    yield Stage("Thinking the picture through")
    if kind == "again" and before is not None:
        prompt, title, shape = before.prompt, before.title, before.shape
    else:
        changed = before if kind == "change" else None
        talk = "\n".join(
            f"{'Owner' if m.get('role') == 'user' else 'You'}: {' '.join(str(m.get('content') or '').split())[:400]}"
            for m in history[-4:]
            if m.get("role") in ("user", "assistant")
        )
        order = plan_prompt(text, changed.prompt if changed else "", "" if changed else talk)
        plan = read_plan(await ask(order, PLAN_FORM)) or read_plan(await ask(order, PLAN_FORM))
        if plan is None:
            yield Delta(said := f"The model gave me no usable description{sir}. Please ask me again.")
            yield Completed(said)
            return
        if why := not_allowed(text, plan):
            yield Delta(said := REFUSALS[why if why in REFUSALS else "sexual"].format(sir=sir))
            yield Completed(said)
            return
        prompt, title = plan.prompt, plan.title or "Picture"
        shape = shape_in(text) or (changed.shape if changed else plan.shape)
        if changed is not None:
            # The same start keeps what was not to change recognisable.
            seed, title = changed.seed, changed.title
    room_gb = await asyncio.to_thread(library.graphics_memory_gb)
    width, height = size_for(shape, await asyncio.to_thread(library.screen), room_gb or 8.0, is_quick(text))
    opening = "I am painting it now. That takes a moment. " if spoken else ""
    if opening:
        yield Delta(opening)
    path = documents.new_file(workspace, FOLDER, title, ".png")
    call = uuid4().hex
    yield ToolStarted(call, TOOL, "Painting the picture", path.name)
    began, png, why = time.monotonic(), b"", ""
    try:
        await room()
        shown = ""
        async with contextlib.aclosing(studio.paint(Job(prompt, width, height, seed))) as steps:
            async for step in steps:
                if isinstance(step, Painted):
                    png = step.png
                    continue
                label = (
                    f"Painting, step {step.done} of {step.total}"
                    if step.stage == "sampling" and step.total
                    else _STAGES.get(step.stage, "Painting")
                )
                if label != shown:
                    yield Stage(shown := label)
        await asyncio.to_thread(path.write_bytes, png)
        if not await asyncio.to_thread(_opens, path):
            why = "the file did not open again"
    except (EngineError, LibraryError) as e:
        why = str(e)
    if why:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        yield ToolFinished(call, TOOL, f"No picture: {why}", False, {})
        yield Delta(said := f"The picture did not work out{sir}. {why[0].upper()}{why[1:].rstrip('.')}.")
        yield Completed(opening + said)
        return
    made = Made(path.name, prompt, title, shape, seed, width, height)
    await asyncio.to_thread(_keep, workspace, key, made)
    shown_as = {"name": path.name, "path": path.relative_to(workspace).as_posix(), "location": str(path)}
    seconds = round(time.monotonic() - began)
    yield ToolFinished(
        call,
        TOOL,
        f"{path.name}: {width} by {height} pixels, {seconds} s",
        True,
        {"file": shown_as, "picture": True, "width": width, "height": height, "output": prompt},
    )
    yield Delta(said := f"Here is **{title}**{sir}, {width} by {height} pixels.")
    options = [] if spoken else ["Another one", "Make it wider", "As an oil painting"]
    yield Completed(opening + said, extra={"options": options} if options else {})


def _opens(path: Path) -> bool:
    from PIL import Image

    try:
        with Image.open(path) as image:
            image.load()
            return image.width > 0
    except OSError:
        return False
