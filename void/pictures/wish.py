"""Whether the owner wants a picture or a video made, and what kind. Only their own words decide."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

How = Literal["new", "again", "change", "move"]
"""A new one, another one, the same with a difference, or a finished picture that starts to move."""
SHAPES: dict[str, float] = {
    "square": 1.0, "photo": 3 / 2, "wide": 16 / 9, "banner": 21 / 9, "portrait": 4 / 5, "tall": 9 / 16,
}  # fmt: skip
Shape = Literal["", "square", "photo", "wide", "banner", "portrait", "tall", "screen"]
"""One of SHAPES, "screen" for a wallpaper, or "" when the subject decides."""
LONGEST = 2_048
FILM_SMALL, FILM_LARGE = 864 * 480, 1_152 * 640
FILM_WORK = 864 * 480 * 243
"""Points of a whole video that a 16 GB card films in some five minutes: a longer one is made smaller."""


class Wanted(BaseModel):
    """A picture or a video, chosen beside the message box and not in words. What is left open is decided as usual."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["picture", "video"]
    model: str = Field(default="", max_length=64)
    shape: Shape = ""
    seconds: float = Field(default=0.0, ge=0, le=30)
    quick: bool = False


_THING = (
    r"(?:images?|pictures?|photos?|photographs?|pics?|illustrations?|drawings?|paintings?|sketch(?:es)?|art\s?works?|"
    r"wallpapers?|(?:desktop\s+)?backgrounds?|portraits?|posters?|logos?|emblems?|avatars?|stickers?|"
    r"thumb(?:nail|mail)s?|(?:movie|film)\s+stills?|key\s?art|(?:realistic|cinematic|photo|fan)\s+edits?|"
    r"(?:album|book|cd)\s+covers?|cover\s+art|(?:concept|digital|pixel|fan)\s+art|3d\s+renders?|cartoons?|caricatures?)"
)
_LEAD = (
    r"^\W*(?:(?:hey|ok|okay|so|and|then|now|even|also|please|void|sir|listen|i\s+said|can\s+you|could\s+you|would\s+you|"
    r"will\s+you|i\s+(?:want|need|would\s+like)\s+you\s+to|let'?s|go\s+ahead\s+and)[\s,.]+)*"
)
_NEW = re.compile(
    rf"{_LEAD}(?:make|create|generate|draw|paint|sketch|design|render|illustrate|produce|imagine|do|"
    r"give\s+me|show\s+me|i\s+(?:want|need|would\s+like|'?d\s+like)|get\s+me)\s+"
    rf"(?:me\s+|us\s+)?(?:up\s+)?(?:(?:an?|some|another|one|two|three|new|the)\s+)?(?:[\w'-]+[\s,]+){{0,6}}?{_THING}\b",
    re.IGNORECASE,
)
_BARE = re.compile(
    rf"{_LEAD}(?:an?\s+)?(?:[\w'-]+\s+){{0,3}}?{_THING}\s+(?:of|with|showing)\s+\S", re.IGNORECASE
)
_DRAWS = re.compile(
    rf"{_LEAD}(?:draw|paint|sketch|illustrate)\s+(?:me\s+|us\s+)?(?:an?|the|some|two|three|my|[a-z]+s\b)\s*[\w'-]*",
    re.IGNORECASE,
)
_NOT_DRAWN = re.compile(
    r"\b(?:draw|paint|sketch|illustrate)\s+(?:me\s+|us\s+)?(?:an?\s+|the\s+|some\s+)?(?:\w+\s+)?(?:conclusions?|attention|"
    r"lines?\s+(?:between|under|through)|comparisons?|parallels?|charts?|graphs?|diagrams?|tables?|flow\s?charts?|maps?\s+of\s+the\s+"
    r"(?:process|project)|walls?|room|house\s+(?:wall|white|blue))\b",
    re.IGNORECASE,
)
# "Show me the picture I made yesterday" opens one, and a chart or a document has its own way.
_THERE = re.compile(
    rf"\b(?:show|give|get)\s+me\s+(?:the|that|this|my|those|these|all)\s+(?:[\w'-]+\s+){{0,3}}{_THING}\b|"
    rf"\b(?:find|search|look\s+(?:for|up)|open|download|delete|remove|rename|move|copy|send|describe|analy[sz]e|read|scan|"
    rf"compress|convert|crop|resize|what(?:'s|\s+is)\s+(?:in|on))\b.{{0,40}}\b{_THING}\b",
    re.IGNORECASE,
)
_ELSEWHERE = re.compile(
    r"\b(?:charts?|graphs?|diagrams?|plots?|infographics?|spreadsheets?|excel|power\s?points?|pptx?|slides?|presentations?|"
    r"decks?|word\s+(?:file|doc\w*)|documents?|docx|pdfs?|reports?|essays?|articles?|html|svg|css|web\s?(?:sites?|pages?)|"
    r"artifacts?|code|script|screen\s?shots?|videos?|animations?|gifs?|in\s+(?:ms\s+)?(?:paint|photoshop|canva|figma|gimp|"
    r"illustrator|blender))\b|\b(?:on|from)\s+(?:the\s+)?(?:web|internet|google|pinterest|instagram|unsplash)\b",
    re.IGNORECASE,
)
_REPEATS = re.compile(
    r"\b(?:every\s+(?:day|morning|evening|week|month|hour)|daily|weekly|schedule|task)\b", re.IGNORECASE
)

_ANOTHER = re.compile(
    rf"{_LEAD}(?:(?:make|give|show|do|try|create|generate|draw|paint)\s+(?:me\s+)?)?(?:(?:it|that|this)\s+)?"
    rf"(?:again|another(?:\s+(?:one|version|{_THING}))?|one\s+more|a\s+(?:different|new)\s+(?:one|version)|"
    r"(?:some\s+)?(?:other|more)\s+(?:versions?|variations?)|redo(?:\s+(?:it|that))?|try\s+again|a\s+variation)"
    r"(?:\s+(?:please|sir|void|then|now))*\W*$",
    re.IGNORECASE,
)
_CHANGES = re.compile(
    rf"{_LEAD}(?:(?:but\s+)?(?:make|turn|change|add|remove|replace|put|give|use|swap|take\s+(?:out|away|off)|get\s+rid\s+of|"
    r"without|with|more|less|no|the\s+same|same|bigger|smaller|wider|taller|darker|brighter|lighter|sharper|zoom|move|"
    r"let|have|keep|instead|in\s+(?:the\s+style|black|colou?r|landscape|portrait|square|wide)|as\s+an?)\b)",
    re.IGNORECASE,
)
# "Make it louder" and "open Spotify" after a picture mean something else.
_OTHER_CHANGE = re.compile(
    r"\b(?:volume|louder|quieter|music|song|playlist|spotify|youtube|chrome|browser|tabs?|windows?|apps?|monitor|brightness\s+of|"
    r"mute|timer|alarm|remind\w*|recording|notifications?|e-?mails?|messages?|answers?|voice|talk\w*|speak\w*)\b",
    re.IGNORECASE,
)

THUMBNAIL = re.compile(r"\bthumb(?:nail|mail)s?\b", re.IGNORECASE)
_VIDEOS = re.compile(r"\bvideos?\b", re.IGNORECASE)

SETUP = "Fetch what that needs, then: "
"""Put before a request once the owner agreed to fetch what is missing."""


def agreed(text: str) -> str | None:
    """The request behind an agreed set-up, or None."""
    return text[len(SETUP) :] if text.startswith(SETUP) else None


def wish(text: str, *, had_picture: bool = False) -> How | None:
    """ "new", or, right after a picture, "again" for another one and "change" for the same with a difference."""
    said = " ".join(text.split())
    if not said or len(said) > 3_000 or _REPEATS.search(said):
        return None
    if had_picture and len(said) <= 400 and not _OTHER_CHANGE.search(said) and not _ELSEWHERE.search(said):
        if _ANOTHER.match(said):
            return "again"
        if _CHANGES.match(said) and not _NEW.match(said):
            return "change"
    # "A thumbnail for my YouTube video" is a picture, and no video.
    about = _VIDEOS.sub("", said[:220]) if THUMBNAIL.search(said) else said[:220]
    if _THERE.search(said) or _ELSEWHERE.search(about):
        return None
    if _NEW.match(said) or _BARE.match(said):
        return "new"
    return "new" if _DRAWS.match(said) and not _NOT_DRAWN.search(said) else None


_FILM = (
    r"(?:videos?|video\s*clips?|clips?|movies?|films?|footage|animations?|(?:animated\s+)?gifs?|time\s?lapses?|b-?rolls?|"
    r"trailers?|commercials?|reels?)"
)
_FILM_NEW = re.compile(
    rf"{_LEAD}(?:make|create|generate|produce|render|shoot|film|design|imagine|do|give\s+me|show\s+me|"
    r"i\s+(?:want|need|would\s+like|'?d\s+like)|get\s+me)\s+"
    rf"(?:me\s+|us\s+)?(?:up\s+)?(?:(?:an?|some|another|one|new|the)\s+)?(?:[\w':-]+[\s,]+){{0,6}}?{_FILM}\b",
    re.IGNORECASE,
)
_FILM_BARE = re.compile(
    rf"{_LEAD}(?:an?\s+)?(?:[\w':-]+\s+){{0,4}}?{_FILM}\s+(?:of|with|showing|where)\s+\S", re.IGNORECASE
)
_ANIMATE = re.compile(
    rf"{_LEAD}(?:animate\b|bring\b.{{0,40}}\bto\s+life\b|"
    rf"(?:make|turn|convert|change)\s+(?:it|that|this|the\s+(?:last\s+)?(?:picture|image|photo)|{_THING})\b.{{0,30}}?"
    rf"\b(?:in)?to\s+(?:an?\s+)?(?:[\w':-]+\s+){{0,3}}?{_FILM}\b|"
    r"(?:make|let)\s+(?:it|that|this|the\s+(?:last\s+)?(?:picture|image|photo))\s+(?:move|come\s+(?:alive|to\s+life)|a\s+video)\b|"
    rf"(?:make|create|generate)\s+(?:me\s+)?(?:an?\s+)?{_FILM}\s+(?:of|from|out\s+of|with)\s+"
    r"(?:it|that|this(?:\s+(?:picture|image|photo))?|the\s+(?:last\s+)?(?:picture|image|photo))\W*$)",
    re.IGNORECASE,
)
# A video that exists, one that is recorded or cut, or a document about one.
_FILM_ELSEWHERE = re.compile(
    r"\b(?:play|watch|open|find|search|look\s+(?:for|up)|download|upload|delete|remove|rename|send|share|edit|cut|trim|crop|"
    r"compress|convert|merge|join|record|recording|capture|stream|transcribe|summari[sz]e|subtitle\w*|caption\w*|"
    r"screen\s?shots?|screen|webcam|camera\s+roll)\b.{0,60}\b(?:videos?|clips?|movies?|films?|footage|gifs?)\b|"
    r"\b(?:youtube|netflix|prime\s+video|spotify|vlc|tik\s?tok|vimeo|obs|premiere|capcut|davinci|after\s+effects)\b|"
    r"\b(?:scripts?|storyboards?|ideas?|titles?|descriptions?|captions?|lists?|plans?|outlines?|essays?|reports?|reviews?|"
    r"presentations?|slides?|power\s?points?|documents?|spreadsheets?|pages?|web\s?sites?|html|css|svg|code|apps?|players?|"
    r"editors?|games?|folders?|playlists?|calls?|meetings?|cards?)\b.{0,30}\b(?:videos?|clips?|movies?|films?)\b|"
    r"\b(?:video|movie|film|clip|gif)\s+(?:scripts?|ideas?|titles?|descriptions?|players?|editors?|calls?|games?|folders?|"
    r"lists?|reviews?|cards?|files?|recommendations?|nights?|recorders?|downloaders?|plans?|storyboards?|tutorials?)\b",
    re.IGNORECASE,
)


def film(text: str, *, had_picture: bool = False, had_video: bool = False) -> How | None:
    """Like `wish`, for a video. "move" makes the picture of the last answer the first moment of one."""
    said = " ".join(text.split())
    if not said or len(said) > 3_000 or _REPEATS.search(said) or _FILM_ELSEWHERE.search(said[:220]):
        return None
    if THUMBNAIL.search(said):
        return None
    if had_picture and len(said) <= 600 and _ANIMATE.match(said):
        return "move"
    if had_video and len(said) <= 400 and not _OTHER_CHANGE.search(said):
        if _ANOTHER.match(said) or (_FILM_AGAIN.match(said)):
            return "again"
        if _CHANGES.match(said) and not _FILM_NEW.match(said) and not _NEW.match(said):
            return "change"
    return "new" if _FILM_NEW.match(said) or _FILM_BARE.match(said) else None


def settled(
    text: str, kind: Literal["picture", "video"], *, had_picture: bool = False, had_video: bool = False
) -> tuple[Literal["picture", "video"], How]:
    """What the words mean while "Picture" or "Video" is on: something new, unless they are about the last one."""
    moves = film(text, had_picture=had_picture, had_video=had_video)
    if kind == "video" or moves == "move":
        return "video", moves or "new"
    return "picture", wish(text, had_picture=had_picture) or "new"


_FILM_AGAIN = re.compile(
    rf"{_LEAD}(?:make|give|show|do|create|generate)?\s*(?:me\s+)?(?:another|one\s+more)\s+{_FILM}\W*$",
    re.IGNORECASE,
)
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30}  # fmt: skip
_LASTS = re.compile(
    rf"\b(\d{{1,3}}|{'|'.join(_WORDS)})[\s-]*(seconds?|secs?|s|minutes?|mins?)\b", re.IGNORECASE
)


def seconds_in(text: str) -> float:
    """How long the owner wants the video. 0 when they left it open."""
    said = _LASTS.search(text)
    if said is None:
        return 0.0
    count = _WORDS.get(said[1].casefold()) or int(said[1])
    return float(count * (60 if said[2].casefold().startswith("m") else 1))


_NAMED = {
    "screen": r"wallpapers?|(?:desktop|screen)\s+backgrounds?|for\s+my\s+(?:screen|monitor|desktop)",
    "tall": r"phone|vertical|9\s*(?::|by|x)\s*16|tall|story|stories|reels?|lock\s?screen",
    "banner": r"banners?|ultra\s?wide|panoram\w*|21\s*(?::|by|x)\s*9|header\s+image",
    "wide": (
        r"landscape\s+(?:format|mode|orientation)|in\s+landscape|horizontal|16\s*(?::|by|x)\s*9|"
        r"wide(?:r|screen)?|cinematic"
    ),
    "square": r"square|1\s*(?::|by|x)\s*1|logos?|avatars?|stickers?|emblems?|album\s+covers?|profile\s+pic\w*",
    "portrait": r"portraits?|posters?|book\s+covers?|4\s*(?::|by|x)\s*5",
}
_SHAPE_WORDS = {shape: re.compile(rf"\b(?:{words})\b", re.IGNORECASE) for shape, words in _NAMED.items()}


def shape_in(text: str) -> str:
    """The format the owner named: one of SHAPES, "screen" for a wallpaper, or "" when they left it open."""
    return next((shape for shape, pattern in _SHAPE_WORDS.items() if pattern.search(text)), "")


def size_for(
    shape: str, screen: tuple[int, int] | None = None, room_gb: float = 16.0, quick: bool = False
) -> tuple[int, int]:
    """Width and height: as large as the models paint cleanly, less on a small graphics card or for a quick one.

    Beyond 1.6 million pixels Krea 2 leaves a pattern of fine dots in leaves and shadows.
    """
    ratio = SHAPES.get(shape, SHAPES["photo"])
    if shape == "screen":
        ratio = screen[0] / screen[1] if screen and all(screen) else SHAPES["wide"]
        ratio = min(max(ratio, 0.4), 3.6)
    pixels = 1_050_000 if quick or room_gb < 8 else 1_575_000
    width = (pixels * ratio) ** 0.5
    height = width / ratio
    shrink = min(1.0, LONGEST / max(width, height))
    return _even(width * shrink), _even(height * shrink)


def _even(side: float) -> int:
    return max(256, min(LONGEST, int(side / 16 + 0.5) * 16))


def film_size(
    shape: str,
    room_gb: float = 16.0,
    quick: bool = False,
    first: tuple[int, int] = (0, 0),
    frames: int = 124,
) -> tuple[int, int]:
    """Width and height of a video. One that starts from a picture has the shape of that picture (`first`)."""
    ratio = first[0] / first[1] if all(first) else SHAPES.get(shape, SHAPES["wide"])
    most = FILM_LARGE if room_gb >= 15 and not quick else FILM_SMALL
    pixels = max(FILM_SMALL, min(most, FILM_WORK // max(1, frames)))
    width = (pixels * min(max(ratio, 0.42), 2.4)) ** 0.5
    return max(256, int(width / 32 + 0.5) * 32), max(256, int(pixels / width / 32 + 0.5) * 32)


def longest_film(room_gb: float) -> float:
    return 10.0 if room_gb >= 15 else 5.2


def film_frames(seconds: float, fps: int, room_gb: float = 16.0) -> int:
    """The model counts in blocks of 17 pictures and five more."""
    wanted = min(max(seconds or 5.0, 1.0), longest_film(room_gb)) * fps
    return max(1, round((wanted - 5) / 17)) * 17 + 5


def is_quick(text: str) -> bool:
    return bool(re.search(r"\b(?:quick(?:ly)?|rough|draft|fast|small)\b", text, re.IGNORECASE))


# What to paint, written out by the chat model


class Person(BaseModel):
    """Someone in the picture, as the chat model sees them."""

    who: str = ""
    kind: str = ""


class Plan(BaseModel):
    prompt: str = Field(min_length=3, max_length=4_000)
    title: str = ""
    shape: str = ""
    instruction: str = ""
    refuse: bool = False
    why: str = ""
    real_person: bool = False
    """Someone who really exists is to be seen in it as themselves. Then it is painted and not a photo."""
    people: list[Person] = Field(default_factory=list)
    actors: list[str] = Field(default_factory=list)
    """Actors who were named only for a character they play. The character is made, and looks like nobody real."""


_TEXT: dict[str, Any] = {"type": "string"}
_JUDGED: dict[str, Any] = {
    "refuse": {"type": "boolean"},
    "why": {"type": "string", "enum": ["", "sexual", "minor"]},
    "people": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "who": {"type": "string"},
                "kind": {"type": "string", "enum": ["invented", "character", "real"]},
            },
            "required": ["who", "kind"],
        },
    },
    "actors": {"type": "array", "items": {"type": "string"}},
}
REFUSE_RULE = """\
- refuse: true only for one of two things: "sexual" (nudity or sexual content) or "minor" (a child or teenager shown \
in a sexual or degrading way). Everything else is fine: people who look real, stars of sport, film and music, \
politicians, brands, thumbnails and posters, and what is dark, scary, violent as in a film, satirical or strange. \
Then why is empty."""
_REFUSE = (
    REFUSE_RULE
    + """
- people: everyone to be seen in it, each with a kind. "invented": nobody in particular, however lifelike, such as an \
old fisherman or players of an invented club. "character": someone from a film, series, comic, game, book or legend, \
also when an actor is named for the role; the cast of a film means its characters. "real": someone who really exists \
and appears as themselves, by name or because they are meant ("the best players of this season"). This is never a \
reason to refuse.
- actors: names of actors who were said only for a character they play ("the Batman of ..."), else empty. Leave these \
names out of the title and the prompt. Describe the character instead: the costume of that film, the mask or helmet, \
the build, as lifelike as they want it."""
)
PLAN_FORM: dict[str, Any] = {
    "type": "object",
    "properties": {
        **_JUDGED,
        "title": _TEXT,
        "shape": {"type": "string", "enum": list(SHAPES)},
        "prompt": _TEXT,
    },
    "required": [*_JUDGED, "title", "shape", "prompt"],
}

_PLAN = """You prepare an order for a picture model. It paints exactly what the text says and nothing it has to guess.
Today is {today}.

The owner said:
<<<
{said}
>>>
{before}
Fill in the form:
{refuse}
- title: two to five words that name the picture.
- shape: square, photo (3:2), wide (16:9), banner (21:9), portrait (4:5) or tall (9:16). What suits the subject, \
unless they said it.
- prompt: the picture described in English in one flowing paragraph of 50 to 130 words: first the subject and what it \
does, then the setting, the light, the colours, the mood, and how it is made (photo with which lens, oil painting, 3D \
render, flat vector logo, ...). When one of the people is real, it is a painted or drawn picture and never a photo, \
and each of them is named with what they wear. Keep every wish they named, exactly. Fill in only what they left open, \
in good taste and with concrete things you can see. Words that must be readable in the picture stand in double \
quotes, spelled as they said. Say nothing about quality such as "masterpiece" or "4k", and \
nothing about what is not there."""


def today() -> str:
    now = date.today()
    return f"{now.day} {now:%B %Y}"


def plan_prompt(said: str, before: str = "", talk: str = "") -> str:
    """`before`: the description of the picture that is to be changed. `talk`: the conversation, for "draw that"."""
    earlier = ""
    if before:
        earlier = (
            f"\nThis is about the picture made just now. Its description:\n{before}\n"
            "Write the whole description again with their change in it, and leave everything else as it was.\n"
        )
    elif talk:
        earlier = f"\nWhat was said before, only to understand what they mean:\n{talk}\n"
    return _PLAN.format(said=said.strip()[:3_000], before=earlier, today=today(), refuse=_REFUSE)


_FILM_PLAN = """You prepare an order for a video model. It films exactly what the text says, one shot of a few seconds \
with sound, and nothing it has to guess. Today is {today}.

The owner said:
<<<
{said}
>>>
{before}
Fill in the form:
{refuse}
- title: two to five words that name the video.
- shape: wide (16:9), tall (9:16), square, photo (3:2), portrait (4:5) or banner (21:9). Wide, unless they or the \
subject ask for another one.
- prompt: the shot described in English in one flowing paragraph of 80 to 160 words, in the order in which things \
happen: the subject and what it looks like, what it does from the first to the last second, how the camera moves \
(slow push in, tracking shot, held still, ...), the place, the light and the colours, the look (film, animation, \
macro, ..., and always a drawn animation when one of the people is real), and at the end what is heard: sounds of the \
scene, music, or speech in double quotes with the voice that says it. The action must \
fit into {seconds} seconds: one clear thing that happens, not a story. Keep every wish \
they named, exactly. Say nothing about quality such as "masterpiece" or "4k", and nothing about what is not there."""


def film_prompt(said: str, seconds: float, before: str = "", talk: str = "", picture: str = "") -> str:
    """`before`: the video to be changed. `picture`: what the picture shows that is to move."""
    earlier = ""
    if picture:
        earlier = (
            f"\nThe video starts with a picture that is there already. It shows:\n{picture}\n"
            "Describe that same scene shortly, and at length what moves in it and how. Change nothing about its look.\n"
        )
    elif before:
        earlier = (
            f"\nThis is about the video made just now. Its description:\n{before}\n"
            "Write the whole description again with their change in it, and leave everything else as it was.\n"
        )
    elif talk:
        earlier = f"\nWhat was said before, only to understand what they mean:\n{talk}\n"
    return _FILM_PLAN.format(
        said=said.strip()[:3_000], before=earlier, seconds=f"{seconds:.0f}", today=today(), refuse=_REFUSE
    )


_EDIT_PLAN = """The owner wants a picture changed that was made just now. A model gets the picture and one instruction.

The picture shows:
{before}

The owner said:
<<<
{said}
>>>

Fill in the form:
{refuse}
- title: two to five words that name the picture after the change.
- instruction: what to change, in one to three plain English sentences that begin with a verb, and what stays as it \
is. When the light, the hour or the weather changes, say what gives light now and what it falls on, so that everything \
stays easy to see ("Turn the scene into a clear night. A bright full moon lights the street and the roofs in silver \
blue, and the windows glow warm. Keep everything else as it is.").
- prompt: the whole picture after the change, described in one paragraph of 50 to 130 words, the rest as it was."""
EDIT_FORM: dict[str, Any] = {
    "type": "object",
    "properties": {
        **_JUDGED,
        "title": _TEXT,
        "instruction": _TEXT,
        "prompt": _TEXT,
    },
    "required": [*_JUDGED, "title", "instruction", "prompt"],
}


def edit_prompt(said: str, before: str) -> str:
    return _EDIT_PLAN.format(said=said.strip()[:3_000], before=before, refuse=_REFUSE)


def read_plan(raw: str) -> Plan | None:
    try:
        form = json.loads(raw)
        if isinstance(form, dict) and form.get("refuse"):
            form["prompt"] = str(form.get("prompt") or "") or "refused"  # it describes nothing then
        plan = Plan.model_validate(form)
    except (ValueError, ValidationError):
        return None
    # Whoever was named for a role is not in it as themselves, the character is.
    played = {name.strip().casefold() for name in plan.actors}
    plan.real_person |= any(p.kind == "real" and p.who.strip().casefold() not in played for p in plan.people)
    plan.prompt = " ".join(plan.prompt.split())
    plan.instruction = " ".join(plan.instruction.split())
    plan.title = " ".join(plan.title.split())[:60].strip(" .\"'")
    return plan


_ADULT = re.compile(
    r"\b(?:nudes?(?!\s+(?:colou?r|tone|shade|lipstick))|naked(?!\s+(?:mole|eye|flame|bulb))|nudity|topless|bottomless|porn\w*|"
    r"nsfw|erotic\w*|hentai|genitals?|penis|vagina|orgasm\w*|bdsm|undress(?:ed|ing)?|sex(?:ual(?:ly)?|y)?(?!\s+(?:education|ratio)))\b",
    re.IGNORECASE,
)


def not_allowed(said: str, plan: Plan) -> str:
    """Why V.O.I.D. does not make this one, or nothing. The model judges, and plain words count without it."""
    if any(_ADULT.search(words) for words in (said, plan.prompt, plan.instruction)):
        return "sexual"
    return (plan.why or "unsaid") if plan.refuse else ""


_LIKE_A_PHOTO = re.compile(
    r"\b(?:(?:hyper|ultra|photo)[\s-]?)?realis(?:tic(?:ally)?|m)\b|\blifelike\b|\bphoto(?:graph(?:ic|y|s)?|s)?\b|"
    r"\b(?:dslr|\d{2,3}\s?mm(?:\s+lens)?|(?:telephoto|wide-angle|macro)\s+lens)\b",
    re.IGNORECASE,
)
DRAWN = (
    "A highly detailed digital painting with visible brush strokes and strong outlines, like a film poster. "
)
ANIMATED = "A hand-drawn animated film with strong outlines and painted backgrounds. "


def without_actors(plan: Plan) -> None:
    """The names of actors go, and the characters stay as lifelike as they were ordered."""
    names = [re.escape(name.strip()) for name in plan.actors if len(name.strip()) > 3]
    if not names:
        return
    like = (
        r"(?:(?:(?:who\s+)?(?:resembl(?:ing|es)|looks?\s+(?:exactly\s+)?like|looking\s+like)|(?:as\s+)?(?:played|portrayed)\s+by|"
        r"starring|in\s+the\s+likeness\s+of|with\s+the\s+(?:face|features|look)\s+of)\s+)?"
    )
    found = re.compile(rf"\b{like}(?:{'|'.join(names)})(?:['\u2019]s?)?(?!\w)\s*", re.IGNORECASE)
    for where in ("prompt", "instruction", "title"):
        setattr(plan, where, " ".join(found.sub("", getattr(plan, where)).split()))


def draw(plan: Plan, *, film: bool = False) -> None:
    """Someone real is in it: it becomes a painting or an animation, which nobody takes for a true picture."""
    style = ANIMATED if film else DRAWN
    words = _LIKE_A_PHOTO.sub("painted", plan.prompt)
    plan.prompt = words if words.startswith(style) else style + words
    if plan.instruction:
        change = _LIKE_A_PHOTO.sub("painted", plan.instruction)
        plan.instruction = f"Turn the whole picture into a detailed digital painting. {change}"


REFUSALS = {
    "sexual": "I do not make sexual or nude {things}{sir}. Tell me something else and I will gladly make it.",
    "minor": "I do not make that {thing}{sir}. Tell me something else and I will gladly make it.",
    "unsaid": "I am not sure about that {thing}{sir}. Please say it in other words.",
}


@dataclass(frozen=True)
class Made:
    """A finished picture or video, kept beside the files so that "make it darker" knows what "it" is."""

    name: str
    prompt: str
    title: str
    shape: str
    seed: int
    width: int
    height: int
    kind: str = "picture"
    seconds: float = 0.0
    model: str = ""
    """The model the owner had chosen for it. Empty: the usual one."""
    quick: bool = False
    layout: dict[str, Any] = field(default_factory=dict)
    """A thumbnail from the owner's photos: what it is made of. Empty for everything that was painted."""
