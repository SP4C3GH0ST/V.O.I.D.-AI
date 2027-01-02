"""V.O.I.D.'s studio for pictures and videos: what is there, fetching what is missing, and making one."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any
from uuid import uuid4

from void.awake import awake_for
from void.control import documents
from void.models import pc
from void.models.choice import load_choices
from void.models.facts import Facts
from void.models.learned import Measured, all_measured, counts, signature
from void.personal import models
from void.pictures import library, reel, thumbnail
from void.pictures.catalog import MODELS, OFFERED, Kind, Part, PictureModel
from void.pictures.engine import Engine, EngineError, Job, Painted, Step, fetch_parts
from void.pictures.library import LibraryError
from void.pictures.reel import Reel, ReelError
from void.pictures.wish import (
    EDIT_FORM,
    PLAN_FORM,
    REFUSALS,
    SETUP,
    THUMBNAIL,
    How,
    Made,
    Plan,
    Wanted,
    draw,
    edit_prompt,
    film_frames,
    film_prompt,
    film_size,
    is_quick,
    longest_film,
    not_allowed,
    plan_prompt,
    read_plan,
    seconds_in,
    shape_in,
    size_for,
    without_actors,
)
from void.runtime.base import Chunk, Completed, Delta, Stage, ToolFinished, ToolStarted

log = logging.getLogger("void.pictures")

TOOLS: dict[Kind, str] = {"picture": "make_picture", "video": "make_video"}
FOLDERS: dict[Kind, str] = {"picture": "images", "video": "videos"}
_STAGES = {
    "starting": "Starting the picture engine",
    "queued": "Starting the picture engine",
    "waiting": "Starting the picture engine",
    "vae_encode": "Looking at the picture",
    "tiling": "Developing the {thing}",
    "vae_decode": "Developing the {thing}",
    "audio_decode": "Adding the sound",
    "encoding": "Developing the {thing}",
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
    model: str = ""


@dataclass(frozen=True)
class Missing:
    """What has to be fetched before `model` can work."""

    model: PictureModel
    engine: bool
    parts: tuple[Part, ...]

    def __bool__(self) -> bool:
        return self.engine or bool(self.parts)


def _gb(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{round(size / 1e6)} MB"


class Studio:
    def __init__(
        self,
        data_dir: Path,
        engine: Engine | None = None,
        catalogue: tuple[PictureModel, ...] = MODELS,
        offered: tuple[PictureModel, ...] = OFFERED,
    ) -> None:
        self.engine = engine or Engine(data_dir)
        self.catalogue = catalogue
        self.offered = offered
        self.work: Work | None = None
        self._task: asyncio.Task[None] | None = None
        self._one = asyncio.Lock()

    # What is there

    def model(self, name: str) -> PictureModel | None:
        return next((m for m in self.catalogue if m.id == name), None)

    def complete(self, model: PictureModel) -> bool:
        found = library.find(model)
        return found is not None and found.complete

    def pick(self, kind: Kind, wanted: str = "") -> PictureModel | None:
        """Who makes this: `wanted`, the owner's pick, the best one here, else the one to fetch. None: nobody may."""
        may = [m for m in self.catalogue if m.kind == kind and pc.country() not in m.barred]
        if asked_for := next((m for m in may if m.id == wanted), None):
            return asked_for
        picked = next((m for m in may if m.id == load_choices().get(kind)), None)
        if picked is not None and self.complete(picked):
            return picked
        room = pc.this_pc().card_gb
        here = sorted((m for m in may if self.complete(m)), key=lambda m: m.card_gb > room)
        return next(iter(here), picked or next((m for m in self.offered if m in may), None))

    def editor(self) -> PictureModel | None:
        """Who changes a finished picture and keeps the rest of it, when such a model is here."""
        return next((m for m in self.catalogue if m.edits and self.complete(m)), None)

    def missing(self, model: PictureModel) -> Missing:
        found = library.find(model)
        have = found.parts if found is not None else {}
        parts = tuple(p for p in model.parts if p.role not in have)
        return Missing(model, model.engine and self.engine.program() is None, parts)

    def ready(self, kind: Kind) -> bool:
        model = self.pick(kind)
        return self.engine.build is not None and model is not None and not self.missing(model)

    def listed(self) -> list[dict[str, Any]]:
        """The models for the list under the message box: those that are here, and those that can be fetched."""
        if self.engine.build is None:
            return []
        usual = {m.id for m in (self.pick("picture"), self.pick("video")) if m is not None}
        room = pc.this_pc().card_gb
        return [
            {
                "id": m.id,
                "name": m.name,
                "kind": m.kind,
                "about": m.about,
                "ready": not self.missing(m),
                "usual": m.id in usual,
                "heavy": m.card_gb > room,
                "size": m.size,
                "longest_s": longest_film(room or 8.0) if m.kind == "video" else 0.0,
            }
            for m in self.catalogue
            if pc.country() not in m.barred
        ]

    def status(self) -> dict[str, Any]:
        build = self.engine.build
        used = {m.id for m in (self.pick("picture"), self.pick("video")) if m is not None}
        return {
            "supported": build is not None,
            "engine": {
                "name": build.name if build else "",
                "version": build.version if build else "",
                "licence": build.licence if build else "",
                "page": build.page if build else "",
                "size": build.size if build else 0,
                "installed": self.engine.program() is not None,
            },
            "models": [self._about(m, m.id in used) for m in self.catalogue],
            "work": asdict(self.work) if self.work else None,
        }

    def _about(self, model: PictureModel, used: bool) -> dict[str, Any]:
        found = library.find(model)
        missing = self.missing(model)
        lies_slow = found is not None and found.complete and any(pc.slow(p) for p in found.parts.values())
        own = {place for kind in library.FOLDERS if (place := library.own_folder(kind)) is not None}
        return {
            "id": model.id,
            "kind": model.kind,
            "name": model.name,
            "maker": model.maker,
            "about": model.about,
            "licence": model.licence,
            "licence_url": model.licence_url,
            "terms": model.terms,
            "size": model.size,
            "to_fetch": sum(p.size for p in missing.parts),
            "ready": self.engine.build is not None and not missing,
            "used": used and not missing.parts,
            "allowed": pc.country() not in model.barred,
            "fits": pc.this_pc().card_gb >= model.card_gb,
            "card_gb": model.card_gb,
            "folder": str(found.folder) if found is not None and found.complete else "",
            "edits": model.edits,
            "own": found is not None and found.complete and found.folder in own,
            "slow": lies_slow,
            "targets": [
                {"path": str(t), "free": pc.free(t), "slow": pc.slow(t)}
                for t in library.targets(found, model)
                if found is None or t != found.folder
            ],
        }

    # Long work, one at a time

    def _begin(self, what: str, model: PictureModel, job: Callable[[Work], Awaitable[None]]) -> Work:
        if self._task is not None and not self._task.done():
            raise LibraryError("Something is still being fetched or moved.")
        work = self.work = Work(what, model=model.id)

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
        awake_for(self._task, "getting a picture model ready")
        return work

    def set_up(self, model: PictureModel, to: Path | None = None) -> Work:
        """Fetch what is missing: the engine, and the files of the model that are not on this PC."""

        async def job(work: Work) -> None:
            missing = await asyncio.to_thread(self.missing, model)
            build = self.engine.build
            work.total = (build.size if missing.engine and build else 0) + sum(p.size for p in missing.parts)

            def show(done: int, _total: int) -> None:
                work.done = before + done

            before = 0
            if missing.engine:
                await self.engine.install(show)
                before = build.size if build else 0
            if missing.parts:
                folder = to or await asyncio.to_thread(self._home, model)
                needs = sum(p.size for p in missing.parts) + library.SPARE
                if folder is None or await asyncio.to_thread(pc.free, folder) < needs:
                    raise LibraryError(f"No drive has {_gb(needs)} free for {model.name}.")
                await fetch_parts(missing.parts, folder, show)
                if model.engine and await asyncio.to_thread(library.own_folder, model.kind) is None:
                    await asyncio.to_thread(models.save_models, {library.FOLDERS[model.kind]: str(folder)})
            work.done = work.total

        return self._begin(f"Fetching {model.name}", model, job)

    def _home(self, model: PictureModel) -> Path | None:
        """Where a new model goes: to the others of its kind, else to the best of V.O.I.D.'s own folders."""
        if (own := library.own_folder(model.kind)) is not None:
            return own
        if not model.engine:
            # Far too small to settle where the large ones go.
            return models._data_dir() / "models" / library.FOLDERS[model.kind]
        found = library.find(model)
        options = library.targets(found, model)
        if found is not None and found.folder in options:
            return found.folder
        return next(iter(options), None)

    def places_for(self, model: PictureModel) -> list[Path]:
        return library.targets(library.find(model), model)

    def move(self, model: PictureModel, to: Path, *, keep: bool = False) -> Work:
        """Bring the model into a folder of V.O.I.D.'s own. `keep`: only a second copy, for a faster drive."""

        async def job(work: Work) -> None:
            found = await asyncio.to_thread(library.find, model)
            if found is None or not found.complete:
                raise LibraryError(f"{model.name} is not complete on this PC, so there is nothing to move.")
            if to not in await asyncio.to_thread(library.targets, found, model):
                raise LibraryError("That folder cannot take the model.")

            def show(done: int, total: int) -> None:
                work.done, work.total = done, total

            async with self._one:
                await asyncio.to_thread(library.bring, found, to, show, model, keep=keep)

        return self._begin(f"{'Copying' if keep else 'Moving'} {model.name}", model, job)

    async def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def shutdown(self) -> None:
        await self.cancel()
        await self.engine.stop()

    # One picture or video

    @property
    def painting(self) -> bool:
        return self._one.locked()

    async def paint(self, job: Job) -> AsyncGenerator[Step | Painted]:
        async with self._one:
            found = await asyncio.to_thread(library.find, job.model)
            if found is None or not found.complete:
                raise EngineError(f"{job.model.name} is not on this PC.")
            async with contextlib.aclosing(self.engine.paint(job, found.parts)) as steps:
                async for step in steps:
                    yield step

    async def measure(self, model: PictureModel, say: Callable[[str], None]) -> Measured:
        """Make one of usual size, and smaller ones when the graphics card cannot hold that. Nothing is kept."""
        room = await asyncio.to_thread(pc.graphics_memory_gb) or 8.0
        video = model.kind == "video"
        why = ""
        for share in (1.0, 0.7, 0.45):
            if video:
                frames = film_frames(2.5, model.fps, room)
                width, height = film_size("wide", room, frames=frames)
            else:
                frames, (width, height) = 0, size_for("photo", None, room)
            job = Job(model, _TRIAL, *_smaller(width, height, share, 32 if video else 16), 7, frames=frames)
            say(f"Making a {model.kind} of {job.width} by {job.height}")
            began = time.monotonic()
            try:
                async for step in self.paint(job):
                    if isinstance(step, Painted):
                        took = time.monotonic() - began
                        return Measured(
                            model=model.id,
                            at=date.today().isoformat(),
                            for_pc=signature(Facts(model.id, model.size), pc.this_pc()),
                            load_s=round(took, 1),
                            options={"share": share} if share < 1 else {},
                        )
            except EngineError as e:
                why = str(e)
        raise EngineError(why or "it made nothing")

    def learned(self, model: PictureModel) -> Measured | None:
        """What was found out about it on this PC."""
        return counts(all_measured().get(model.id), model.size, pc.this_pc())

    def on_slow_drive(self, model: PictureModel) -> bool:
        found = library.find(model)
        return found is not None and any(pc.slow(path) for path in found.parts.values())


_TRIAL = (
    "A red wooden rowing boat at a small jetty on a mountain lake at dawn, pine trees on the shore, thin mist over "
    "the water, soft warm light, photograph"
)


def _smaller(width: int, height: int, share: float, step: int) -> tuple[int, int]:
    """The same shape with `share` of the pixels."""
    side = share**0.5
    return max(256, round(width * side / step) * step), max(256, round(height * side / step) * step)


def _note(workspace: Path, key: str) -> Path:
    return workspace / ".stories" / (re.sub(r"[^\w-]", "_", key)[:90] + "-picture.json")


def last(workspace: Path, key: str, history: list[dict[str, Any]]) -> Made | None:
    """What was made in V.O.I.D.'s last answer, so that "make it darker" means it."""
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


def offer(missing: Missing, studio: Studio, text: str, sir: str, wanted: Wanted | None = None) -> Completed:
    """What has to be fetched first, and from where. Nothing is fetched without a yes."""
    needs: list[str] = []
    build, model = studio.engine.build, missing.model
    if missing.engine and build is not None:
        needs.append(f"a small picture engine ({build.name}, {_gb(build.size)}, from GitHub)")
    thing = model.kind if model.engine else "thumbnail"
    if missing.parts:
        what = f"the {model.kind} model" if model.engine else "a small model that cuts people out of photos:"
        needs.append(
            f"{what} {model.name} ({_gb(sum(p.size for p in missing.parts))}, from Hugging Face, "
            f"under the {model.licence})"
        )
    terms = f" About its licence: {model.terms}" if missing.parts and model.terms else ""
    said = (
        f"I can make that{sir}. For the first {thing} I need to fetch {' and '.join(needs)}.{terms} "
        "It then runs on this PC only. Shall I?"
    )
    state: dict[str, Any] = {"kind": "offer", "ask": SETUP + text}
    if wanted is not None:
        state["make"] = wanted.model_dump()
    return Completed(said, extra={"dialogue": state, "options": ["Yes", "No"]})


@dataclass(frozen=True)
class _Order:
    """Everything that is settled before the engine starts."""

    job: Job
    plan: str
    title: str
    shape: str
    seconds: float = 0.0
    drawn: bool = False
    """It is a painting or an animation because someone real is in it."""


async def make(
    how: How,
    text: str,
    *,
    kind: Kind = "picture",
    studio: Studio,
    ask: Ask,
    room: Callable[[], Awaitable[None]],
    workspace: Path,
    key: str,
    history: list[dict[str, Any]],
    before: Made | None = None,
    address: str = "",
    spoken: bool = False,
    wanted: Wanted | None = None,
) -> AsyncIterator[Chunk]:
    """From the owner's words to a picture or video in the chat. `room` frees the graphics card for the engine."""
    sir = f", {address}" if address else ""
    wanted = settings_for(kind, how, wanted, before)
    model = await asyncio.to_thread(studio.pick, kind, wanted.model)
    if model is None:
        yield Delta(said := f"There is no {kind} model I may use here{sir}.")
        yield Completed(said)
        return
    yield Stage(f"Thinking the {kind} through")
    talk = "\n".join(
        f"{'Owner' if m.get('role') == 'user' else 'You'}: {' '.join(str(m.get('content') or '').split())[:400]}"
        for m in history[-4:]
        if m.get("role") in ("user", "assistant")
    )
    planned = _film if kind == "video" else _paint
    order = await planned(how, text, model, studio, ask, workspace, before, talk, wanted)
    if isinstance(order, str):
        words = REFUSALS.get(order, "The model gave me no usable description{sir}. Please ask me again.")
        yield Delta(said := words.format(sir=sir, thing=kind, things=f"{kind}s"))
        yield Completed(said)
        return
    job, known = order.job, await asyncio.to_thread(studio.learned, order.job.model)
    if known is not None and (share := known.options.get("share")) and not job.source:
        # "Optimise" found that this card holds only smaller ones.
        size = _smaller(job.width, job.height, float(share), 32 if kind == "video" else 16)
        job = replace(job, width=size[0], height=size[1])
    verb = "filming" if kind == "video" else "painting"
    takes = "a few minutes" if kind == "video" else "a moment"
    opening = f"I am {verb} it now. That takes {takes}. " if spoken else ""
    if opening:
        yield Delta(opening)
    ending = ".mp4" if kind == "video" else ".png"
    path = documents.new_file(workspace, FOLDERS[kind], order.title, ending)
    call = uuid4().hex
    yield ToolStarted(call, TOOLS[kind], f"{verb.capitalize()} with {job.model.name}", path.name)
    began, made_of, why, clip = time.monotonic(), b"", "", None
    try:
        await room()
        shown, begun = "", False
        loading = f"Loading {job.model.name}"
        if await asyncio.to_thread(studio.on_slow_drive, job.model):
            loading += " from a slow drive, which takes minutes"
        async with contextlib.aclosing(studio.paint(job)) as steps:
            async for step in steps:
                if isinstance(step, Painted):
                    made_of = step.data
                    continue
                begun = begun or (step.stage != "reading" and bool(step.done))
                if step.stage == "loading" and begun:
                    continue  # a model that is larger than the card is handed over in parts, at every step
                if step.stage == "reading":
                    label = f"Reading {job.model.name} from the drive, {step.done} percent"
                else:
                    label = _label(step, verb.capitalize(), loading, kind)
                if label != shown:
                    yield Stage(shown := label)
        if kind == "video":
            yield Stage("Putting the video together")
            note = f"Made with AI: {job.model.name}, by V.O.I.D."
            clip = await asyncio.to_thread(reel.finish, made_of, path, order.title, note)
        else:
            await asyncio.to_thread(path.write_bytes, made_of)
            if not await asyncio.to_thread(_opens, path):
                why = "the file did not open again"
    except (EngineError, LibraryError, ReelError) as e:
        why = str(e)
    if why:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        yield ToolFinished(call, TOOLS[kind], f"No {kind}: {why}", False, {})
        yield Delta(said := f"The {kind} did not work out{sir}. {why[0].upper()}{why[1:].rstrip('.')}.")
        yield Completed(opening + said)
        return
    width, height = (clip.width, clip.height) if clip is not None else (job.width, job.height)
    made = Made(
        path.name, order.plan, order.title, order.shape, job.seed, width, height, kind, order.seconds,
        wanted.model, wanted.quick,
    )  # fmt: skip
    await asyncio.to_thread(_keep, workspace, key, made)
    shown_as = {"name": path.name, "path": path.relative_to(workspace).as_posix(), "location": str(path)}
    detail = {"file": shown_as, kind: True, "width": width, "height": height, "output": order.plan}
    took = f"{round(time.monotonic() - began)} s"
    length = _length(clip)
    yield ToolFinished(
        call, TOOLS[kind], f"{path.name}: {width} by {height} pixels, {length}{took}", True, detail
    )
    said = f"Here is **{order.title}**{sir}, {length}{width} by {height} pixels."
    if order.drawn:
        said += " It is painted, as someone real is in it."
        if kind == "picture" and THUMBNAIL.search(text):
            said += " Attach photos of them and I make it with those instead."
    yield Delta(said)
    options = [] if spoken else await asyncio.to_thread(_next, kind, studio)
    yield Completed(opening + said, extra={"options": options} if options else {})


async def from_photos(
    how: How,
    text: str,
    *,
    ask: Ask,
    workspace: Path,
    key: str,
    before: Made | None = None,
    address: str = "",
    wanted: Wanted | None = None,
) -> AsyncIterator[Chunk]:
    """A thumbnail from the photos in the message. It needs no picture model and no graphics card."""
    sir = f", {address}" if address else ""
    said, photos = thumbnail.split(text)
    now = thumbnail.read_note(before.layout) if before is not None and how != "new" else None
    if how == "move":
        yield Delta(
            words := f"A thumbnail from photos stays still{sir}. I can change its words, colours and order."
        )
        yield Completed(words)
        return
    every = list(dict.fromkeys([*(now.photos if now else ()), *photos]))
    used = every[: thumbnail.MOST]
    yield Stage("Choosing the words")
    another, form = how == "again", thumbnail.CHANGE_FORM if now and how == "change" else thumbnail.FORM
    order = thumbnail.order(said, used, now, another=another)
    chosen = thumbnail.read_words(await ask(order, form)) or thumbnail.read_words(await ask(order, form))
    if chosen is not None and not chosen.refuse and thumbnail.same_words(chosen, now, another=another):
        order = thumbnail.order(said, used, now, another=another, not_again=True)
        chosen = thumbnail.read_words(await ask(order, form)) or chosen
    judged = chosen and Plan(prompt=f"{chosen.title} {chosen.line}", refuse=chosen.refuse, why=chosen.why)
    why = not_allowed(said, judged) if judged else "nothing usable"
    if chosen is None or why:
        answer = REFUSALS.get(why, "The model gave me no usable words{sir}. Please ask me again.")
        yield Delta(answer := answer.format(sir=sir, thing="thumbnail", things="thumbnails"))
        yield Completed(answer)
        return
    named = shape_in(said) or (wanted.shape if wanted is not None else "")
    shape = thumbnail.shape_of(named, now.shape if now else "wide")
    if now is not None and how == "change":
        layout = replace(thumbnail.changed(now, chosen, used, said), shape=shape)
    else:
        layout = thumbnail.Layout(
            photos=thumbnail.arranged(used, chosen.order),
            title=chosen.title,
            line=chosen.line,
            ground=chosen.ground,
            ink=chosen.ink,
            shape=shape,
            seed=_seed(),
        )
    if layout == now:
        answer = f"I can change the words, the colours, the order and the photos of it{sir}. Which of these, and how?"
        yield Delta(answer)
        yield Completed(answer)
        return
    call, began, at = uuid4().hex, time.monotonic(), [0]
    path = documents.new_file(workspace, FOLDERS["picture"], layout.title, ".png")
    yield ToolStarted(call, TOOLS["picture"], "Making the thumbnail from your photos", path.name)

    def work() -> bytes:
        images = [thumbnail.load(workspace, photo) for photo in layout.photos]
        people = thumbnail.cut_all(images, lambda number: at.__setitem__(0, number))
        at[0] = -1
        return thumbnail.compose(people, layout)

    job, shown = asyncio.create_task(asyncio.to_thread(work)), 0
    try:
        while not job.done():
            await asyncio.wait([job], timeout=0.1)
            if at[0] != shown:
                shown = at[0]
                putting = "Putting it together"
                yield Stage(putting if shown < 0 else f"Cutting out photo {shown} of {len(layout.photos)}")
        await asyncio.to_thread(path.write_bytes, job.result())
    except Exception as e:
        if not isinstance(e, LibraryError):
            log.exception("The thumbnail failed")
        why = str(e) if isinstance(e, LibraryError) else "The log has the details."
        yield ToolFinished(call, TOOLS["picture"], f"No thumbnail: {why}", False, {})
        yield Delta(answer := f"The thumbnail did not work out{sir}. {why}")
        yield Completed(answer)
        return
    width, height = thumbnail.SIZES[layout.shape]
    made = Made(
        path.name, layout.title, layout.title, layout.shape, layout.seed, width, height, layout=layout.note()
    )
    await asyncio.to_thread(_keep, workspace, key, made)
    shown_as = {"name": path.name, "path": path.relative_to(workspace).as_posix(), "location": str(path)}
    detail = {"file": shown_as, "picture": True, "width": width, "height": height, "output": layout.title}
    took = f"{round(time.monotonic() - began)} s"
    yield ToolFinished(
        call, TOOLS["picture"], f"{path.name}: {width} by {height} pixels, {took}", True, detail
    )
    answer = f"Here is **{layout.title}**{sir}, {width} by {height} pixels, made from your photos."
    if len(every) > len(used):
        answer += f" More than {thumbnail.MOST} do not fit, so I left the others out."
    yield Delta(answer)
    other = "red" if layout.ground != "red" else "blue"
    yield Completed(
        answer,
        extra={"options": ["Another one", "Give it another title", f"Make the background {other}"]},
    )


def settings_for(kind: Kind, how: How, wanted: Wanted | None, before: Made | None) -> Wanted:
    """What the owner set for this one. Another one, or the same with a change, keeps what was set for the last."""
    if wanted is not None and wanted.kind == kind:
        return wanted
    if before is not None and before.kind == kind and how in ("again", "change"):
        return Wanted(kind=kind, model=before.model, quick=before.quick)
    return Wanted(kind=kind)


def _label(step: Step, verb: str, loading: str, kind: Kind) -> str:
    # The engine reads each part of the model when it first needs it, so everything before the first step is loading.
    before = step.stage in ("", "loading", "preparing", "conditioning")
    if before or (step.stage == "sampling" and not step.done):
        return loading
    if step.stage == "sampling" and step.total:
        return f"{verb}, step {step.done} of {step.total}"
    return _STAGES.get(step.stage, verb).format(thing=kind)


def _length(clip: Reel | None) -> str:
    if clip is None:
        return ""
    return f"{clip.seconds:.0f} seconds{' with sound' if clip.sound else ''}, "


def _next(kind: Kind, studio: Studio) -> list[str]:
    if kind == "video":
        return ["Another one", "Make it slower", "Make it at night"]
    options = ["Another one", "Make it wider", "As an oil painting"]
    return [*options, "Make it move"] if studio.ready("video") else options


def _seed() -> int:
    return random.randrange(1, 2**31)  # noqa: S311 - a picture, not a secret


async def _plan(order: str, form: dict[str, Any], text: str, ask: Ask, *, film: bool = False) -> Plan | str:
    """What the chat model made of the wish, or why it is not done."""
    plan = read_plan(await ask(order, form)) or read_plan(await ask(order, form))
    if plan is None:
        return "nothing usable"
    if why := not_allowed(text, plan):
        return why if why in REFUSALS else "unsaid"
    without_actors(plan)
    if plan.real_person:
        draw(plan, film=film)
    return plan


async def _paint(
    how: How,
    text: str,
    model: PictureModel,
    studio: Studio,
    ask: Ask,
    workspace: Path,
    before: Made | None,
    talk: str,
    wanted: Wanted,
) -> _Order | str:
    quick = wanted.quick or is_quick(text)
    if how == "again" and before is not None:
        shape = wanted.shape or before.shape
        job = Job(model, before.prompt, *await _size(shape, quick), _seed())
        return _Order(job, before.prompt, before.title, shape)
    changed = before if how == "change" else None
    # A format that is still set from the last picture is no wish for another one.
    chosen = "" if changed is not None and wanted.shape == changed.shape else wanted.shape
    named = chosen or shape_in(text)
    if changed is not None and not named:
        editor = await asyncio.to_thread(studio.editor)
        source = await asyncio.to_thread(_bytes, workspace / FOLDERS["picture"] / changed.name)
        if editor is not None and source:
            plan = await _plan(edit_prompt(text, changed.prompt), EDIT_FORM, text, ask)
            if isinstance(plan, str):
                return plan
            if plan.instruction:
                width, height = changed.width, changed.height
                job = Job(editor, plan.instruction, width, height, _seed(), source)
                return _Order(job, plan.prompt, changed.title, changed.shape, drawn=plan.real_person)
    order = plan_prompt(text, changed.prompt if changed else "", "" if changed else talk)
    plan = await _plan(order, PLAN_FORM, text, ask)
    if isinstance(plan, str):
        return plan
    shape = named or (changed.shape if changed else plan.shape)
    # The same start keeps what was not to change recognisable.
    seed, title = (changed.seed, changed.title) if changed else (_seed(), plan.title or "Picture")
    job = Job(model, plan.prompt, *await _size(shape, quick), seed)
    return _Order(job, plan.prompt, title, shape, drawn=plan.real_person)


async def _size(shape: str, quick: bool) -> tuple[int, int]:
    room = await asyncio.to_thread(pc.graphics_memory_gb)
    return size_for(shape, await asyncio.to_thread(library.screen), room or 8.0, quick)


async def _film(
    how: How,
    text: str,
    model: PictureModel,
    _studio: Studio,
    ask: Ask,
    workspace: Path,
    before: Made | None,
    talk: str,
    wanted: Wanted,
) -> _Order | str:
    room = await asyncio.to_thread(pc.graphics_memory_gb) or 8.0
    kept_s = before.seconds if before is not None and how != "new" else 0.0
    seconds = wanted.seconds or seconds_in(text) or kept_s
    frames = film_frames(seconds, model.fps, room)
    lasts = frames / model.fps
    source = b""
    if how == "move" and before is not None:
        source = await asyncio.to_thread(_bytes, workspace / FOLDERS["picture"] / before.name)
        order = film_prompt(text, lasts, picture=before.prompt)
    else:
        order = film_prompt(
            text, lasts, before=before.prompt if before and how == "change" else "", talk=talk
        )
    if how == "again" and before is not None:
        plan: Plan | str = Plan(prompt=before.prompt, title=before.title, shape=before.shape)
    else:
        plan = await _plan(order, PLAN_FORM, text, ask, film=True)
    if isinstance(plan, str):
        return plan
    kept = before if how in ("again", "change") else None
    shape = wanted.shape or shape_in(text) or (kept.shape if kept else plan.shape)
    first = (before.width, before.height) if source and before is not None else (0, 0)
    width, height = film_size(shape, room, wanted.quick or is_quick(text), first, frames)
    seed = kept.seed if kept and how == "change" else _seed()
    title = kept.title if kept else plan.title or (before.title if before else "Video")
    job = Job(model, plan.prompt, width, height, seed, source, frames)
    return _Order(job, plan.prompt, title, shape, lasts, plan.real_person)


def _bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _opens(path: Path) -> bool:
    from PIL import Image

    try:
        with Image.open(path) as image:
            image.load()
            return image.width > 0
    except OSError:
        return False
