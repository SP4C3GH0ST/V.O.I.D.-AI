"""A thumbnail from the owner's own photos: whoever is on them is cut out and set before a bold background, with words.

No picture is painted for it. The photos stay as they are, apart from light and colour, and nothing needs a graphics
card: one small model finds the outlines on the processor.
"""

from __future__ import annotations

import io
import itertools
import json
import logging
import math
import os
import random
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, ImageStat
from pydantic import BaseModel, Field, ValidationError

from void.pictures import library
from void.pictures.catalog import CUTTER
from void.pictures.library import LibraryError
from void.pictures.wish import REFUSE_RULE, THUMBNAIL, How, film, shape_in, today, wish
from void.security.paths import PathPolicyError, resolve_in_workspace

log = logging.getLogger("void.pictures")

MOST = 6
"""More people than that are too small to be seen in a thumbnail."""
_FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "GIF", "TIFF", "AVIF")
_ENDINGS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".avif"}
_LARGEST = 100_000_000
"""Pixels of a photo. What claims to have more is no photo."""
_ATTACHED = re.compile(
    r"(?:^|\s+)Attached file: ([^\n]+?)\s+Workspace path: (\S[^\n]*?)(?=\s+Attached file: |\s*$)"
)
SIZES = {"wide": (1280, 720), "tall": (1080, 1920), "square": (1080, 1080)}

Colour = tuple[int, int, int]
GROUNDS: dict[str, tuple[Colour, Colour]] = {
    "red": ((235, 22, 44), (58, 0, 12)),
    "orange": ((255, 122, 0), (88, 20, 0)),
    "gold": ((255, 184, 0), (92, 42, 0)),
    "green": ((0, 190, 92), (0, 40, 24)),
    "teal": ((0, 190, 200), (0, 34, 52)),
    "blue": ((0, 110, 255), (2, 12, 62)),
    "purple": ((134, 32, 246), (26, 0, 66)),
    "pink": ((255, 32, 140), (70, 0, 52)),
    "black": ((74, 82, 98), (4, 5, 9)),
}
"""The background: its light and its dark side."""
INKS: dict[str, Colour] = {
    "yellow": (255, 226, 0),
    "white": (255, 255, 255),
    "red": (255, 42, 52),
    "orange": (255, 138, 0),
    "green": (72, 255, 104),
    "cyan": (0, 232, 255),
    "pink": (255, 92, 186),
}
"""The colour of the words that stand out. The others are white."""


class Words(BaseModel):
    """What the chat model decides. The photos are the owner's."""

    title: str = Field(min_length=1, max_length=200)
    line: str = ""
    ground: str = "blue"
    ink: str = "yellow"
    order: list[int] = Field(default_factory=list)
    change: list[str] = Field(default_factory=list)
    """What of a finished one is to be different. The rest is kept, whatever the model wrote for it."""
    refuse: bool = False
    why: str = ""


FORM: dict[str, Any] = {
    "type": "object",
    "properties": {
        "refuse": {"type": "boolean"},
        "why": {"type": "string", "enum": ["", "sexual", "minor"]},
        "title": {"type": "string"},
        "line": {"type": "string"},
        "ground": {"type": "string", "enum": list(GROUNDS)},
        "ink": {"type": "string", "enum": list(INKS)},
        "order": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["refuse", "why", "title", "line", "ground", "ink", "order"],
}
PARTS = ("title", "line", "ground", "ink", "order")
CHANGE_FORM: dict[str, Any] = {
    "type": "object",
    "properties": {
        "change": {"type": "array", "items": {"type": "string", "enum": list(PARTS)}},
        **FORM["properties"],
    },
    "required": ["change", *FORM["required"]],
}
_ORDER = """You design a thumbnail for a video. The photos are there already: whoever is on them gets cut out and \
stands in front of a bold background, with big words. You choose the words and the colours.
Today is {today}.

The owner said:
<<<
{said}
>>>
The photos: {photos}.
{before}
Fill in the form:
{refuse}
- title: the big words, two to five of them and at most 26 letters. They make people want to watch, and they are true. \
When the owner said what it has to read, take exactly that.
- line: a few small words above it that say what it is about, such as the league and the season, at most 30 letters. \
Empty when the title says it all.
- ground: the colour of the background. What suits the topic.
- ink: the colour of the words that stand out. It has to differ clearly from the background.
- order: the numbers of the photos from left to right, each once. The most important stand in the middle."""
_BEFORE = """This is how it looks now: {now}
They want something about it different. First list under change what that is: title for the big words, line for \
the small ones, ground for the background, ink for the colour of the words, order for who stands where. \
Only what they asked for. Another title means new words, not the old ones.
"""
_ANOTHER = """This is how it looks now: {now}
They want another version: other words that fit as well, and other colours.
"""
# Said about a finished one without "make it" or "change", which `wish` knows.
_ABOUT_IT = re.compile(
    r"^\W*(?:(?:and|now|ok(?:ay)?|please|but|then|also|can\s+you|could\s+you)\s+)*(?:"
    r"(?:(?:set|write|have|switch|rename|recolou?r|make|change|turn|swap|put|i\s+want)\s+)?(?:the|its|all\s+the)\s+"
    r"(?:(?:big|small|second|first|last)\s+)?"
    r"(?:titles?|headlines?|words|text|letters|background|colou?rs?|outlines?|order|line|strip)|"
    r"(?:(?:set|i\s+want|use)\s+)?(?:(?:another|other|(?:a\s+)?(?:new|different|better))\s+)?"
    r"(?:titles?|headlines?|background|outlines?)(?!\s+of)"
    r")\b",
    re.IGNORECASE,
)
_SAME_ONE = re.compile(r"\b(?:the|this|that|my|same)\s+thumb(?:nail|mail)\b", re.IGNORECASE)
_NOT_IT = re.compile(
    r"\b(?:desktops?|screens?|pc|documents?|slides?|pages?|files?|folders?|apps?|windows?|web\s?sites?|lights?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Layout:
    """Everything a thumbnail is made of, kept so that the next wish changes only one thing about it."""

    photos: tuple[str, ...]
    """In the workspace, from left to right."""
    title: str
    line: str
    ground: str
    ink: str
    shape: str
    seed: int

    def note(self) -> dict[str, Any]:
        return asdict(self)


def read_note(note: dict[str, Any]) -> Layout | None:
    if not note:
        return None
    try:
        layout = Layout(**{**note, "photos": tuple(str(p) for p in note["photos"])})
    except (KeyError, TypeError):
        return None
    return layout if layout.photos else None


def split(text: str) -> tuple[str, list[str]]:
    """What the owner wrote, and the photos that came with it."""
    found = list(_ATTACHED.finditer(text))
    if not found:
        return text.strip(), []
    photos = [path for m in found if Path(path := m[2].strip()).suffix.lower() in _ENDINGS]
    return text[: found[0].start()].strip(), list(dict.fromkeys(photos))


def wanted(text: str) -> bool:
    """A thumbnail, and photos to make it from."""
    said, photos = split(text)
    return bool(photos) and THUMBNAIL.search(said) is not None


def then(text: str) -> How | None:
    """What they want of the thumbnail that was just made: "again", "change" or "move". None: it is not about that."""
    said, _photos = split(text)
    if film(said, had_picture=True) == "move":
        return "move"
    about = len(said) <= 400 and _NOT_IT.search(said) is None
    if about and (_ABOUT_IT.match(said) or _SAME_ONE.search(said)):
        return "change"
    how = wish(said, had_picture=True)
    return how if how in ("again", "change") else None


def shape_of(named: str, kept: str = "wide") -> str:
    """One of SIZES, from the format they named."""
    return {"": kept, "tall": "tall", "portrait": "tall", "square": "square"}.get(named, "wide")


def order(
    said: str, photos: list[str], now: Layout | None = None, *, another: bool = False, not_again: bool = False
) -> str:
    names = ", ".join(f"{n}: {Path(p).stem.replace('_', ' ')}" for n, p in enumerate(photos, 1))
    before = ""
    if now is not None:
        have = {"title": now.title, "line": now.line, "ground": now.ground, "ink": now.ink}
        before = (_ANOTHER if another else _BEFORE).format(now=json.dumps(have, ensure_ascii=False))
        if not_again:
            before += f'The title has to read differently from "{now.title}".\n'
    return _ORDER.format(
        today=today(), said=said.strip()[:3_000], photos=names, before=before, refuse=REFUSE_RULE
    )


def read_words(raw: str) -> Words | None:
    try:
        words = Words.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return None
    words.title = " ".join(words.title.split()).strip(" \"'")[:60]
    words.line = " ".join(words.line.split()).strip(" \"'")[:48]
    words.ground = words.ground if words.ground in GROUNDS else "blue"
    words.ink = words.ink if words.ink in INKS else "yellow"
    return words if words.title else None


def arranged(photos: list[str], numbers: list[int]) -> tuple[str, ...]:
    """The photos in the order the model named, and none lost when it forgot one."""
    named = [photos[n - 1] for n in dict.fromkeys(numbers) if 1 <= n <= len(photos)]
    return tuple(named + [p for p in photos if p not in named])


_COLOUR = re.compile(
    rf"\b(?:colou?r\w*|dark\w*|bright\w*|light\w*|{'|'.join({*GROUNDS, *INKS})})\b", re.IGNORECASE
)
_NAMES: dict[str, re.Pattern[str]] = {
    "title": re.compile(r"\b(?:titles?|headlines?|words?|texts?|letters?)\b", re.IGNORECASE),
    "line": re.compile(r"\b(?:small\s+(?:line|words?|text)|lines?|subtitles?|strip|tag)\b", re.IGNORECASE),
    "ground": re.compile(r"\b(?:backgrounds?|backdrop)\b", re.IGNORECASE),
    "order": re.compile(r"\b(?:order|left|right|middle|cent(?:er|re)|front|swap|switch)\b", re.IGNORECASE),
}


def wishes(said: str, listed: list[str]) -> set[str]:
    """What is to be different: what they named. The model's list decides only where their words leave it open."""
    named = {part for part, words in _NAMES.items() if words.search(said)}
    if not named:
        # "Make it vertical" is about the format and nothing else.
        return set() if shape_in(said) else set(listed)
    if "title" not in named or not _COLOUR.search(said):
        return named
    # "Make the title red" means its colour, and "call it Red Devils" its words.
    meant = (named | {"ink"}) & set(listed)
    return meant or (named if "ground" in named else named - {"title"} | {"ink"})


def changed(now: Layout, words: Words, photos: list[str], said: str) -> Layout:
    """`now` with only that changed what they asked for. New photos stand behind the others until an order is named."""
    wants = wishes(said, words.change)
    return replace(
        now,
        photos=arranged(photos, words.order) if "order" in wants else tuple(photos),
        title=words.title if "title" in wants else now.title,
        line=words.line if "line" in wants else now.line,
        ground=words.ground if "ground" in wants else now.ground,
        ink=words.ink if "ink" in wants else now.ink,
    )


def same_words(words: Words, now: Layout | None, *, another: bool) -> bool:
    """They asked for another title and got the old one."""
    asked = another or "title" in words.change
    return now is not None and asked and words.title.casefold() == now.title.casefold()


# Cutting out


def load(workspace: Path, relative: str) -> Image.Image:
    """One photo, upright. Raises LibraryError in words for the owner."""
    name = Path(relative).name
    Image.init()
    known = [form for form in _FORMATS if form in Image.OPEN]
    try:
        with Image.open(resolve_in_workspace(workspace, relative), formats=known) as image:
            if image.width * image.height > _LARGEST or min(image.size) < 32:
                raise LibraryError(f"{name} has a size I cannot use.")
            image.load()
            upright = ImageOps.exif_transpose(image).convert("RGBA")
        upright.thumbnail(
            (2_400, 2_400), Image.Resampling.LANCZOS
        )  # more is never seen, and six large ones add up
        return upright
    except (OSError, ValueError, PathPolicyError, Image.DecompressionBombError) as e:
        raise LibraryError(f"I could not open {name} as a photo.") from e


def is_cut(image: Image.Image) -> bool:
    """It came without its background already."""
    clear = image.getchannel("A").histogram()
    return sum(clear[:16]) > 0.05 * image.width * image.height


def cut_all(images: list[Image.Image], say: Callable[[int], None] = lambda _n: None) -> list[Image.Image]:
    """Each one without its background. The model is loaded once and is gone afterwards."""
    if all(is_cut(image) for image in images):
        return [_trim(image) for image in images]
    import numpy as np
    import onnxruntime

    found = library.find(CUTTER)
    if found is None or not found.complete:
        raise LibraryError(f"{CUTTER.name} is not on this PC.")
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 2) // 2))
    options.enable_cpu_mem_arena = False
    options.log_severity_level = 3
    path = str(found.parts["cutter"])
    session = onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])
    feed = session.get_inputs()[0].name
    cut = []
    for number, image in enumerate(images, 1):
        say(number)
        if is_cut(image):
            cut.append(_trim(image))
            continue
        small = image.convert("RGB").resize((1024, 1024), Image.Resampling.BILINEAR)
        pixels = np.asarray(small, np.float32).transpose(2, 0, 1)[None] / 255 - 0.5
        seen = np.asarray(session.run(None, {feed: pixels})[0])[0, 0]
        low, high = float(seen.min()), float(seen.max())
        seen = (seen - low) / (high - low) if high - low > 1e-3 else np.zeros_like(seen)
        mask = Image.fromarray((seen * 255).astype("uint8")).resize(image.size, Image.Resampling.BICUBIC)
        # Half-seen remains of the background go, and the soft edge of hair stays.
        image.putalpha(mask.point(lambda v: 0 if v < 40 else min(255, round((v - 40) * 1.3))))
        cut.append(_trim(image))
    return cut


def _trim(image: Image.Image) -> Image.Image:
    box = image.getchannel("A").point(lambda v: 255 if v > 60 else 0).getbbox()
    if box is None or (box[2] - box[0]) * (box[3] - box[1]) < 0.01 * image.width * image.height:
        raise LibraryError("I could not find anyone in one of the photos.")
    return image.crop(box)


# Putting it together


@dataclass
class _Place:
    """Where someone stands, in shares of the canvas."""

    x: float
    height: float
    width: float
    depth: int = 0
    """Higher is further in front."""
    foot: float = 1.0
    """Where the photo ends at the bottom."""


def _places(count: int, shape: str) -> list[_Place]:
    foot = 0.84 if shape == "tall" else 1.0
    if count == 1:
        return [_Place(0.72, 0.98, 0.62)] if shape == "wide" else [_Place(0.5, 0.84, 1.1, 0, foot)]
    tall = {"wide": 0.94, "square": 0.74, "tall": 0.6}[shape]
    widest = {"wide": 1.62, "square": 1.9, "tall": 2.3}[shape]
    middle = (count - 1) / 2
    edge = {2: 0.27, 3: 0.19, 4: 0.15, 5: 0.12, 6: 0.1}[count]
    step = (1 - 2 * edge) / (count - 1)
    places = []
    for n in range(count):
        out = abs(n - middle) / middle if count > 2 else 0.0
        size = tall * (1 - 0.15 * out)
        places.append(_Place(edge + n * step, size, widest / max(count, 2.7), round(10 * (1 - out)), foot))
    return places


def _ground(size: tuple[int, int], name: str, dice: random.Random, focus: tuple[float, float]) -> Image.Image:
    """Light that breaks out behind the people, over a dark edge, with a print's dots in two corners."""
    width, height = size
    light, dark = GROUNDS[name]
    across, down = width * focus[0], height * focus[1]
    glow = ImageOps.invert(Image.radial_gradient("L"))
    reach = int(max(width, height) * 1.5)
    shine = Image.new("L", size, 0)
    shine.paste(
        glow.resize((reach, reach), Image.Resampling.BICUBIC),
        (int(across - reach / 2), int(down - reach / 2)),
    )
    picture = Image.composite(Image.new("RGB", size, light), Image.new("RGB", size, dark), shine)
    # Rays, drawn twice as large so that their edges are smooth.
    rays = Image.new("L", (width * 2, height * 2), 0)
    pen = ImageDraw.Draw(rays)
    far, turn, count = 4 * max(width, height), dice.random(), dice.choice((16, 20, 24))
    for n in range(count):
        first = (n + turn) * math.tau / count
        last = first + math.tau / count * dice.uniform(0.3, 0.6)
        edges = [(2 * across + far * math.cos(a), 2 * down + far * math.sin(a)) for a in (first, last)]
        pen.polygon([(2 * across, 2 * down), *edges], fill=dice.choice((34, 46, 60)))
    picture.paste(Image.new("RGB", size, (255, 255, 255)), mask=rays.resize(size, Image.Resampling.LANCZOS))
    dots = Image.new("L", (width * 2, height * 2), 0)
    pen = ImageDraw.Draw(dots)
    gap = max(28, width // 32)
    left = dice.random() < 0.5
    for row in range(0, 2 * height + gap, gap):
        for column in range(0, 2 * width + gap, gap):
            x = column + (gap // 2 if row // gap % 2 else 0)
            share = (x if left else 2 * width - x) / (2 * width) + row / (2 * height)
            # Largest in one upper corner and in the lower one across from it.
            size_here = gap * 0.46 * max(0.0, 1 - 2.1 * min(share, 2 - share))
            if size_here > 1:
                pen.ellipse((x - size_here, row - size_here, x + size_here, row + size_here), fill=70)
    picture.paste(Image.new("RGB", size, (0, 0, 0)), mask=dots.resize(size, Image.Resampling.LANCZOS))
    return picture


def _grown(alpha: Image.Image, by: float) -> Image.Image:
    """The shape, larger by that many pixels all around, with round corners."""
    return alpha.filter(ImageFilter.GaussianBlur(by / 1.6)).point(lambda v: min(255, max(0, (v - 14) * 9)))


@dataclass
class _Figure:
    """Someone in their place: the photo, its shape on the whole canvas, and about where the head is."""

    photo: Image.Image
    at: tuple[int, int]
    shape: Image.Image
    head: tuple[int, int, int, int]
    place: _Place


def _put(size: tuple[int, int], who: Image.Image, place: _Place, share: float) -> _Figure:
    """In their place, upright from the edge, and cut at the waist when the photo shows more."""
    width, height = size
    # How broad they are without an arm held out: the area of the shape over its height.
    broad = ImageStat.Stat(who.getchannel("A")).mean[0] / 255 * who.width
    if who.height > 2.3 * broad:
        who = who.crop((0, 0, who.width, max(8, int(2.3 * broad))))
        who = who.crop(who.getchannel("A").getbbox() or (0, 0, *who.size))
    scale = share * min(place.height * height / who.height, place.width * width / who.width)
    who = who.resize(
        (max(1, round(who.width * scale)), max(1, round(who.height * scale))), Image.Resampling.LANCZOS
    )
    alpha = who.getchannel("A")
    broad *= scale
    # The body stands where the lower half is, whichever way an arm points.
    low = alpha.crop((0, who.height // 2, who.width, who.height)).resize((who.width, 1), Image.Resampling.BOX)
    columns = list(low.tobytes())
    axis = round(sum(x * v for x, v in enumerate(columns)) / max(1, sum(columns)))
    left = round(place.x * width - (axis + who.width / 2) / 2)
    top = round(place.foot * height) - who.height
    shape = Image.new("L", size, 0)
    shape.paste(alpha, (left, top))
    half = max(4, round(0.3 * broad))
    column = alpha.crop((axis - half // 2, 0, axis + half // 2 + 1, who.height)).getbbox()
    above = top + (column[1] if column else 0)
    head = (left + axis - half, above, left + axis + half, above + round(0.75 * broad))
    return _Figure(who, (left, top), shape, head, place)


def _hidden(behind: _Figure, front: _Figure) -> float:
    """How much of the head of the one behind the other covers."""
    own, over = behind.shape.crop(behind.head), front.shape.crop(behind.head)
    seen = ImageStat.Stat(own).sum[0]
    return float(ImageStat.Stat(ImageChops.multiply(own, over)).sum[0] / seen) if seen else 0.0


def _arranged(size: tuple[int, int], people: list[Image.Image], places: list[_Place]) -> list[_Figure]:
    """From back to front, so that nobody's face is covered. When that cannot be, all of them get a little smaller."""
    best: list[_Figure] = []
    least = math.inf
    for share in (1.0, 0.9, 0.8):
        figures = [_put(size, who, place, share) for who, place in zip(people, places, strict=True)]
        count = range(len(figures))
        hides = {(b, f): _hidden(figures[b], figures[f]) for b in count for f in count if b != f}
        for line in itertools.permutations(count):
            pairs = list(itertools.combinations(line, 2))
            # Without a reason against it, those in the middle stand in front.
            usual = sum(figures[b].place.depth > figures[f].place.depth for b, f in pairs)
            cost = sum(hides[pair] for pair in pairs) + 0.01 * usual + 0.4 * (1 - share)
            if cost < least:
                least, best = cost, [figures[n] for n in line]
        if least < 0.1 * len(figures):
            break
    return best


def _stand(picture: Image.Image, figure: _Figure, ink: Colour, line: int) -> None:
    """One of them, with a white outline, a glow around it and a shadow on those behind."""
    width, height = picture.size
    colour = ImageEnhance.Color(figure.photo.convert("RGB")).enhance(1.14)
    colour = ImageEnhance.Contrast(colour).enhance(1.06)
    end = min(height, figure.at[1] + figure.photo.height)
    # Below the photo they go on, so that no outline runs along its edge.
    below = Image.new("L", (width, height + 6 * line), 0)
    below.paste(figure.shape, (0, 0))
    below.paste(
        figure.shape.crop((0, end - 2, width, end - 1)).resize((width, height + 6 * line - end)), (0, end)
    )
    whole = (0, 0, width, height)
    shadow = _grown(below, 3 * line).filter(ImageFilter.GaussianBlur(3.2 * line)).crop(whole)
    picture.paste(Image.new("RGB", picture.size, (0, 0, 0)), mask=shadow.point(lambda v: v * 6 // 10))
    picture.paste(Image.new("RGB", picture.size, ink), mask=_grown(below, 1.9 * line).crop(whole))
    picture.paste(Image.new("RGB", picture.size, (255, 255, 255)), mask=_grown(below, line).crop(whole))
    front = Image.new("RGB", picture.size)
    front.paste(colour, figure.at)
    picture.paste(front, mask=figure.shape)


_FACES = (
    "impact.ttf",
    "Impact.ttf",
    "Anton-Regular.ttf",
    "ariblk.ttf",
    "DejaVuSans-Bold.ttf",
    "LiberationSans-Bold.ttf",
)
_LATIN = re.compile(r"[\u0000-\u024f\u1e00-\u1eff\u2000-\u206f\u20a0-\u20bf\u2122]*")
_WORLD = ("NotoSansCJK-Bold.ttc", "msyhbd.ttc", "Nirmala.ttc", "NirmalaB.ttf", "segoeuib.ttf", "arialbd.ttf")


def _font(size: int, text: str) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    faces = _FACES if _LATIN.fullmatch(text) else _for(text)
    for face in faces:
        try:
            return ImageFont.truetype(face, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _for(text: str) -> tuple[str, ...]:
    """Impact knows only Latin, Greek and Cyrillic letters."""
    if any("\u0900" <= c <= "\u0dff" for c in text):
        return ("NirmalaB.ttf", "Nirmala.ttc", *_WORLD, *_FACES)
    if any("\u2e80" <= c <= "\u9fff" or "\uac00" <= c <= "\ud7ff" for c in text):
        return ("msyhbd.ttc", "malgunbd.ttf", *_WORLD, *_FACES)
    return ("segoeuib.ttf", "arialbd.ttf", *_WORLD, *_FACES)


def _broken(words: list[str], lines: int) -> list[str]:
    """The words on so many lines, as even as they go."""
    best: list[str] = [" ".join(words)]
    shortest = math.inf

    def put(rest: list[str], left: int, done: list[str]) -> None:
        nonlocal best, shortest
        if left == 1:
            option = [*done, " ".join(rest)]
            longest = max(len(line) for line in option)
            if longest < shortest:
                best, shortest = option, longest
            return
        for at in range(1, len(rest) - left + 2):
            put(rest[at:], left - 1, [*done, " ".join(rest[:at])])

    if 1 < lines <= len(words):
        put(words, lines, [])
    return best


def _set(words: str, room: tuple[int, int], most: int) -> tuple[list[str], int]:
    """How the title breaks and how large it gets, to fill its room best."""
    pieces = words.split()[:12]
    best, size_best = [words], 0
    for lines in range(1, min(most, len(pieces)) + 1):
        broken = _broken(pieces, lines)
        low, high = 12, room[1]
        while high - low > 1:
            size = (low + high) // 2
            font = _font(size, words)
            wide = max(font.getlength(line) for line in broken)
            fits = wide <= room[0] and size * 1.02 * len(broken) <= room[1]
            low, high = (size, high) if fits else (low, size)
        # One line more has to be worth it.
        if low > size_best * (1.12 if size_best else 1):
            best, size_best = broken, low
    return best, size_best


def _write(picture: Image.Image, layout: Layout, count: int) -> None:
    width, height = picture.size
    title, ink = layout.title.upper(), INKS[layout.ink]
    beside = count == 1 and layout.shape == "wide"
    margin = round(0.035 * width)
    if beside:
        room, most = (round(0.5 * width), round(0.62 * height)), 4
    else:
        share = {"wide": 0.3, "square": 0.3, "tall": 0.26}[layout.shape]
        room, most = (width - 2 * margin, round(share * height)), 2 if layout.shape != "tall" else 3
        # The words stand on dark ground, whatever the people wear.
        deep = 1.55 * room[1] + (0.07 * height if layout.shape == "tall" else 0)
        fade = Image.linear_gradient("L").resize((width, round(deep)))
        picture.paste(
            Image.new("RGB", fade.size, tuple(c // 3 for c in GROUNDS[layout.ground][1])),
            (0, height - fade.height),
            fade.point(lambda v: min(255, v * (7 if layout.shape == "tall" else 5) // 4)),
        )
    lines, size = _set(title, room, most)
    font, high = _font(size, title), round(size * 1.02)
    stroke = max(4, size // 13)
    tall = high * len(lines)
    pen = ImageDraw.Draw(picture)
    top = (height - tall) // 2 + round(0.05 * height) if beside else height - tall - round(0.03 * height)
    if layout.shape == "tall":
        top -= round(0.07 * height)  # the app's own buttons cover the lowest part
    for number, text in enumerate(lines):
        # With one line its last word stands out, with more of them the last line does.
        x = margin if beside else (width - font.getlength(text)) / 2
        y = top + number * high
        if len(lines) == 1 and " " in text:
            first, last = text.rsplit(" ", 1)
            parts = [(first + " ", (255, 255, 255)), (last, ink)]
        else:
            parts = [(text, ink if number == len(lines) - 1 else (255, 255, 255))]
        for layer in range(2):
            at = x
            for part, colour in parts:
                if layer == 0:
                    for off in (max(3, size // 18), 0):
                        black = (0, 0, 0)
                        pen.text(
                            (at + off, y + off), part, black, font, stroke_width=stroke, stroke_fill=black
                        )
                else:
                    pen.text((at, y), part, font=font, fill=colour)
                at += font.getlength(part)
    if layout.line:
        _tag(picture, layout, ink, (margin if beside else width / 2, top - 0.02 * height), beside)


def _tag(picture: Image.Image, layout: Layout, ink: Colour, at: tuple[float, float], beside: bool) -> None:
    """The small line, on a strip in the colour that stands out."""
    text, width = layout.line.upper(), picture.width
    size = round(width * (0.034 if layout.shape == "wide" else 0.044))
    font = _font(size, text)
    while size > 14 and font.getlength(text) > width * (0.46 if beside else 0.8):
        size -= 2
        font = _font(size, text)
    long, pad = font.getlength(text), size * 0.45
    left = at[0] if beside else at[0] - long / 2 - pad
    top = at[1] - size * 1.42
    slant = size * 0.28
    right, foot = left + long + 2 * pad, top + 1.42 * size
    strip = [(left + slant, top), (right + slant, top), (right - slant, foot), (left - slant, foot)]
    for corners, colour in (([(x + 4, y + 5) for x, y in strip], (0, 0, 0)), (strip, ink)):
        shape = Image.new("L", (picture.width * 2, picture.height * 2), 0)
        ImageDraw.Draw(shape).polygon([(2 * x, 2 * y) for x, y in corners], fill=255)
        mask = shape.resize(picture.size, Image.Resampling.LANCZOS)
        picture.paste(Image.new("RGB", picture.size, colour), mask=mask)
    bright = 0.3 * ink[0] + 0.59 * ink[1] + 0.11 * ink[2] > 120
    middle = top + 0.71 * size
    ImageDraw.Draw(picture).text(
        (left + pad, middle), text, font=font, fill=(0, 0, 0) if bright else (255, 255, 255), anchor="lm"
    )


def compose(people: list[Image.Image], layout: Layout) -> bytes:
    """The finished PNG."""
    size = SIZES[layout.shape]
    dice = random.Random(layout.seed)  # noqa: S311 - where the rays fall, not a secret
    places = _places(len(people), layout.shape)
    alone = len(people) == 1 and layout.shape == "wide"
    picture = _ground(size, layout.ground, dice, (0.72 if alone else 0.5, 0.42))
    ink = INKS[layout.ink]
    for figure in _arranged(size, people, places):
        _stand(picture, figure, ink, max(3, round(min(size) / 130)))
    # Dark corners hold the eye in the middle.
    edge = ImageOps.invert(Image.radial_gradient("L")).resize(size).point(lambda v: min(255, 150 + v))
    picture = ImageChops.multiply(picture, Image.merge("RGB", (edge, edge, edge)))
    _write(picture, layout, len(people))
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    return out.getvalue()


__all__ = [
    "CHANGE_FORM", "FORM", "MOST", "SIZES", "Layout", "Words", "arranged", "changed", "compose", "cut_all", "is_cut",
    "load", "order", "read_note", "read_words", "same_words", "shape_of", "split", "then", "wanted", "wishes",
]  # fmt: skip
