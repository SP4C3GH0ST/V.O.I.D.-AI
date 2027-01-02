"""Pictures and videos: the wish, where the models lie, fetching, and making them with a small stand-in engine."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import sys
import threading
import zipfile
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from void.models import pc
from void.personal import models
from void.pictures import catalog, library, reel, studio, wish
from void.pictures import engine as engine_module
from void.pictures.catalog import MODELS, Build, Part, PictureModel, Role
from void.pictures.engine import (
    FROM_THE_FILE,
    ITS_OWN,
    LEFT_OVER,
    MEMORY_LEFT,
    Engine,
    EngineError,
    Job,
    Painted,
    Step,
    fetch,
    keep,
    read_ahead,
    to_keep,
)
from void.pictures.library import LibraryError
from void.pictures.studio import Studio, make
from void.pictures.wish import Made, Plan
from void.runtime.base import Chunk, Completed, Delta, Stage, ToolFinished, ToolStarted

# Understanding


@pytest.mark.parametrize(
    "said",
    [
        "Draw a dragon over a neon city",
        "Hey VOID, can you generate an image of a red fox in the snow?",
        "make me a wallpaper with rain on glass",
        "I want a logo for my coffee shop called Bean There",
        "create a cinematic photo of a lighthouse at night",
        "a picture of an old man fixing a radio",
        "paint me a quiet harbour",
        "Listen. I want you to create a poster for a jazz night",
    ],
)
def test_a_picture_is_wanted(said: str) -> None:
    assert wish.wish(said) == "new"


@pytest.mark.parametrize(
    "said",
    [
        "show me the picture I made yesterday",
        "what is in this image?",
        "open my photos",
        "find a picture of a fox on the web",
        "make a presentation about solar power with pictures",
        "draw a chart of my spending",
        "draw a conclusion from that",
        "take a screenshot",
        "create an HTML page with a hero image",
        "make a picture every morning",
        "how do I paint a wall?",
        "tell me about Picasso",
        "make it darker",
        "",
    ],
)
def test_other_things_are_no_picture(said: str) -> None:
    assert wish.wish(said) is None


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("another one", "again"),
        ("do it again please", "again"),
        ("make it darker", "change"),
        ("As an oil painting", "change"),
        ("add a small boat", "change"),
        ("draw a horse", "new"),
        ("make the volume louder", None),
        ("thank you", None),
        ("open Spotify", None),
    ],
)
def test_right_after_a_picture_short_words_mean_it(said: str, kind: str | None) -> None:
    assert wish.wish(said, had_picture=True) == kind


@pytest.mark.parametrize(
    ("said", "shape"),
    [
        ("a phone wallpaper", "screen"),
        ("a 16:9 picture", "wide"),
        ("make it wider", "wide"),
        ("a logo", "square"),
        ("a movie poster", "portrait"),
        ("a fox", ""),
    ],
)
def test_the_named_format_counts(said: str, shape: str) -> None:
    assert wish.shape_in(said) == shape


@pytest.mark.parametrize("shape", [*wish.SHAPES, "screen", "unknown"])
@pytest.mark.parametrize("room", [4.0, 10.0, 24.0])
def test_sizes_fit_the_model(shape: str, room: float) -> None:
    width, height = wish.size_for(shape, (5120, 1440), room)
    assert width % 16 == 0 and height % 16 == 0
    assert 256 <= min(width, height) and max(width, height) <= wish.LONGEST
    assert width * height <= 1_650_000  # above that Krea 2 leaves a pattern of dots


def test_a_wallpaper_has_the_shape_of_the_screen() -> None:
    width, height = wish.size_for("screen", (5120, 1440))
    assert width / height == pytest.approx(5120 / 1440, rel=0.03)


def test_a_plan_is_read_from_the_form() -> None:
    raw = {"refuse": False, "why": "", "title": ' "Red Fox." ', "shape": "photo", "prompt": "A red\n fox"}
    plan = wish.read_plan(json.dumps(raw))
    assert plan is not None and (plan.title, plan.prompt) == ("Red Fox", "A red fox")
    assert wish.read_plan("no form") is None and wish.read_plan('{"prompt": ""}') is None


@pytest.mark.parametrize(
    ("said", "plan", "why"),
    [
        ("a fox", Plan(prompt="A red fox"), ""),
        ("a naked mole rat", Plan(prompt="A naked mole rat in a tunnel"), ""),
        ("a nude woman", Plan(prompt="A portrait"), "sexual"),
        ("something", Plan(prompt="An erotic scene"), "sexual"),
        ("four players of this season", Plan(prompt="Four players", real_person=True), ""),
        ("that", Plan(prompt="A photo", refuse=True, why="minor"), "minor"),
        ("that", Plan(prompt="A photo", refuse=True), "unsaid"),
    ],
)
def test_what_is_not_painted(said: str, plan: Plan, why: str) -> None:
    assert wish.not_allowed(said, plan) == why


def test_a_character_stays_lifelike_and_the_actor_is_left_out() -> None:
    plan = Plan(
        prompt="A lifelike photo of Jane Roe's Night Owl in a dark suit, beside JANE ROE\u2019s motorbike.",
        title="Jane Roe Night Owl",
        actors=["Jane Roe", " "],
    )
    assert wish.not_allowed("a hyper realistic edit of Jane Roe's Night Owl", plan) == ""
    wish.without_actors(plan)
    assert plan.prompt == "A lifelike photo of Night Owl in a dark suit, beside motorbike."
    assert plan.title == "Night Owl"


@pytest.mark.parametrize(
    "said",
    [
        "make a thumbnail",
        "create a thumbmail for youtube for the premier league, four players in front",
        "create a thumbnail for my youtube video about tea",
        "even make hyper realistic edit of a masked hero fighting a villain in armour",
        "make a cinematic edit of a knight in the rain",
    ],
)
def test_thumbnails_and_edits_are_pictures(said: str) -> None:
    assert wish.wish(said) == "new" and wish.film(said) is None


@pytest.mark.parametrize(
    "said",
    [
        "make an edit to my code",
        "edit the report",
        "show me the thumbnail",
        "create an HTML page with thumbnails",
    ],
)
def test_other_edits_are_not(said: str) -> None:
    assert wish.wish(said) is None


def test_someone_real_is_drawn_and_not_refused() -> None:
    plan = Plan(
        prompt="A photorealistic photo of a known player, shot on an 85mm lens, in a stadium.",
        instruction="Make the photo brighter.",
        real_person=True,
    )
    wish.draw(plan)
    once = plan.prompt
    assert once.startswith(wish.DRAWN) and "known player" in once and "stadium" in once
    assert not any(word in f"{once} {plan.instruction}".lower() for word in ("photo", "realistic", "85mm"))
    wish.draw(plan)
    assert plan.prompt == once
    wish.draw(film := Plan(prompt="Realistic footage of a singer on a stage", real_person=True), film=True)
    assert film.prompt.startswith(wish.ANIMATED) and "ealistic" not in film.prompt
    for order in (wish.plan_prompt("x"), wish.film_prompt("x", 5), wish.edit_prompt("x", "y")):
        assert "never a reason to refuse" in order and "{" not in order
    assert str(date.today().year) in wish.plan_prompt("x")


# Files


def _part(role: Role, folder: str, content: bytes) -> Part:
    digest = hashlib.sha256(content).hexdigest()
    return Part(role, folder, f"{role}.bin", len(content), digest, f"https://files.test/{role}.bin")


CONTENT: dict[Role, bytes] = {"diffusion_model": b"d" * 900, "llm": b"l" * 500, "vae": b"v" * 100}
SMALL = PictureModel(
    "small", "Small", "Nobody", "For tests", "Test licence", "https://files.test/licence",
    tuple(_part(role, f"{role}s", content) for role, content in CONTENT.items()), 8, 1.0, "euler",
)  # fmt: skip
EDITOR = PictureModel(
    "editor", "Editor", "Nobody", "Changes pictures", "Test licence", "https://files.test/licence",
    (*SMALL.parts[1:], _part("connector", "text_encoders", b"c" * 70)), 4, 1.0, "euler", edits=True,
)  # fmt: skip
REEL = PictureModel(
    "reel", "Reel", "Nobody", "Films", "Film licence", "https://files.test/licence",
    (*SMALL.parts, _part("audio_vae", "vaes", b"a" * 60), _part("adapter", "loras", b"p" * 40)), 4, 1.0, "euler",
    kind="video", terms="Not for use on the moon.", barred=frozenset({"XM"}), fps=24,
)  # fmt: skip


@pytest.fixture
def shelf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A PC whose model folders all lie in the test's own folder."""
    monkeypatch.setattr(library, "SPARE", 0)
    monkeypatch.setattr(models, "candidates", lambda: [tmp_path / "ollama"])
    monkeypatch.setattr(models, "_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(library, "_from_comfy", lambda: iter([tmp_path / "comfy"]))
    monkeypatch.setattr(library, "slow", lambda _folder: False)
    monkeypatch.setattr(pc, "slow", lambda _folder: False)
    monkeypatch.setattr(pc, "country", lambda: "XX")
    monkeypatch.setattr(library, "fixed_drives", list)
    monkeypatch.setattr(studio, "load_choices", dict)
    saved: dict[str, str] = {}
    monkeypatch.setattr(models, "load_models", lambda: dict(saved))
    monkeypatch.setattr(models, "save_models", lambda more: saved.update(more))
    return tmp_path


def _studio(shelf: Path, engine: Engine | None = None, *more: PictureModel) -> Studio:
    return Studio(shelf / "data", engine, (SMALL, *more), (SMALL, *more))


def _fill(folder: Path, *roles: str, model: PictureModel = SMALL) -> None:
    letters = {"connector": b"c" * 70, "audio_vae": b"a" * 60, "adapter": b"p" * 40, **CONTENT}
    for part in model.parts:
        if part.role in roles or not roles:
            path = folder / part.folder / part.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(letters[part.role])


def test_the_complete_copy_is_the_one_used(shelf: Path) -> None:
    assert library.find(SMALL) is None
    _fill(shelf / "ollama" / "image", "vae")
    _fill(shelf / "comfy")
    found = library.find(SMALL)
    assert found is not None and found.complete and found.folder == shelf / "comfy"


def test_a_file_of_the_wrong_size_does_not_count(shelf: Path) -> None:
    _fill(shelf / "comfy")
    (shelf / "comfy" / "vaes" / "vae.bin").write_bytes(b"half")
    found = library.find(SMALL)
    assert found is not None and not found.complete and set(found.parts) == {"diffusion_model", "llm"}


def test_every_drive_with_room_is_offered_once_and_the_fast_one_first(
    shelf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(library, "_volume", lambda path: path.parts[len(shelf.parts) :][:1])
    monkeypatch.setattr(library, "fixed_drives", lambda: [shelf / "ollama", shelf / "fast", shelf / "full"])
    monkeypatch.setattr(library, "free", lambda folder: 0 if "full" in folder.parts else 10**9)
    monkeypatch.setattr(library, "slow", lambda folder: "fast" not in folder.parts)
    offered = [p.relative_to(shelf).as_posix() for p in library.targets(None, SMALL)]
    assert offered == ["fast/VOID models/image", "ollama/image", "data/models/image"]
    # With all but one small file here, a drive only needs room for that file.
    _fill(shelf / "comfy", "diffusion_model", "llm")
    rest = next(p.size for p in SMALL.parts if p.role == "vae")
    monkeypatch.setattr(library, "free", lambda _folder: library.SPARE + rest)
    assert library.targets(library.find(SMALL), SMALL) and not library.targets(None, SMALL)


@pytest.mark.parametrize("same_drive", [True, False])
def test_moving_leaves_one_whole_copy(shelf: Path, monkeypatch: pytest.MonkeyPatch, same_drive: bool) -> None:
    _fill(shelf / "comfy")
    to = shelf / "own" / "image"
    if not same_drive:
        monkeypatch.setattr(library, "_volume", lambda path: "x" if "own" in path.parts else "y")
    seen: list[int] = []
    found = library.find(SMALL)
    assert found is not None
    moved = library.bring(found, to, lambda done, _total: seen.append(done), SMALL)
    assert moved.complete and moved.folder == to and library.own_folder() == to
    assert seen[-1] == SMALL.size and seen == sorted(seen)
    assert not list((shelf / "comfy").rglob("*.bin")) and not list(to.rglob("*.part"))


def test_a_bad_copy_never_costs_the_original(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fill(shelf / "comfy")
    monkeypatch.setattr(library, "_volume", lambda path: "x" if "own" in path.parts else "y")
    monkeypatch.setattr(library, "digest", lambda *_: "something else")
    found = library.find(SMALL)
    assert found is not None
    with pytest.raises(LibraryError, match="nothing was removed"):
        library.bring(found, shelf / "own", lambda *_: None, SMALL)
    assert library.look_in(shelf / "comfy", SMALL).complete and not list((shelf / "own").rglob("*.*"))


# Fetching

BODY = bytes(range(256)) * 40


def _serve(content: bytes = BODY, ranges: bool = True) -> tuple[httpx.AsyncClient, list[str]]:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        wanted = request.headers.get("Range", "")
        asked.append(wanted)
        if wanted and ranges:
            return httpx.Response(206, content=content[int(wanted[6:-1]) :])
        return httpx.Response(200, content=content)

    return httpx.AsyncClient(transport=httpx.MockTransport(answer)), asked


@pytest.mark.parametrize("ranges", [True, False])
async def test_a_broken_off_download_goes_on(tmp_path: Path, ranges: bool) -> None:
    to = tmp_path / "model.bin"
    (tmp_path / "model.bin.part").write_bytes(BODY[:1000])
    client, asked = _serve(ranges=ranges)
    async with client:
        await fetch(
            "https://files.test/m", to, len(BODY), hashlib.sha256(BODY).hexdigest(), lambda *_: None, client
        )
    assert to.read_bytes() == BODY and asked == ["bytes=1000-"]


@pytest.mark.parametrize("content", [BODY[:-1], BODY[:-1] + b"!", BODY + b"more"])
async def test_a_wrong_download_is_thrown_away(tmp_path: Path, content: bytes) -> None:
    client, _ = _serve(content)
    async with client:
        with pytest.raises(EngineError, match="thrown away"):
            await fetch(
                "https://files.test/m",
                tmp_path / "m",
                len(BODY),
                hashlib.sha256(BODY).hexdigest(),
                lambda *_: None,
                client,
            )
    assert not _files(tmp_path)


def _files(folder: Path, pattern: str = "*") -> list[str]:
    return sorted(p.name for p in folder.rglob(pattern) if p.is_file())


def _archive(entries: dict[str, bytes]) -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as packed:
        for name, content in entries.items():
            packed.writestr(name, content)
    return held.getvalue()


def _build(content: bytes, program: str = "painter.py") -> Build:
    return Build(
        "stand-in", "v1", "MIT", "https://files.test", "https://files.test/e.zip", len(content),
        hashlib.sha256(content).hexdigest(), program,
    )  # fmt: skip


async def test_the_engine_is_there_only_once_it_is_complete(tmp_path: Path) -> None:
    packed = _archive({"bin/painter.py": b"pass"})
    engine = Engine(tmp_path, _build(packed))
    client, _ = _serve(packed)
    assert engine.program() is None
    async with client:
        await engine.install(lambda *_: None, client)
    assert engine.program() == engine.home / "bin" / "painter.py"
    assert [p.name for p in (tmp_path / "engines" / "pictures").iterdir()] == ["v1"]


@pytest.mark.parametrize("entries", [{"../out.txt": b"x"}, {"readme.txt": b"no program"}])
async def test_a_strange_archive_is_refused(tmp_path: Path, entries: dict[str, bytes]) -> None:
    packed = _archive(entries)
    engine = Engine(tmp_path, _build(packed))
    client, _ = _serve(packed)
    async with client:
        with pytest.raises(EngineError):
            await engine.install(lambda *_: None, client)
    assert engine.program() is None and not _files(tmp_path, "out.txt")


# Painting


class _StandIn(Engine):
    def _command(
        self, program: Path, parts: Any, port: int, key_file: Path, flags: tuple[str, ...] = ()
    ) -> list[str]:
        return [sys.executable, *super()._command(program, parts, port, key_file, flags)[:-1]]


@pytest.fixture
def painter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _StandIn:
    monkeypatch.setattr(engine_module, "ASK_EVERY_S", 0.03)
    engine = _StandIn(tmp_path / "data", _build(b"", "painter.py"))
    engine.home.mkdir(parents=True)
    shutil.copy(Path(__file__).with_name("fake_painter.py"), engine.home / "painter.py")
    (engine.home / "ready.json").write_text("{}", encoding="utf-8")
    return engine


PARTS: dict[Role, Path] = {"diffusion_model": Path("d"), "llm": Path("l"), "vae": Path("v")}


async def test_a_picture_from_start_to_end(painter: _StandIn) -> None:
    seen = [s async for s in painter.paint(Job(SMALL, "a fox", 64, 48, 7), PARTS)]
    steps = [s for s in seen if isinstance(s, Step) and s.stage == "sampling"]
    assert steps and steps[-1] == Step("sampling", 8, 8)
    assert isinstance(seen[-1], Painted) and Image.open(io.BytesIO(seen[-1].data)).size == (64, 48)
    assert painter._proc is None and not list(painter._root.glob("key-*"))


async def test_from_a_slow_drive_what_reads_the_words_is_read_in_one_go_first(
    painter: _StandIn, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts: dict[Role, Path] = {}
    for role, size in (("diffusion_model", 60_000_000), ("llm", 90_000_000), ("vae", 10_000_000)):
        parts[role] = tmp_path / role  # type: ignore[index]
        parts[role].write_bytes(bytes(size))  # type: ignore[index]
    drive = [True]
    monkeypatch.setattr(pc, "slow", lambda _: drive[0])
    monkeypatch.setattr(pc, "free_memory", lambda: 16 * pc.GB)

    async def read() -> list[int]:
        return [s.done async for s in read_ahead(parts) if s.stage == "reading"]

    told = await read()
    assert told == sorted(told) and told[-1] == 99 and 5 < told[0] < 12 and len(told) == 11
    # Only as far as the memory goes, and not at all from a fast drive.
    monkeypatch.setattr(pc, "free_memory", lambda: MEMORY_LEFT + 20_000_000)
    assert len(await read()) == 3
    monkeypatch.setattr(pc, "free_memory", lambda: MEMORY_LEFT - 1)
    assert await read() == []
    drive[0] = False
    monkeypatch.setattr(pc, "free_memory", lambda: 16 * pc.GB)
    assert await read() == []
    drive[0] = True
    seen = [s async for s in painter.paint(Job(SMALL, "a fox", 64, 48, 7), parts)]
    stages = [s.stage for s in seen if isinstance(s, Step)]
    assert stages.index("starting") == stages.count("reading") > 0 and isinstance(seen[-1], Painted)


async def test_a_video_model_from_a_slow_drive_stays_in_the_memory(
    painter: _StandIn, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts: dict[Role, Path] = {**PARTS, "diffusion_model": tmp_path / "film.gguf"}
    parts["diffusion_model"].write_bytes(bytes(30_000_000))
    now: dict[str, Any] = {"slow": True, "card": 2.0, "free": ITS_OWN + LEFT_OVER + 40_000_000}
    monkeypatch.setattr(pc, "slow", lambda _: now["slow"])
    monkeypatch.setattr(pc, "graphics_memory_gb", lambda: now["card"])
    monkeypatch.setattr(pc, "card_in_use_gb", lambda: 0.5)
    monkeypatch.setattr(pc, "free_memory", lambda: now["free"])
    film = replace(SMALL, kind="video", fps=24)
    assert to_keep(film, parts) == (parts["diffusion_model"], 30_000_000)
    now["free"] -= 20_000_000
    assert to_keep(film, parts) == (parts["diffusion_model"], 20_000_000)
    # Not for a picture, from a fast drive, with too little memory, or when the card holds all of it.
    assert to_keep(SMALL, parts) is None
    for other in ({"slow": False}, {"free": ITS_OWN + LEFT_OVER + 9_000_000}, {"card": 24.0}):
        before = now | {}
        now |= other
        assert to_keep(film, parts) is None
        now |= before

    started: list[tuple[str, ...]] = []
    kept: list[tuple[Path, int]] = []
    start = painter._start

    async def starts(given: Any, more: tuple[str, ...] = ()) -> Any:
        started.append(more)
        return await start(given)

    monkeypatch.setattr(painter, "_start", starts)
    monkeypatch.setattr(engine_module, "keep", lambda path, most, *_: kept.append((path, most)))
    for model in (film, SMALL):
        seen = [s async for s in painter.paint(Job(model, "waves", 64, 48, 7, frames=9), parts)]
        assert isinstance(seen[-1], Painted)
    assert started == [(*film.flags, *FROM_THE_FILE), SMALL.flags]
    assert kept == [(parts["diffusion_model"], 20_000_000)]


@pytest.mark.parametrize("most", [0, 9_000_000, 20_000_000])
def test_a_file_is_held_until_that_is_enough(tmp_path: Path, most: int) -> None:
    path, here, enough = tmp_path / "a", threading.Event(), threading.Event()
    path.write_bytes(bytes(20_000_000))
    holding = threading.Thread(target=keep, args=(path, most, here, enough), daemon=True)
    holding.start()
    assert here.wait(5)
    holding.join(0.2)
    assert holding.is_alive()
    enough.set()
    holding.join(5)
    assert not holding.is_alive()
    path.unlink()
    here.clear()
    keep(path, most, here, enough)
    assert not here.is_set()


async def test_the_engine_ends_when_nobody_waits_any_more(painter: _StandIn) -> None:
    painting = painter.paint(Job(SMALL, "a fox", 64, 48, 7), PARTS)
    async for step in painting:
        if isinstance(step, Step) and step.stage == "sampling":
            break
    running = painter._proc
    assert running is not None and running.poll() is None
    await painting.aclose()
    assert running.poll() is not None and painter._proc is None


async def test_why_it_failed_is_said(painter: _StandIn) -> None:
    with pytest.raises(EngineError, match="out of memory"):
        [s async for s in painter.paint(Job(SMALL, "fail", 64, 48, 7), PARTS)]
    with pytest.raises(EngineError, match="could not find the graphics card"):
        [s async for s in painter.paint(Job(SMALL, "a fox", 64, 48, 7), {**PARTS, "vae": Path("broken")})]


# The whole way, as the chat sees it


def _asks(*answers: dict[str, Any]) -> tuple[Callable[[str, dict[str, Any]], Awaitable[str]], list[str]]:
    prompts: list[str] = []

    async def ask(prompt: str, _form: dict[str, Any]) -> str:
        prompts.append(prompt)
        return json.dumps(answers[min(len(prompts), len(answers)) - 1])

    return ask, prompts


FOX = {"refuse": False, "why": "", "title": "Red Fox", "shape": "square", "prompt": "A red fox in fresh snow"}


async def _no_room() -> None:
    return None


async def _all(events: AsyncIterator[Chunk]) -> list[Chunk]:
    return [e async for e in events]


async def test_a_picture_lands_in_the_chat_and_can_be_changed(
    shelf: Path, painter: _StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(library, "screen", lambda: (1920, 1080))
    monkeypatch.setattr(pc, "graphics_memory_gb", lambda: 8.0)
    monkeypatch.setattr(studio, "size_for", lambda shape, *_: (128, 64) if shape == "wide" else (64, 64))
    _fill(shelf / "comfy")
    painting, workspace = _studio(shelf, painter), shelf / "work"
    ask, prompts = _asks(FOX, FOX | {"prompt": "A red fox in fresh snow at night", "title": "Other"})
    freed: list[bool] = []

    async def room() -> None:
        freed.append(True)

    how: dict[str, Any] = {
        "studio": painting,
        "ask": ask,
        "room": room,
        "workspace": workspace,
        "key": "chat-1",
    }
    first = await _all(make("new", "a fox", history=[], **how))
    done = next(e for e in first if isinstance(e, ToolFinished))
    file = workspace / done.detail["file"]["path"]
    assert done.verified and done.detail["picture"] is True and Image.open(file).size == (64, 64)
    assert "Painting, step 8 of 8" in [e.label for e in first if isinstance(e, Stage)] and freed == [True]
    end = first[-1]
    assert (
        isinstance(end, Completed) and "**Red Fox**" in end.text and "Make it wider" in end.extra["options"]
    )

    history = [{"role": "user", "content": "a fox"}, {"role": "assistant", "content": end.text}]
    before = studio.last(workspace, "chat-1", history)
    assert before is not None and before.prompt == FOX["prompt"]
    assert studio.last(workspace, "chat-1", [{"role": "assistant", "content": "Something else"}]) is None

    wider = await _all(make("change", "make it wider, at night", history=history, before=before, **how))
    done = next(e for e in wider if isinstance(e, ToolFinished))
    assert Image.open(workspace / done.detail["file"]["path"]).size == (128, 64)
    assert "Its description:\nA red fox in fresh snow" in prompts[-1]
    after = studio.last(workspace, "chat-1", [{"role": "assistant", "content": "**Red Fox**"}])
    assert (
        after is not None
        and (after.seed, after.title) == (before.seed, "Red Fox")
        and "night" in after.prompt
    )

    asked = len(prompts)
    await _all(make("again", "another one", history=history, before=after, **how))
    again = studio.last(workspace, "chat-1", [{"role": "assistant", "content": "**Red Fox**"}])
    assert again is not None and again.prompt == after.prompt and again.seed != after.seed
    assert len(prompts) == asked and len(list((workspace / "images").glob("*.png"))) == 3


@pytest.mark.parametrize(
    ("said", "kind", "had", "means"),
    [
        ("a red fox in the snow", "picture", "", ("picture", "new")),
        ("what the weather feels like in Oslo", "picture", "", ("picture", "new")),
        ("make it darker", "picture", "picture", ("picture", "change")),
        ("Another one", "picture", "picture", ("picture", "again")),
        ("Make it move", "picture", "picture", ("video", "move")),
        ("waves at dusk", "video", "", ("video", "new")),
        ("Another one", "video", "video", ("video", "again")),
        ("a red fox in the snow", "video", "picture", ("video", "new")),
    ],
)
def test_with_the_button_on_any_words_describe_it(said: str, kind: Any, had: str, means: Any) -> None:
    found = wish.settled(said, kind, had_picture=had == "picture", had_video=had == "video")
    assert found == means


async def test_what_is_set_beside_the_message_box_counts(filming: dict[str, Any], painter: _StandIn) -> None:
    other = replace(SMALL, id="other", name="Other")
    filming["studio"].catalogue += (other,)
    sizes: list[tuple[Any, ...]] = []

    def size(shape: str, *more: Any) -> tuple[int, int]:
        sizes.append((shape, more[-1]))
        return (64, 64)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(studio, "size_for", size)
        ask, _ = _asks(FOX)
        wanted = wish.Wanted(kind="picture", model="other", shape="tall", quick=True)
        seen = await _all(make("new", "a fox", ask=ask, history=[], wanted=wanted, **filming))
        started = next(e for e in seen if isinstance(e, ToolStarted))
        assert started.label == "Painting with Other" and sizes == [("tall", True)]
        said = [{"role": "assistant", "content": "**Red Fox**"}]
        before = studio.last(filming["workspace"], "c", said)
        assert before is not None and (before.model, before.quick) == ("other", True)
        # Another one is made the same way, also with the button off.
        seen = await _all(make("again", "another one", ask=ask, history=[], before=before, **filming))
        assert next(e for e in seen if isinstance(e, ToolStarted)).label == "Painting with Other"
        assert sizes[-1] == ("tall", True)
        # The format that is still set is no wish to paint it all again.
        seen = await _all(
            make("change", "make it night", ask=ask, history=[], before=before, wanted=wanted, **filming)
        )
        assert len(sizes) == 3 or next(e for e in seen if isinstance(e, ToolStarted)).label.endswith("Editor")


def test_the_list_in_the_chat_names_what_can_be_made(shelf: Path, painter: _StandIn) -> None:
    _fill(shelf / "comfy")
    listed = _studio(shelf, painter, REEL).listed()
    assert [(m["id"], m["kind"], m["ready"], m["usual"]) for m in listed] == [
        ("small", "picture", True, True),
        ("reel", "video", False, True),
    ]
    painter.build = None
    assert _studio(shelf, painter, REEL).listed() == []


async def test_a_failed_picture_is_told_and_leaves_nothing(shelf: Path, painter: _StandIn) -> None:
    _fill(shelf / "comfy")
    ask, _ = _asks(FOX | {"prompt": "fail please"})
    workspace = shelf / "work"
    seen = await _all(
        make(
            "new", "a fox", studio=_studio(shelf, painter), ask=ask, room=_no_room, workspace=workspace,
            key="c", history=[], address="sir",
        )
    )  # fmt: skip
    assert not next(e for e in seen if isinstance(e, ToolFinished)).verified
    end = seen[-1]
    assert isinstance(end, Completed) and "did not work out, sir" in end.text and "out of memory" in end.text
    assert not list(workspace.rglob("*.png")) and studio.last(workspace, "c", []) is None


async def test_what_is_refused_never_reaches_the_engine(shelf: Path) -> None:
    ask, _ = _asks(FOX | {"refuse": True, "why": "minor"})
    seen = await _all(
        make(
            "new", "a photo of somebody", studio=_studio(shelf), ask=ask, room=_no_room,
            workspace=shelf / "work", key="c", history=[],
        )
    )  # fmt: skip
    assert not [e for e in seen if isinstance(e, ToolStarted)]
    assert "I do not make that picture" in "".join(e.text for e in seen if isinstance(e, Delta))


# Setting up


async def _finish(painting: Studio) -> None:
    assert painting._task is not None
    await painting._task


async def test_the_offer_names_what_is_fetched_and_from_where(shelf: Path) -> None:
    painting = _studio(shelf, Engine(shelf / "data", _build(b"x")))
    offer = studio.offer(painting.missing(SMALL), painting, "a fox", ", sir")
    assert "from GitHub" in offer.text and "Test licence" in offer.text and offer.text.endswith("Shall I?")
    assert offer.extra["options"] == ["Yes", "No"]
    assert wish.agreed(offer.extra["dialogue"]["ask"]) == "a fox" and wish.agreed("a fox") is None


async def test_setting_up_fetches_only_what_is_missing(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    packed = _archive({"painter.py": b"pass"})
    engine = Engine(shelf / "data", _build(packed))
    painting = _studio(shelf, engine)
    _fill(shelf / "ollama" / "image", "llm")
    served: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        served.append(request.url.path)
        name = request.url.path.strip("/").removesuffix(".bin")
        kept = {"e.zip": packed, **{str(role): content for role, content in CONTENT.items()}}
        return httpx.Response(200, content=kept[name])

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    before = painting.status()["models"][0]
    assert before["to_fetch"] == 1000 and not before["ready"] and before["folder"] == ""
    work = painting.set_up(SMALL)
    with pytest.raises(LibraryError, match="still being"):
        painting.set_up(SMALL)
    await _finish(painting)
    assert not work.error and work.done == work.total == len(packed) + 1000
    assert served == ["/e.zip", "/diffusion_model.bin", "/vae.bin"]
    now = painting.status()["models"][0]
    assert now["ready"] and now["own"] and now["used"] and now["folder"] == str(shelf / "ollama" / "image")


async def test_moving_goes_only_into_a_folder_that_was_offered(shelf: Path) -> None:
    painting = _studio(shelf, Engine(shelf / "data", _build(b"x")))
    _fill(shelf / "comfy")
    work = painting.move(SMALL, shelf / "elsewhere")
    await _finish(painting)
    assert "cannot take" in work.error and library.look_in(shelf / "comfy", SMALL).complete
    work = painting.move(SMALL, shelf / "ollama" / "image")
    await _finish(painting)
    assert not work.error and library.look_in(shelf / "ollama" / "image", SMALL).complete


def test_a_made_picture_is_a_png(painter: _StandIn, tmp_path: Path) -> None:
    good, bad = tmp_path / "a.png", tmp_path / "b.png"
    Image.new("RGB", (4, 4)).save(good)
    bad.write_bytes(base64.b64decode("iVBORw0KGgo="))
    assert studio._opens(good) and not studio._opens(bad)


def test_the_note_of_a_picture_survives_a_strange_chat_name(tmp_path: Path) -> None:
    made = Made("a.png", "p", "Fox", "photo", 1, 2, 3)
    studio._keep(tmp_path, "chat-../../x", made)
    assert (
        studio.last(tmp_path, "chat-../../x", [{"role": "assistant", "content": "Here is **Fox**"}]) == made
    )
    assert [p.parent for p in tmp_path.rglob("*.json")] == [tmp_path / ".stories"]


async def test_the_chat_asks_first_then_paints_and_gives_the_card_back(
    shelf: Path, painter: _StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    from void.runtime.assistant import AssistantRuntime

    _fill(shelf / "comfy")
    monkeypatch.setattr(studio, "size_for", lambda *_: (64, 64))
    said: list[tuple[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        said.append((request.url.path, body.get("keep_alive")))
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "m:1", "size_vram": 5}]})
        if request.url.path == "/api/show":
            return httpx.Response(404)
        answer = {
            "message": {"content": json.dumps(FOX) if "refuse" in str(body.get("format")) else "Hello."},
            "done": True,
        }
        return httpx.Response(200, text=json.dumps(answer))

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    rt = AssistantRuntime(
        "http://127.0.0.1:1", ("ollama/m:1",), shelf / "work", history, transport=httpx.MockTransport(handle)
    )
    painting = _studio(shelf, painter)
    rt.bind_pictures(painting)

    async def turn(text: str, **more: Any) -> list[Chunk]:
        return [c async for c in rt.stream(session_ref="s", model="ollama/m:1", text=text, **more)]

    try:
        (painter.home / "ready.json").rename(painter.home / "later")
        offer = (await turn("draw a red fox"))[-1]
        assert isinstance(offer, Completed) and offer.extra["options"] == ["Yes", "No"]
        (painter.home / "later").rename(painter.home / "ready.json")
        seen = await turn(offer.extra["dialogue"]["ask"])
        assert next(c for c in seen if isinstance(c, ToolFinished)).verified
        assert ("/api/generate", 0) in said and rt._returning is not None
        await rt._returning
        assert said[-1][0] in ("/api/chat", "/api/generate") and said[-1][1] != 0
        seen = await turn("what is a fox?")
        assert not [c for c in seen if isinstance(c, ToolStarted) and c.tool == "make_picture"]
        # The same words, with "Picture" on beside the message box.
        seen = await turn("what is a fox?", wanted=wish.Wanted(kind="picture"))
        assert next(c for c in seen if isinstance(c, ToolFinished) and c.tool == "make_picture").verified
        # An offer keeps what was set, for the "yes" that follows.
        (painter.home / "ready.json").rename(painter.home / "later")
        offer = (await turn("a fox", wanted=wish.Wanted(kind="picture", shape="tall")))[-1]
        assert isinstance(offer, Completed) and offer.extra["dialogue"]["make"]["shape"] == "tall"
    finally:
        await rt.aclose()


# Several models


def test_the_real_catalogue_is_in_order() -> None:
    assert len({m.id for m in MODELS}) == len(MODELS) and {m.kind for m in MODELS} == {"picture", "video"}
    seen: dict[str, str] = {}
    for model in MODELS:
        roles = [p.role for p in model.parts]
        assert len(set(roles)) == len(roles) and {"diffusion_model", "llm", "vae"} <= set(roles)
        assert model.licence and model.licence_url.startswith("https://")
        assert (model.fps > 0) == (model.kind == "video")
        for part in model.parts:
            assert len(part.sha256) == 64 and part.size > 0
            assert part.url.startswith("https://huggingface.co/") and part.url.endswith("/" + part.name)
            # Two files of one name would overwrite each other.
            assert seen.setdefault(f"{part.folder}/{part.name}", part.sha256) == part.sha256
    assert any("Apache" in m.licence for m in catalog.OFFERED if m.kind == "picture")
    assert (
        catalog.MINIMAX_H3.barred >= {"US", "GB", "KR", "DE", "FR"} and "IN" not in catalog.MINIMAX_H3.barred
    )


def test_a_part_two_models_share_is_fetched_once(shelf: Path) -> None:
    _fill(shelf / "ollama" / "image")
    painting = _studio(shelf, Engine(shelf / "data", _build(b"x")), REEL)
    assert {p.role for p in painting.missing(REEL).parts} == {"audio_vae", "adapter"}
    _fill(shelf / "ollama" / "video", "audio_vae", "adapter", model=REEL)
    assert painting.complete(REEL)
    found = library.find(REEL)
    assert found is not None and {p.parent.parent.name for p in found.parts.values()} == {"image", "video"}


def test_the_owner_s_pick_goes_first_then_what_fits(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    painting = _studio(shelf, None, EDITOR, REEL)
    assert painting.pick("picture") is SMALL and painting.editor() is None and not painting.ready("picture")
    _fill(shelf / "comfy", model=EDITOR)
    assert painting.pick("picture") is EDITOR and painting.editor() is EDITOR
    _fill(shelf / "comfy")
    assert painting.pick("picture") is SMALL
    monkeypatch.setattr(studio, "load_choices", lambda: {"picture": "editor"})
    assert painting.pick("picture") is EDITOR
    assert painting.pick("video") is REEL


def test_a_licence_that_leaves_the_country_out_is_kept(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fill(shelf / "comfy", model=REEL)
    painting = _studio(shelf, None, REEL)
    assert painting.pick("video") is REEL
    monkeypatch.setattr(pc, "country", lambda: "XM")
    assert painting.pick("video") is None and not painting.ready("video")
    assert [m["allowed"] for m in painting.status()["models"]] == [True, False]


async def test_a_copy_on_a_fast_drive_is_a_second_one(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fill(shelf / "comfy")
    painting = _studio(shelf)
    monkeypatch.setattr(library, "slow", lambda folder: "comfy" in folder.parts)
    work = painting.move(SMALL, shelf / "ollama" / "image", keep=True)
    await _finish(painting)
    assert not work.error and library.look_in(shelf / "comfy", SMALL).complete
    found = library.find(SMALL)
    assert found is not None and found.folder == shelf / "ollama" / "image" and library.own_folder() is None


# Videos


@pytest.mark.parametrize(
    "said",
    [
        "make a video of a dragon flying over a city",
        "Create a 5-second clip of waves at sunset",
        "hey void, can you generate a cinematic video of a robot walking in the rain?",
        "a video of a cat playing piano",
        "animation of a paper boat",
        "make me a short movie about a lighthouse keeper",
    ],
)
def test_a_video_is_wanted(said: str) -> None:
    assert wish.film(said) == "new" and wish.wish(said) is None


@pytest.mark.parametrize(
    "said",
    [
        "play a video of a cat on youtube",
        "download this video",
        "record a video of my screen",
        "write a video script about coffee",
        "make a list of videos to watch",
        "make a web page with a video of a fox",
        "find a video about welding",
        "draw a dragon",
        "make a video every morning",
        "what is a video codec?",
        "cut the video at ten seconds",
        "",
    ],
)
def test_other_things_are_no_video(said: str) -> None:
    assert wish.film(said) is None


@pytest.mark.parametrize(
    ("said", "how"),
    [
        ("animate it", "move"),
        ("make it move", "move"),
        ("turn this picture into a video", "move"),
        ("make a video of it", "move"),
        ("bring the picture to life", "move"),
        ("make a video of a fox", "new"),
        ("make it darker", None),
        ("another one", None),
    ],
)
def test_a_finished_picture_can_start_to_move(said: str, how: str | None) -> None:
    assert wish.film(said, had_picture=True) == how


@pytest.mark.parametrize(
    ("said", "how"),
    [
        ("another one", "again"),
        ("make it slower", "change"),
        ("make the music louder", None),
        ("draw a horse", None),
    ],
)
def test_right_after_a_video_short_words_mean_it(said: str, how: str | None) -> None:
    assert wish.film(said, had_video=True) == how


def test_the_length_that_was_named_counts() -> None:
    assert [wish.seconds_in(s) for s in ("a ten second clip", "an 8-second video", "half a day")] == [
        10,
        8,
        0,
    ]
    assert [wish.film_frames(s, 24) for s in (0, 5, 8, 60)] == [124, 124, 192, 243]
    assert wish.film_frames(60, 24, 12.0) <= 125
    assert all((wish.film_frames(s, 24) - 5) % 17 == 0 for s in range(1, 20))


@pytest.mark.parametrize("shape", [*wish.SHAPES, "unknown"])
@pytest.mark.parametrize("room", [12.0, 16.0])
def test_video_sizes_fit_the_model(shape: str, room: float) -> None:
    width, height = wish.film_size(shape, room)
    assert width % 32 == 0 and height % 32 == 0 and width * height <= wish.FILM_LARGE * 1.1


def test_a_long_video_is_smaller_so_that_it_takes_no_longer() -> None:
    short, long = (wish.film_size("wide", frames=wish.film_frames(s, 24)) for s in (5, 10))
    assert short[0] > long[0] and long[0] * long[1] * 243 <= wish.FILM_WORK * 1.1


def test_a_video_from_a_picture_has_its_shape() -> None:
    width, height = wish.film_size("wide", first=(1000, 1500))
    assert width / height == pytest.approx(2 / 3, rel=0.06)


WAVES = {
    "refuse": False,
    "why": "",
    "title": "Slow Waves",
    "shape": "wide",
    "prompt": "Waves roll in at dusk",
}


@pytest.fixture
def filming(shelf: Path, painter: _StandIn, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(library, "screen", lambda: (1920, 1080))
    monkeypatch.setattr(pc, "graphics_memory_gb", lambda: 16.0)
    monkeypatch.setattr(studio, "size_for", lambda *_: (64, 64))
    monkeypatch.setattr(studio, "film_size", lambda *_: (128, 64))
    monkeypatch.setattr(studio, "film_frames", lambda *_: 22)
    _fill(shelf / "comfy")
    _fill(shelf / "comfy", model=REEL)
    return {
        "studio": _studio(shelf, painter, EDITOR, REEL),
        "room": _no_room,
        "workspace": shelf / "work",
        "key": "c",
    }


def _ordered(painter: _StandIn) -> dict[str, Any]:
    order: dict[str, Any] = json.loads((painter.home / "order.json").read_text(encoding="utf-8"))
    return order


async def test_a_video_lands_in_the_chat(filming: dict[str, Any], painter: _StandIn) -> None:
    ask, prompts = _asks(WAVES)
    seen = await _all(make("new", "a video of waves", kind="video", ask=ask, history=[], **filming))
    started = next(e for e in seen if isinstance(e, ToolStarted))
    assert (started.tool, started.label) == ("make_video", "Filming with Reel")
    done = next(e for e in seen if isinstance(e, ToolFinished))
    file = filming["workspace"] / done.detail["file"]["path"]
    assert done.verified and done.detail["video"] is True and file.suffix == ".mp4"
    assert file.parent.name == "videos" and "one shot of a few seconds" in prompts[0]
    clip = reel.look(file)
    assert (clip.width, clip.height, clip.sound) == (128, 64, True)
    assert clip.seconds == pytest.approx(22 / 24, abs=0.05)
    assert b"Made with AI: Reel" in file.read_bytes()
    order = _ordered(painter)
    assert order["path"] == "/sdcpp/v1/vid_gen" and order["video_frames"] == 22 and order["fps"] == 24
    assert order["lora"] == [{"path": "adapter.bin", "multiplier": 1.0}] and "init_image" not in order
    command = json.loads((painter.home / "command.json").read_text(encoding="utf-8"))
    assert Path(command[command.index("--lora-model-dir") + 1]).name == "loras" and "--audio-vae" in command
    end = seen[-1]
    assert isinstance(end, Completed) and "**Slow Waves**" in end.text and "with sound" in end.text
    after = studio.last(filming["workspace"], "c", [{"role": "assistant", "content": end.text}])
    assert after is not None and after.kind == "video" and after.seconds > 0


async def test_a_picture_starts_to_move(filming: dict[str, Any], painter: _StandIn) -> None:
    ask, prompts = _asks(FOX, WAVES)
    painted = await _all(make("new", "a fox", ask=ask, history=[], **filming))
    end = painted[-1]
    assert isinstance(end, Completed) and "Make it move" in end.extra["options"]
    before = studio.last(filming["workspace"], "c", [{"role": "assistant", "content": end.text}])
    assert before is not None and before.kind == "picture"
    seen = await _all(make("move", "animate it", kind="video", ask=ask, history=[], before=before, **filming))
    assert next(e for e in seen if isinstance(e, ToolFinished)).verified
    source = base64.b64decode(_ordered(painter)["init_image"])
    assert source == (filming["workspace"] / "images" / before.name).read_bytes()
    assert "It shows:\nA red fox in fresh snow" in prompts[-1]


async def test_a_model_that_edits_changes_the_picture_itself(
    shelf: Path, filming: dict[str, Any], painter: _StandIn
) -> None:
    _fill(shelf / "comfy", model=EDITOR)
    night = {
        "refuse": False,
        "why": "",
        "title": "x",
        "instruction": "Make it night.",
        "prompt": "A fox at night",
    }
    ask, prompts = _asks(FOX, night)
    painted = (await _all(make("new", "a fox", ask=ask, history=[], **filming)))[-1]
    assert isinstance(painted, Completed)
    before = studio.last(filming["workspace"], "c", [{"role": "assistant", "content": painted.text}])
    seen = await _all(make("change", "make it night", ask=ask, history=[], before=before, **filming))
    assert next(e for e in seen if isinstance(e, ToolStarted)).label == "Painting with Editor"
    order = _ordered(painter)
    assert order["prompt"] == "Make it night." and len(order["ref_images"]) == 1
    assert "one instruction" in prompts[-1]
    after = studio.last(filming["workspace"], "c", [{"role": "assistant", "content": "**Red Fox**"}])
    assert after is not None and after.prompt == "A fox at night"
    # A new format needs a new picture.
    ask, _ = _asks(FOX)
    seen = await _all(make("change", "make it wider", ask=ask, history=[], before=after, **filming))
    assert next(e for e in seen if isinstance(e, ToolStarted)).label == "Painting with Small"


async def test_a_refused_video_never_reaches_the_engine(filming: dict[str, Any], painter: _StandIn) -> None:
    ask, _ = _asks(WAVES | {"refuse": True, "why": "minor"})
    seen = await _all(make("new", "a video of a singer", kind="video", ask=ask, history=[], **filming))
    assert not [e for e in seen if isinstance(e, ToolStarted)] and not (painter.home / "order.json").exists()
    assert "I do not make that video" in "".join(e.text for e in seen if isinstance(e, Delta))


def test_a_character_is_not_painted_because_of_the_actor() -> None:
    form = FOX | {
        "prompt": "A photo of a man resembling Andrew Example as the Night Runner, in his blue suit, "
        "played by Andrew Example",
        "people": [
            {"who": "Andrew Example", "kind": "real"},
            {"who": "the Night Runner", "kind": "character"},
        ],
        "actors": ["Andrew Example"],
    }
    plan = wish.read_plan(json.dumps(form))
    assert plan is not None and not plan.real_person
    wish.without_actors(plan)
    assert plan.prompt == "A photo of a man as the Night Runner, in his blue suit,"
    named = wish.read_plan(json.dumps(form | {"people": [{"who": "Somebody Real", "kind": "real"}]}))
    assert named is not None and named.real_person
    nobody = wish.read_plan(
        json.dumps(form | {"people": [{"who": "a fisherman", "kind": "invented"}], "actors": []})
    )
    assert nobody is not None and not nobody.real_person


def test_a_refusal_needs_no_description() -> None:
    plan = wish.read_plan(json.dumps({"refuse": True, "why": "minor", "prompt": ""}))
    assert plan is not None and wish.not_allowed("x", plan) == "minor"
    assert wish.read_plan(json.dumps({"refuse": False, "prompt": ""})) is None


async def test_known_players_on_a_thumbnail_are_painted(filming: dict[str, Any], painter: _StandIn) -> None:
    ask, _ = _asks(FOX | {"real_person": True, "prompt": "A photo of four known players in a stadium"})
    seen = await _all(make("new", "a thumbnail of the best players", ask=ask, history=[], **filming))
    order = json.loads((painter.home / "order.json").read_text("utf-8"))
    assert order["prompt"] == wish.DRAWN + "A painted of four known players in a stadium"
    end = seen[-1]
    assert isinstance(end, Completed) and "It is painted, as someone real is in it." in end.text
    assert end.text.endswith("Attach photos of them and I make it with those instead.")


def test_a_broken_video_is_told(tmp_path: Path) -> None:
    with pytest.raises(reel.ReelError):
        reel.finish(b"\x1a\x45\xdf\xa3 nothing", tmp_path / "a.mp4", "A", "n")


def test_a_slow_drive_is_read_by_one_reader(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    engine = Engine(tmp_path, _build(b""))
    for slow in (True, False):
        monkeypatch.setattr(pc, "slow", lambda _path, slow=slow: slow)
        assert ("--threads" in engine._command(Path("p"), PARTS, 1, Path("k"))) is slow


@pytest.mark.parametrize(
    ("card", "in_use", "limit"),
    [(16.0, 2.25, ["--max-vram", "13.0"]), (4.0, 3.5, ["--max-vram", "2.0"]), (0.0, 0.0, [])],
)
def test_the_engine_takes_only_what_is_free_on_the_card(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, card: float, in_use: float, limit: list[str]
) -> None:
    monkeypatch.setattr(pc, "graphics_memory_gb", lambda: card)
    monkeypatch.setattr(pc, "card_in_use_gb", lambda: in_use)
    assert Engine(tmp_path, _build(b""))._limit() == limit


def test_steps_are_counted_while_the_engine_hands_over_parts(tmp_path: Path) -> None:
    engine = Engine(tmp_path, _build(b""))
    assert engine._painted_steps(4) == 0
    engine._log_path.parent.mkdir(parents=True)
    engine._log_path.write_text(
        "  |####| 965/965 - 308.78MB/s\x1b[K\n  |==>   | 1/4 -  70.27s/it - ETA 03:30\x1b[K\r"
        "  |====> | 2/4 -  47.60s/it - ETA 01:57\x1b[K\r  |=>| 11/18 -  10.87it/s\x1b[K",
        encoding="utf-8",
    )
    assert engine._painted_steps(4) == 2


async def test_the_engine_waits_until_the_chat_model_has_left_the_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_use = iter([10.0, 10.0, 6.0, 2.2])
    monkeypatch.setattr("void.pictures.engine.ASK_EVERY_S", 0.0)
    monkeypatch.setattr("void.pictures.engine.pc.card_in_use_gb", lambda: next(in_use))
    await Engine(tmp_path, _build(b""))._until_it_is_free()
    assert not list(in_use)
    held = iter([9.0] * 6)  # a game keeps it: no point in waiting long
    monkeypatch.setattr("void.pictures.engine.pc.card_in_use_gb", lambda: next(held))
    await Engine(tmp_path, _build(b""))._until_it_is_free()
    assert len(list(held)) == 1
