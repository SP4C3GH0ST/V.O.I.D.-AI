"""Thumbnails from the owner's own photos: cut out, set before a background, with words."""

from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from PIL import Image, ImageChops, ImageDraw

from void.personal import models
from void.pictures import library, studio, thumbnail, wish
from void.pictures.catalog import CUTTER, MODELS
from void.pictures.library import Found, LibraryError
from void.pictures.studio import Studio
from void.runtime.base import Chunk, Completed, Stage, ToolFinished, ToolStarted

WORDS: dict[str, Any] = {
    "refuse": False, "why": "", "title": "Who wins it?", "line": "League 2026/27", "ground": "purple",
    "ink": "yellow", "order": [2, 1],
}  # fmt: skip


def _person(
    colour: tuple[int, int, int], *, arm: bool = False, size: tuple[int, int] = (300, 600)
) -> Image.Image:
    """A head on a body, without a background."""
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    w, h = size
    pen.ellipse((w * 0.36, h * 0.02, w * 0.64, h * 0.2), fill=colour)
    pen.rectangle((w * 0.3, h * 0.18, w * 0.7, h), fill=colour)
    if arm:
        pen.rectangle((0, h * 0.2, w * 0.4, h * 0.28), fill=colour)
    return image


def _inbox(workspace: Path, **photos: Image.Image) -> list[str]:
    (workspace / "inbox").mkdir(parents=True, exist_ok=True)
    for name, image in photos.items():
        image.save(workspace / "inbox" / f"{name}.png")
    return [f"inbox/{name}.png" for name in photos]


def _with(said: str, *paths: str) -> str:
    return "\n\n".join([said, *(f"Attached file: {Path(p).name}\nWorkspace path: {p}" for p in paths)])


def _layout(**more: Any) -> thumbnail.Layout:
    usual: dict[str, Any] = {
        "photos": ("a",), "title": "Who wins it?", "line": "", "ground": "blue", "ink": "yellow", "shape": "wide",
        "seed": 1,
    }  # fmt: skip
    return thumbnail.Layout(**{**usual, **more})


def _seen(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def _share(image: Image.Image, colour: tuple[int, int, int], by: int = 40) -> float:
    """How much of the picture is of about this colour."""
    far = ImageChops.difference(image, Image.new("RGB", image.size, colour)).split()
    worst = ImageChops.lighter(ImageChops.lighter(far[0], far[1]), far[2])
    return sum(worst.histogram()[:by]) / (image.width * image.height)


def test_photos_are_found_in_the_message() -> None:
    text = _with("Make a thumbnail\nfor my video", "inbox/a b.jpg", "inbox/notes.txt", "inbox/c.PNG")
    assert thumbnail.split(text) == ("Make a thumbnail\nfor my video", ["inbox/a b.jpg", "inbox/c.PNG"])
    assert thumbnail.split(" ".join(text.split()))[1] == ["inbox/a b.jpg", "inbox/c.PNG"]
    assert thumbnail.split("Make a thumbnail") == ("Make a thumbnail", [])
    assert thumbnail.wanted(text) and not thumbnail.wanted("Make a thumbnail of a fox")
    assert not thumbnail.wanted(_with("What is on this?", "inbox/thumbnail.jpg"))
    assert not thumbnail.wanted(_with("Make a thumbnail", "inbox/notes.txt"))


@pytest.mark.parametrize(
    ("said", "means"),
    [
        ("Another one", "again"),
        ("Give it another title", "change"),
        ("Make the background red", "change"),
        ("the title should be THE FINAL", "change"),
        ("background blue please", "change"),
        ("set the title to Season Review", "change"),
        ("can you make this thumbnail square", "change"),
        ("make it move", "move"),
        ("what is the weather", None),
        ("open the text file on the left", None),
        ("set the background of my desktop to blue", None),
        ("draw a red fox", None),
        ("write a text about the league", None),
        ("order a pizza", None),
        ("make a background of mountains", None),
        ("Make the background blue", "change"),
        ("new title please", "change"),
        ("who is the best of them?", None),
    ],
)
def test_what_is_said_after_a_thumbnail(said: str, means: str | None) -> None:
    assert thumbnail.then(said) == means


def test_the_form_is_read_and_put_right() -> None:
    read = thumbnail.read_words(
        json.dumps(WORDS | {"title": ' "The  final" ', "ground": "plaid", "ink": "mud"})
    )
    assert read is not None and (read.title, read.ground, read.ink) == ("The final", "blue", "yellow")
    assert (
        thumbnail.read_words("no") is None
        and thumbnail.read_words(json.dumps(WORDS | {"title": " "})) is None
    )
    assert thumbnail.arranged(["a", "b", "c"], [3, 3, 9, 1]) == ("c", "a", "b")
    asked = thumbnail.order("x", ["inbox/left_wing.jpg"], _layout(title="Old words"))
    assert "1: left wing" in asked and "Old words" in asked and "sexual" in asked


@pytest.mark.parametrize("shape", ["wide", "square", "tall"])
@pytest.mark.parametrize("count", range(1, thumbnail.MOST + 1))
def test_every_number_of_people_in_every_format(count: int, shape: str) -> None:
    people = [_person((40 * n, 200 - 30 * n, 90), arm=n % 2 == 1) for n in range(count)]
    title = "The longest title anybody could think of for this one"
    image = _seen(data := thumbnail.compose(people, _layout(shape=shape, title=title, line="Round 3")))
    assert image.size == thumbnail.SIZES[shape] and len(data) < 2_000_000
    assert _share(image, thumbnail.INKS["yellow"]) > 0.004, "no words that stand out"
    for n in range(count):
        assert _share(image, (40 * n, 200 - 30 * n, 90), 60) > 0.002, f"person {n} is hidden"


def test_nobody_s_face_is_covered_by_an_arm() -> None:
    people = [_person((250, 30, 30)), _person((30, 30, 250), arm=True, size=(900, 600))]
    figures = thumbnail._arranged((1280, 720), people, thumbnail._places(2, "wide"))
    assert len(figures) == 2
    behind, front = figures
    assert thumbnail._hidden(behind, front) < 0.1


def test_the_photo_itself_stays_as_it_was() -> None:
    face = _person((120, 120, 120))
    before = face.tobytes()
    image = _seen(thumbnail.compose([face], _layout()))
    assert face.tobytes() == before and _share(image, (120, 120, 120), 12) > 0.1


def test_letters_the_bold_font_does_not_know_still_show() -> None:
    assert thumbnail._for("\u0915\u093f\u0924\u093e\u092c")[0].startswith("Nirmala")
    assert thumbnail.compose(
        [_person((9, 9, 9))], _layout(title="\u0421\u0435\u0437\u043e\u043d", line="\u4f60\u597d")
    )


def test_a_photo_is_cut_out_with_the_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np
    import onnxruntime

    photo = Image.new("RGB", (400, 800), (20, 160, 60))
    ImageDraw.Draw(photo).rectangle((100, 200, 299, 799), fill=(200, 30, 30))
    shapes: list[Any] = []

    class Session:
        def __init__(self, path: str, _options: Any, providers: list[str]) -> None:
            assert path.endswith("cutter.onnx") and providers == ["CPUExecutionProvider"]

        def get_inputs(self) -> list[Any]:
            return [SimpleNamespace(name="input")]

        def run(self, _names: None, feed: dict[str, Any]) -> list[Any]:
            shapes.append(feed["input"].shape)
            red, green = feed["input"][0, 0], feed["input"][0, 1]
            return [np.where(red > green, 0.9, 0.05)[None, None]]

    monkeypatch.setattr(onnxruntime, "InferenceSession", Session)
    monkeypatch.setattr(
        library, "find", lambda _m: Found(tmp_path, {"cutter": tmp_path / "cutter.onnx"}, True)
    )
    told: list[int] = []
    (cut, left) = thumbnail.cut_all([photo.convert("RGBA"), _person((1, 2, 3))], told.append)
    assert shapes == [(1, 3, 1024, 1024)] and told == [1, 2]
    assert abs(cut.width - 200) <= 4 and abs(cut.height - 600) <= 4
    assert cut.getpixel((100, 300)) == (200, 30, 30, 255) and left.getpixel((left.width // 2, 300)) == (
        1,
        2,
        3,
        255,
    )
    with pytest.raises(LibraryError, match="find anyone"):
        thumbnail.cut_all([Image.new("RGBA", (400, 400), (20, 160, 60, 255))])


def test_what_is_no_photo_is_said_so(tmp_path: Path) -> None:
    (tmp_path / "a.jpg").write_bytes(b"<svg onload=alert(1)>")
    Image.new("RGB", (8, 8)).save(tmp_path / "b.png")
    (tmp_path.parent / "out.png").write_bytes(b"x")
    for name in ("a.jpg", "b.png", "none.png", "../out.png"):
        with pytest.raises(LibraryError):
            thumbnail.load(tmp_path, name)
    turned = Image.new("RGB", (100, 50))
    turned.getexif()[0x0112] = 6
    turned.save(tmp_path / "c.jpg", exif=turned.getexif())
    assert thumbnail.load(tmp_path, "c.jpg").size == (50, 100)
    Image.new("RGB", (4_800, 2_400)).save(tmp_path / "d.jpg")
    assert thumbnail.load(tmp_path, "d.jpg").size == (2_400, 1_200)


async def _all(events: AsyncIterator[Chunk]) -> list[Chunk]:
    return [e async for e in events]


async def test_from_the_message_to_the_thumbnail_and_on(tmp_path: Path) -> None:
    paths = _inbox(
        tmp_path, one=_person((250, 30, 30)), two=_person((30, 30, 250)), three=_person((30, 220, 30))
    )
    answers = [WORDS]
    prompts: list[str] = []

    async def ask(prompt: str, _form: dict[str, Any]) -> str:
        prompts.append(prompt)
        return json.dumps(answers[-1])

    how: dict[str, Any] = {"ask": ask, "workspace": tmp_path, "key": "chat-1", "address": "sir"}

    def kept() -> wish.Made:
        said = f"**{answers[-1]['title']}**"
        before = studio.last(tmp_path, "chat-1", [{"role": "assistant", "content": said}])
        assert before is not None
        return before

    first = await _all(studio.from_photos("new", _with("A thumbnail for my video", *paths[:2]), **how))
    done, end = next(e for e in first if isinstance(e, ToolFinished)), first[-1]
    assert done.verified and done.detail["picture"] is True
    assert Image.open(tmp_path / done.detail["file"]["path"]).size == (1280, 720)
    assert isinstance(end, Completed) and "**Who wins it?**, sir" in end.text
    assert "Putting it together" in [e.label for e in first if isinstance(e, Stage)]
    layout = thumbnail.read_note(kept().layout)
    assert layout is not None and layout.photos == (paths[1], paths[0]) and layout.shape == "wide"
    for option in end.extra["options"]:
        assert thumbnail.then(option) in ("again", "change"), option

    # One more photo, in another format. The rest stays.
    answers.append(WORDS | {"order": [1, 2, 3]})
    text = _with("add this one too and make it vertical", paths[2])
    await _all(studio.from_photos("change", text, before=kept(), **how))
    after_made = kept()
    after = thumbnail.read_note(after_made.layout)
    assert after is not None and after.photos == (*layout.photos, paths[2])
    assert (after.shape, after.seed) == ("tall", layout.seed) and "Who wins it?" in prompts[-1]

    # Only what they asked for changes, whatever else the model writes down.
    answers.append(
        WORDS | {"change": ["ground"], "ground": "red", "title": "Other words", "order": [3, 2, 1]}
    )
    await _all(studio.from_photos("change", "make the background red", before=after_made, **how))
    answers[-1] = WORDS
    red = thumbnail.read_note(kept().layout)
    assert red == replace(after, ground="red")

    # Nothing changed: V.O.I.D. does not pass the same one off as new.
    same = await _all(studio.from_photos("change", "make it an oil painting", before=kept(), **how))
    assert isinstance(same[-1], Completed) and "I can change" in same[-1].text
    assert not [e for e in same if isinstance(e, ToolStarted)]
    still = await _all(studio.from_photos("move", "make it move", before=kept(), **how))
    assert isinstance(still[-1], Completed) and "stays still" in still[-1].text


@pytest.mark.parametrize(
    ("said", "listed", "means"),
    [
        ("make it vertical", ["title", "ground", "order"], set()),
        ("the title should be WHO IS THE BEST?", ["title", "ground"], {"title"}),
        ("Make the background red", ["ground", "title"], {"ground"}),
        ("make the title red", ["ink", "title"], {"ink", "title"}),
        ("make the title red", [], {"ink"}),
        ("change the title to RED DEVILS", ["title"], {"title"}),
        ("make the background blue and the title yellow", ["ground", "ink"], {"ground", "ink"}),
        ("put the second one in the middle", ["order", "line"], {"order"}),
        ("make it more dramatic", ["title", "ground"], {"title", "ground"}),
        ("make it red", ["ground"], {"ground"}),
    ],
)
def test_only_what_was_named_changes(said: str, listed: list[str], means: set[str]) -> None:
    assert thumbnail.wishes(said, listed) == means


async def test_another_title_is_another_one(tmp_path: Path) -> None:
    (photo,) = _inbox(tmp_path, one=_person((250, 30, 30)))
    now = _layout(photos=(photo,), title="Old words", ground="red", ink="white")
    answers = [WORDS | {"change": ["title"], "title": title} for title in ("OLD WORDS", "New words")]
    prompts: list[str] = []

    async def ask(prompt: str, form: dict[str, Any]) -> str:
        assert form is thumbnail.CHANGE_FORM
        prompts.append(prompt)
        return json.dumps(answers[len(prompts) - 1])

    before = wish.Made("a.png", "", "Old words", "wide", 1, 1280, 720, layout=now.note())
    said = "Give it another title"
    seen = await _all(studio.from_photos("change", said, ask=ask, workspace=tmp_path, key="k", before=before))
    assert isinstance(seen[-1], Completed) and "**New words**" in seen[-1].text
    assert len(prompts) == 2 and 'differently from "Old words"' in prompts[1]
    after = studio.last(tmp_path, "k", [{"role": "assistant", "content": seen[-1].text}])
    assert after is not None and thumbnail.read_note(after.layout) == replace(now, title="New words")


async def test_what_is_refused_and_what_goes_wrong(tmp_path: Path) -> None:
    (photo,) = _inbox(tmp_path, one=_person((250, 30, 30)))
    answers = [WORDS]

    async def ask(_prompt: str, _form: dict[str, Any]) -> str:
        return json.dumps(answers[-1])

    async def said(text: str) -> str:
        end = (await _all(studio.from_photos("new", text, ask=ask, workspace=tmp_path, key="k")))[-1]
        assert isinstance(end, Completed)
        return end.text

    assert "sexual" in await said(_with("a nude thumbnail", photo))
    answers.append(WORDS | {"refuse": True, "why": "minor"})
    assert "I do not make that thumbnail" in await said(_with("a thumbnail", photo))
    answers.append({"no": "words"})
    assert "no usable words" in await said(_with("a thumbnail", photo))
    answers.append(WORDS)
    assert "could not open gone.png" in await said(_with("a thumbnail", "inbox/gone.png"))
    assert not list((tmp_path / "images").glob("*")) or not any(
        p.stat().st_size for p in (tmp_path / "images").iterdir()
    )


async def test_the_small_model_is_fetched_only_after_a_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from void.runtime.assistant import AssistantRuntime

    monkeypatch.setattr(library, "places", lambda: [tmp_path / "data" / "models" / "image"])
    monkeypatch.setattr(models, "_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(models, "load_models", dict)
    (photo,) = _inbox(tmp_path / "work", one=_person((250, 30, 30)))

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/chat":
            return httpx.Response(200, json={"models": [{"name": "m:1", "size_vram": 5}]})
        asked = "refuse" in str(json.loads(request.content).get("format"))
        said = json.dumps(WORDS | {"order": [1]}) if asked else "Hello."
        return httpx.Response(200, text=json.dumps({"message": {"content": said}, "done": True}))

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    rt = AssistantRuntime(
        "http://127.0.0.1:1",
        ("ollama/m:1",),
        tmp_path / "work",
        history,
        transport=httpx.MockTransport(handle),
    )
    rt.bind_pictures(painting := Studio(tmp_path / "data"))

    async def turn(text: str) -> list[Chunk]:
        return [c async for c in rt.stream(session_ref="s", model="ollama/m:1", text=text)]

    try:
        offer = (await turn(_with("Make a thumbnail for my video", photo)))[-1]
        assert isinstance(offer, Completed) and offer.extra["options"] == ["Yes", "No"]
        assert "cuts people out of photos: ISNet (176 MB" in offer.text and "MIT" in offer.text
        assert "picture engine" not in offer.text and CUTTER not in MODELS
        assert painting._home(CUTTER) == tmp_path / "data" / "models" / "image"
        part = CUTTER.parts[0]
        place = tmp_path / "data" / "models" / "image" / part.folder / part.name
        place.parent.mkdir(parents=True)
        with place.open("wb") as file:
            file.truncate(part.size)
        seen = await turn(offer.extra["dialogue"]["ask"])
        assert next(c for c in seen if isinstance(c, ToolFinished)).verified
        assert isinstance(seen[-1], Completed) and "made from your photos" in seen[-1].text
    finally:
        await rt.aclose()
