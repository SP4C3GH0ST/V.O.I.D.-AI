"""Pictures: the wish, where the model lies, fetching, and painting, run against a small stand-in engine."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import sys
import zipfile
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from void.personal import models
from void.pictures import library, studio, wish
from void.pictures.catalog import Build, Part, PictureModel
from void.pictures.engine import Engine, EngineError, Job, Painted, Step, fetch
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
    assert width * height <= 2_500_000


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
        ("the president", Plan(prompt="A photo", refuse=True, why="real person"), "real person"),
        ("that", Plan(prompt="A photo", refuse=True), "sexual"),
    ],
)
def test_what_is_not_painted(said: str, plan: Plan, why: str) -> None:
    assert wish.not_allowed(said, plan) == why


# Files


def _part(role: str, folder: str, content: bytes) -> Part:
    digest = hashlib.sha256(content).hexdigest()
    return Part(role, folder, f"{role}.bin", len(content), digest, f"https://files.test/{role}.bin")


CONTENT = {"diffusion_model": b"d" * 900, "llm": b"l" * 500, "vae": b"v" * 100}
SMALL = PictureModel(
    "small", "Small", "Nobody", "For tests", "Test licence", "https://files.test/licence",
    tuple(_part(role, f"{role}s", content) for role, content in CONTENT.items()), 8, 1.0, "euler",
)  # fmt: skip


@pytest.fixture
def shelf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A PC whose model folders all lie in the test's own folder."""
    for module in (library, studio):
        monkeypatch.setattr(module, "MODEL", SMALL)
    monkeypatch.setattr(library, "SPARE", 0)
    for name in ("places", "find", "look_in", "targets", "bring"):
        function = getattr(library, name)
        if function.__defaults__:
            monkeypatch.setattr(function, "__defaults__", (SMALL,))
    monkeypatch.setattr(models, "candidates", lambda: [tmp_path / "ollama"])
    monkeypatch.setattr(models, "_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(library, "_from_comfy", lambda: iter([tmp_path / "comfy"]))
    monkeypatch.setattr(library, "slow", lambda _folder: False)
    monkeypatch.setattr(library, "fixed_drives", list)
    saved: dict[str, str] = {}
    monkeypatch.setattr(models, "load_models", lambda: dict(saved))
    monkeypatch.setattr(models, "save_models", lambda more: saved.update(more))
    return tmp_path


def _fill(folder: Path, *roles: str) -> None:
    for part in SMALL.parts:
        if part.role in roles or not roles:
            path = folder / part.folder / part.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(CONTENT[part.role])


def test_the_complete_copy_is_the_one_used(shelf: Path) -> None:
    assert library.find() is None
    _fill(shelf / "ollama" / "image", "vae")
    _fill(shelf / "comfy")
    found = library.find()
    assert found is not None and found.complete and found.folder == shelf / "comfy"


def test_a_file_of_the_wrong_size_does_not_count(shelf: Path) -> None:
    _fill(shelf / "comfy")
    (shelf / "comfy" / "vaes" / "vae.bin").write_bytes(b"half")
    found = library.find()
    assert found is not None and not found.complete and set(found.parts) == {"diffusion_model", "llm"}


def test_every_drive_with_room_is_offered_once_and_the_fast_one_first(
    shelf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(library, "_volume", lambda path: path.parts[len(shelf.parts)])
    monkeypatch.setattr(library, "fixed_drives", lambda: [shelf / "ollama", shelf / "fast", shelf / "full"])
    monkeypatch.setattr(library, "free", lambda folder: 0 if "full" in folder.parts else 10**9)
    monkeypatch.setattr(library, "slow", lambda folder: "fast" not in folder.parts)
    offered = [p.relative_to(shelf).as_posix() for p in library.targets(None)]
    assert offered == ["fast/VOID models/image", "ollama/image", "data/models/image"]


@pytest.mark.parametrize("same_drive", [True, False])
def test_moving_leaves_one_whole_copy(shelf: Path, monkeypatch: pytest.MonkeyPatch, same_drive: bool) -> None:
    _fill(shelf / "comfy")
    to = shelf / "own" / "image"
    if not same_drive:
        monkeypatch.setattr(library, "_volume", lambda path: "x" if "own" in path.parts else "y")
    seen: list[int] = []
    found = library.find()
    assert found is not None
    moved = library.bring(found, to, lambda done, _total: seen.append(done))
    assert moved.complete and moved.folder == to and library.own_folder() == to
    assert seen[-1] == SMALL.size and seen == sorted(seen)
    assert not list((shelf / "comfy").rglob("*.bin")) and not list(to.rglob("*.part"))


def test_a_bad_copy_never_costs_the_original(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fill(shelf / "comfy")
    monkeypatch.setattr(library, "_volume", lambda path: "x" if "own" in path.parts else "y")
    monkeypatch.setattr(library, "digest", lambda *_: "something else")
    found = library.find()
    assert found is not None
    with pytest.raises(LibraryError, match="nothing was removed"):
        library.bring(found, shelf / "own", lambda *_: None)
    assert library.look_in(shelf / "comfy").complete and not list((shelf / "own").rglob("*.*"))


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
    def _command(self, program: Path, parts: Any, port: int, key_file: Path) -> list[str]:
        return [sys.executable, *super()._command(program, parts, port, key_file)[:-1]]


@pytest.fixture
def painter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _StandIn:
    from void.pictures import engine as engine_module

    monkeypatch.setattr(engine_module, "ASK_EVERY_S", 0.03)
    engine = _StandIn(tmp_path / "data", _build(b"", "painter.py"))
    engine.home.mkdir(parents=True)
    shutil.copy(Path(__file__).with_name("fake_painter.py"), engine.home / "painter.py")
    (engine.home / "ready.json").write_text("{}", encoding="utf-8")
    return engine


PARTS = {"diffusion_model": Path("d"), "llm": Path("l"), "vae": Path("v")}


async def test_a_picture_from_start_to_end(painter: _StandIn) -> None:
    seen = [s async for s in painter.paint(Job("a fox", 64, 48, 7), PARTS)]
    steps = [s for s in seen if isinstance(s, Step) and s.stage == "sampling"]
    assert steps and steps[-1] == Step("sampling", 8, 8)
    assert isinstance(seen[-1], Painted) and Image.open(io.BytesIO(seen[-1].png)).size == (64, 48)
    assert painter._proc is None and not list(painter._root.glob("key-*"))


async def test_the_engine_ends_when_nobody_waits_any_more(painter: _StandIn) -> None:
    painting = painter.paint(Job("a fox", 64, 48, 7), PARTS)
    async for step in painting:
        if isinstance(step, Step) and step.stage == "sampling":
            break
    running = painter._proc
    assert running is not None and running.poll() is None
    await painting.aclose()
    assert running.poll() is not None and painter._proc is None


async def test_why_it_failed_is_said(painter: _StandIn) -> None:
    with pytest.raises(EngineError, match="out of memory"):
        [s async for s in painter.paint(Job("fail", 64, 48, 7), PARTS)]
    with pytest.raises(EngineError, match="could not find the graphics card"):
        [s async for s in painter.paint(Job("a fox", 64, 48, 7), PARTS | {"vae": Path("broken")})]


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
    monkeypatch.setattr(library, "graphics_memory_gb", lambda: 8.0)
    monkeypatch.setattr(studio, "size_for", lambda shape, *_: (128, 64) if shape == "wide" else (64, 64))
    _fill(shelf / "comfy")
    painting, workspace = Studio(shelf / "data", painter), shelf / "work"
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


async def test_a_failed_picture_is_told_and_leaves_nothing(shelf: Path, painter: _StandIn) -> None:
    _fill(shelf / "comfy")
    ask, _ = _asks(FOX | {"prompt": "fail please"})
    workspace = shelf / "work"
    seen = await _all(
        make(
            "new", "a fox", studio=Studio(shelf / "data", painter), ask=ask, room=_no_room, workspace=workspace,
            key="c", history=[], address="sir",
        )
    )  # fmt: skip
    assert not next(e for e in seen if isinstance(e, ToolFinished)).verified
    end = seen[-1]
    assert isinstance(end, Completed) and "did not work out, sir" in end.text and "out of memory" in end.text
    assert not list(workspace.rglob("*.png")) and studio.last(workspace, "c", []) is None


async def test_what_is_refused_never_reaches_the_engine(shelf: Path) -> None:
    ask, _ = _asks(FOX | {"refuse": True, "why": "real person"})
    seen = await _all(
        make(
            "new", "a photo of a known singer", studio=Studio(shelf, None), ask=ask, room=_no_room,
            workspace=shelf / "work", key="c", history=[],
        )
    )  # fmt: skip
    assert not [e for e in seen if isinstance(e, ToolStarted)]
    assert "someone invented" in "".join(e.text for e in seen if isinstance(e, Delta))


# Setting up


async def _finish(painting: Studio) -> None:
    assert painting._task is not None
    await painting._task


async def test_the_offer_names_what_is_fetched_and_from_where(shelf: Path) -> None:
    painting = Studio(shelf / "data", Engine(shelf / "data", _build(b"x")))
    offer = studio.offer(painting.missing(), painting, "a fox", ", sir")
    assert "from GitHub" in offer.text and "Test licence" in offer.text and offer.text.endswith("Shall I?")
    assert offer.extra["options"] == ["Yes", "No"]
    assert wish.agreed(offer.extra["dialogue"]["ask"]) == "a fox" and wish.agreed("a fox") is None


async def test_setting_up_fetches_only_what_is_missing(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    packed = _archive({"painter.py": b"pass"})
    engine = Engine(shelf / "data", _build(packed))
    painting = Studio(shelf / "data", engine)
    _fill(shelf / "ollama" / "image", "llm")
    served: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        served.append(request.url.path)
        name = request.url.path.strip("/").removesuffix(".bin")
        return httpx.Response(200, content=packed if name == "e.zip" else CONTENT[name])

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    assert painting.status()["model"]["to_fetch"] == 1000 and not painting.status()["ready"]
    work = painting.set_up()
    with pytest.raises(LibraryError, match="still being"):
        painting.set_up()
    await _finish(painting)
    assert not work.error and work.done == work.total == len(packed) + 1000
    assert served == ["/e.zip", "/diffusion_model.bin", "/vae.bin"]
    status = painting.status()
    assert (
        status["ready"]
        and status["model"]["own"]
        and status["model"]["folder"] == str(shelf / "ollama" / "image")
    )


async def test_moving_goes_only_into_a_folder_that_was_offered(shelf: Path) -> None:
    painting = Studio(shelf / "data", Engine(shelf / "data", _build(b"x")))
    _fill(shelf / "comfy")
    work = painting.move(shelf / "elsewhere")
    await _finish(painting)
    assert "cannot take" in work.error and library.look_in(shelf / "comfy").complete
    work = painting.move(shelf / "ollama" / "image")
    await _finish(painting)
    assert not work.error and library.look_in(shelf / "ollama" / "image").complete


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
    painting = Studio(shelf / "data", painter)
    rt.bind_pictures(painting)

    async def turn(text: str) -> list[Chunk]:
        return [c async for c in rt.stream(session_ref="s", model="ollama/m:1", text=text)]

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
    finally:
        await rt.aclose()
