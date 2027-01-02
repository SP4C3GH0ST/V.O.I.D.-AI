"""When the owner wants a finished document: what is asked for, and in which formats.

Only the owner's own words decide. A question about a format, a file that already exists, or a program with buttons
is not a document to write.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from void.control import documents
from void.runtime import pages
from void.runtime.base import Chunk, Completed, Delta, Stage, ToolFinished, ToolStarted
from void.runtime.writer import SIZES, Ask, Run, Writer, Written, story_of
from void.studio import look, make
from void.studio.story import Story

log = logging.getLogger("void.deliver")

KINDS: tuple[tuple[str, str], ...] = (
    ("deck", r"ppts?|pptx|power\s?points?|presentations?|slide\s?(?:decks?|shows?)|slides|decks?"),
    (
        "word",
        r"(?:ms\s|microsoft\s)?word\s(?:docs?|documents?|files?)|docx?|documents?|(?<=\bin\s)word|(?<=\bas\s)word|word(?=\s*(?:$|[.,;!?]|and\b|or\b|too\b|as\swell|on\b|about\b|please))",
    ),
    ("pdf", r"pdfs?"),
    ("sheet", r"excel(?:\s(?:sheets?|files?|spreadsheets?))?|spreadsheets?|xlsx|workbooks?"),
    (
        "page",
        r"artifacts?|artefacts?|info\s?graphics?|one[- ]pagers?|(?:html|web|interactive|visual)\s(?:reports?|articles?|briefs?)",
    ),
    ("markdown", r"markdown(?:\sfile)?|\.md(?:\sfile)?|md\sfile"),
    ("text", r"(?:plain\s)?text\sfiles?|txt(?:\sfiles?)?|\.txt|notepad\sfiles?"),
)
_GENRE = r"reports?|white\s?papers?|briefing\s(?:documents?|papers?)|case\sstud(?:y|ies)|dossiers?|fact\s?sheets?|news\s?letters?|brochures?|proposals?"
_VERB = (
    r"creat\w*|mak(?:e|ing)|generat\w*|writ(?:e|ing)|build\w*|prepar\w*|draft\w*|produc\w*|design\w*|put\stogether|compile|"
    r"compose|give\sme|get\sme|do\s(?:me\s)?an?|i\s(?:want|need|would\slike|'d\slike)|need|want|turn|convert|export|save|send\sme|"
    r"deliver|research|work\sup|come\sup\swith|redo|rewrite|change|add|put\s(?:it|this|that|these|them|everything|all)"
)
# A program or an interactive page is written as code, not as a document.
_PROGRAM = re.compile(
    r"\b(games?|apps?|applications?|calculators?|simulat\w+|animations?|web\s?sites?|web\s?pages?|landing\spages?|home\s?pages?|clocks?|timers?|"
    r"widgets?|quiz(?:zes)?|visuali[sz]ers?|playgrounds?|three\.?js|3d|components?|dashboards?|scripts?|code|program|bots?|converters?|"
    r"to-?do\slists?|trackers?|canvas|svg|css|javascript|python)\b",
    re.I,
)
_SITE = re.compile(r"\b(?:web\s?sites?|web\s?pages?|landing\spages?|home\s?pages?)\b", re.I)
_ABOUT_FORMAT = re.compile(
    r"^\W*(?:hey\s+void\W*)?(?:how\s(?:do|can|to|would)|what(?:'s|\sis|\sare)|why|which|can\syou\s(?:open|read)|do\syou)\b",
    re.I,
)
_CAN_YOU = re.compile(r"^\W*(?:hey\s+void\W*)?(?:can|could|would|will)\syou\b", re.I)
_REPEATS = re.compile(
    r"\b(every\s(?:\w+\s)?(?:day|morning|evening|night|week|month|hour|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|daily|weekly|monthly|schedule|recurring|(?:new|a|as\sa)\stask)\b",
    re.I,
)
_OPENS_APP = re.compile(
    r"\b(?:open|launch|start)\s(?:up\s)?(?:microsoft\s)?(?:word|excel|powerpoint|notepad)\b", re.I
)
_PARTS = r"colou?rs?|theme|title|cover|slides?|sections?|chapters?|parts?|pages?|charts?|tables?|graphs?|sources?|look|design|style|font"
_ELSEWHERE = re.compile(
    r"\b(volume|music|song|playlist|video|window|tab|browser|app|settings?|screen|lights?|lighting|brightness|reminder|timer|alarm|"
    r"voice|microphone|task|memory|notifications?|folder|wallpaper|channel)\b",
    re.I,
)
_AGAIN = re.compile(
    r"\b(it|this|that|these|same|the\s(?:report|deck|presentation|slides|document|artifact|one|last\sone))\b",
    re.I,
)
_LONG = re.compile(
    r"\b(detailed|in[- ]depth|deep|full|complete|comprehensive|thorough|long|extensive|proper)\b", re.I
)
_SHORT = re.compile(r"\b(short|brief|quick|one[- ]pag(?:e|er)|small|simple|summary|concise)\b", re.I)
_CHANGE = re.compile(
    r"\b(short(?:er|en)|longer|expand|add|remove|delete|drop|rewrite|reword|redo|fix|correct|change|update|replace|rename|translate|simpler|more\s\w+|less\s\w+|without|instead)\b",
    re.I,
)
_RESTYLE = re.compile(
    r"\b(dark|light|white|black|blue|navy|green|red|purple|violet|teal|turquoise|orange|yellow|neon|cyberpunk|vintage|classic|colou?rs?|theme|look|style|design)\b",
    re.I,
)


@dataclass(frozen=True)
class Order:
    kinds: tuple[str, ...]
    size: str = "deep"
    slides: int = 0
    """So many, when the owner said it and slides are all that is wanted. 0: as many as it takes."""
    again: bool = False
    """It is about the document made before in this conversation, or about the answer just given."""
    change: bool = False
    """The words change, not only the format or the colours."""
    restyle: bool = False


def kinds_in(text: str) -> tuple[str, ...]:
    """The formats asked for, in the order they are named. "This PDF" is something to read, not to make."""
    found: list[tuple[int, str]] = []
    for kind, pattern in KINDS:
        for m in re.finditer(rf"(?<![\w.])(?:{pattern})(?!\w)", text, re.I):
            before = text[max(0, m.start() - 40) : m.start()].lower()
            made = re.search(
                rf"\b(?:{_VERB})\s(?:me\s)?(?:the|this|that|my|a|an|it|both)?\s?(?:\w+\s){{0,2}}$",
                before,
                re.I,
            )
            read = re.search(
                r"\b(?:this|that|my|attached|these|those|of\s(?:the|a|an)|from\s(?:the|a|an)|in\sthe|open\sthe|read\sthe)\s(?:\w+\s){0,2}$",
                before,
            )
            if read and not made:
                continue
            found.append((m.start(), kind))
            break
    return tuple(dict.fromkeys(k for _, k in sorted(found)))


def order(text: str, *, had_document: bool = False, had_answer: bool = False) -> Order | None:
    """What document to make, or None when this is not a request for one."""
    said = " ".join(text.split())
    if not said or len(said) > 6_000 or _REPEATS.search(said) or _OPENS_APP.search(said):
        return None
    if _ABOUT_FORMAT.search(said) and not _CAN_YOU.search(said):
        return None
    verb = re.search(rf"\b(?:{_VERB})\b", said, re.I)
    kinds = kinds_in(said)
    genre = re.search(rf"\b(?:{_GENRE})\b", said, re.I)
    short_ask = len(said.split()) <= 16
    if had_document and re.search(
        r"\b(?:the|this|that|my)\s(?:\w+\s)?(?:ppt|pptx|deck|slides?|presentation|word|docx?|documents?|pdf|excel|workbook|artifact|report)\b",
        said,
        re.I,
    ):
        # "Make the slides dark" is about the one that exists.
        if (_CHANGE.search(said) or _RESTYLE.search(said)) and not re.search(
            r"\b(?:into|as|to)\san?\s", said, re.I
        ):
            kinds, genre = (), None
    refers = bool(_AGAIN.search(said) or re.search(r"\b(now|also|too|as\swell|please|instead)\b", said, re.I))
    into = (
        bool(
            re.search(
                r"\b(?:as|in|into|to)\s(?:an?\s|the\s)?(?:\w+\s){0,2}$", said[: _first(said, kinds)], re.I
            )
        )
        if kinds
        else False
    )
    restyle, change = bool(_RESTYLE.search(said)), bool(_CHANGE.search(said)) and not _only_look(said)
    about = re.search(
        r"\b(?:on|about|for|regarding|covering|comparing|explaining)\s(?!(?:it|this|that|these|them|the\ssame)\b)\w",
        said,
        re.I,
    )
    if (
        had_document
        and short_ask
        and not kinds
        and not (genre and about)
        and (verb or change)
        and (restyle or change)
        and not _ELSEWHERE.search(said)
    ):
        if refers or re.search(rf"\b(?:{_PARTS})\b", said, re.I):
            return Order((), again=True, change=change, restyle=restyle)
    if short_ask and refers and kinds and (verb or into) and not about and (had_document or had_answer):
        return Order(kinds, again=True, change=had_document and change, restyle=restyle)
    program = _PROGRAM.search(said)
    if program and (not kinds or kinds == ("page",)):
        return None
    if not (kinds or genre) or not (verb or into):
        return None
    if kinds == ("sheet",) and not genre:
        # A budget or a list with formulas is made cell by cell by the spreadsheet tool.
        return None
    return Order(kinds or ("page",), size_of(said, kinds), slides_in(said) if kinds == ("deck",) else 0)


_COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}  # fmt: skip
_COUNT = rf"(?:\d{{1,2}}|(?<!\bthe )(?:{'|'.join(_COUNTS)}))"


_COUNTED = re.compile(
    rf"\b({_COUNT})(?:\s*(?:-|to)\s*{_COUNT})?[\s-]*(pages?|slides?)\b(?!\s+(?:per|each|for each)\b)", re.I
)


def slides_in(text: str) -> int:
    """How many slides the owner asked for. 0 when they did not say."""
    m = _COUNTED.search(text)
    if m is None or m[2].lower().startswith("page"):
        return 0
    said = _COUNTS.get(m[1].lower()) or int(m[1])
    return said if 2 <= said <= 30 else 0


def size_of(text: str, kinds: tuple[str, ...]) -> str:
    """How much to write. A page or slide count the owner gives comes first."""
    if m := _COUNTED.search(text):
        said = _COUNTS.get(m[1].lower()) or int(m[1])
        count = said if m[2].lower().startswith("page") else said / 2.2
        return (
            "brief"
            if count < 2.4
            else "medium"
            if count < 4
            else "deep"
            if count < 6
            else "full"
            if count < 9
            else "thesis"
        )
    if _SHORT.search(text) or re.search(r"\binfo\s?graphic", text, re.I):
        return "brief"
    if _LONG.search(text):
        return "full"
    return "medium" if set(kinds) <= {"text", "markdown"} and kinds else "deep"


def asks_about(text: str) -> bool:
    """A question about a format rather than a wish for a file."""
    return bool(_ABOUT_FORMAT.search(text)) and not _CAN_YOU.search(text)


def elsewhere(text: str) -> bool:
    """About the PC, an app or VOID itself, not about something made in this chat."""
    return bool(_ELSEWHERE.search(text)) or bool(_REPEATS.search(text)) or bool(_OPENS_APP.search(text))


def _only_look(text: str) -> bool:
    return bool(_RESTYLE.search(text)) and not re.search(
        r"\b(add|remove|delete|drop|rewrite|reword|short|longer|expand|translate|fix|correct|part|section|chapter|slide|title)\b",
        text,
        re.I,
    )


def _first(text: str, kinds: tuple[str, ...]) -> int:
    spots = [
        m.start()
        for kind, pattern in KINDS
        if kind in kinds
        if (m := re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text, re.I))
    ]
    return min(spots, default=0)


def wants_program(text: str) -> bool:
    """An interactive thing to be written as one web page: a game, a calculator, a site."""
    said = " ".join(text.split())
    if _ABOUT_FORMAT.search(said) and not _CAN_YOU.search(said):
        return False
    made = re.search(rf"\b(?:{_VERB})\b", said, re.I)
    artifact = re.search(r"\b(?:artifacts?|artefacts?)\b", said, re.I)
    return bool(
        made
        and artifact
        and _PROGRAM.search(said)
        and not re.search(r"\b(python|\.py|script|bot)\b", said, re.I)
    )


def is_site(text: str) -> bool:
    """A page to read, however it is asked for: it needs facts and no program of its own."""
    rest = _SITE.sub(" ", text)
    return bool(_SITE.search(text)) and not re.search(
        r"\b(games?|apps?|applications?|calculators?|simulat\w+|clocks?|timers?|stop\s?watch(?:es)?|count\s?downs?|counters?|quiz(?:zes)?|"
        r"visuali[sz]ers?|playgrounds?|converters?|generators?|trackers?|planners?|editors?|to-?do|check\s?lists?|buttons?|sliders?)\b",
        rest,
        re.I,
    )


_FILLER = re.compile(
    rf"\b(?:{_VERB}|{_GENRE}|{'|'.join(p for _, p in KINDS if '(?=' not in p)}|word|documents?|files?|hey|void|please|can|could|would|will|you|"
    r"me|a|an|the|in|on|as|to|into|for|with|and|or|of|about|now|just|quickly|new|nice|good|great|proper|detailed|short|long|brief|full|"
    r"complete|some|it|this|that|these|same|also|too|format|form|version|one|using|use|i|we|us|my|our|\d+|pages?)\b",
    re.I,
)


def topic(text: str) -> str:
    """What the document is to be about, as far as the words say. Empty for "make me a PPT"."""
    return " ".join(re.sub(r"[^\w\s'&-]", " ", _FILLER.sub(" ", text)).split())


# Making it

TOOLS = {
    "page": ("create_report", "Making the artifact", "artifacts"),
    "deck": ("create_presentation", "Making the slides", "presentations"),
    "word": ("create_document", "Making the Word document", "documents"),
    "sheet": ("create_spreadsheet", "Making the workbook", "spreadsheets"),
    "pdf": ("create_pdf", "Making the PDF", "documents"),
    "text": ("create_note", "Making the text file", "notes"),
    "markdown": ("create_note", "Making the Markdown file", "notes"),
}
_ASKS_TOPIC = "What should it be about?"


@dataclass(frozen=True)
class Kept:
    doc: Written
    story: Story
    kinds: tuple[str, ...]


def kept(workspace: Path, key: str, history: list[dict[str, Any]]) -> Kept | None:
    """The document made a few messages ago in this conversation."""
    found = make.recall(workspace, key)
    if found is None:
        return None
    story, more = found
    said = " ".join(str(m.get("content") or "") for m in history[-8:] if m.get("role") == "assistant")
    if story.title not in said or "doc" not in more:
        return None
    return Kept(Written.load(more["doc"]), story, tuple(more.get("kinds") or ()))


def last_answer(history: list[dict[str, Any]]) -> str:
    said = next((str(m.get("content") or "") for m in reversed(history) if m.get("role") == "assistant"), "")
    return said if len(said.split()) >= 60 else ""


def with_topic(text: str, history: list[dict[str, Any]]) -> str:
    """The request together with its subject, when the owner answers VOID's question about it."""
    if len(history) < 2 or not str(history[-1].get("content") or "").rstrip().endswith(_ASKS_TOPIC):
        return text
    asked = next((str(m.get("content") or "") for m in reversed(history) if m.get("role") == "user"), "")
    return f"{asked.rstrip(' .')} about {text}" if asked and order(asked) else text


def earlier(history: list[dict[str, Any]], room: int = 3_000) -> str:
    """The end of the conversation, for "make a report about that"."""
    out: list[str] = []
    for m in reversed(history):
        said = " ".join(str(m.get("content") or "").split())
        if m.get("role") not in ("user", "assistant") or not said:
            continue
        line = f"{'Me' if m['role'] == 'user' else 'You'}: {said[:1_600]}"
        if sum(map(len, out)) + len(line) > room:
            break
        out.insert(0, line)
    return "\n".join(out)


async def deliver(
    wanted: Order,
    text: str,
    *,
    ask: Ask,
    run: Run,
    workspace: Path,
    key: str,
    history: list[dict[str, Any]],
    before: Kept | None = None,
    spoken: bool = False,
) -> AsyncIterator[Chunk]:
    """Writes the document and makes every format asked for. Says only what was really made."""
    writer = Writer(ask, run)
    size = SIZES[wanted.size]
    if wanted.slides:
        # The cover is one of them, and each part gets one: short enough to fit there.
        size = replace(size, parts=wanted.slides - 1, words=min(size.words, 90), exact=True)
    opening = ""
    answer = last_answer(history)
    if not wanted.again and not topic(text) and not answer:
        question = f"Gladly. {_ASKS_TOPIC}"
        yield Delta(question)
        yield Completed(question, extra={"dialogue": {"kind": "document_topic"}})
        return
    if spoken:
        opening = (
            "I am working on it now. It takes a few minutes. "
            if not wanted.again or wanted.change
            else "One moment. "
        )
        yield Delta(opening)
    doc: Written | None = None
    if wanted.again and before is not None:
        doc = before.doc
        if wanted.change:
            async for step in writer.revise(doc, text):
                yield step
        if wanted.restyle:
            doc.look = look.restyle(
                text, before.story.look or doc.look or look.choose(f"{doc.request} {doc.title}").name
            )
    elif wanted.again and answer:
        yield Stage("Setting out the text")
        doc = await writer.from_answer(text, answer)
    if doc is None:
        request = text
        if history and (_AGAIN.search(text) or not topic(text)):
            request = f"{text}\n\nEarlier in this conversation:\n{earlier(history)}"
        yield Stage("Working out what is needed")
        plan = await writer.understand(request, size)
        if plan.facts:
            async for event in writer.gather(size):
                yield event
            if not writer.pages:
                why = (
                    "None of the searches answered, so the internet may be down."
                    if writer.failed
                    else "The searches brought up nothing on it."
                )
                said = f"I made no file. {why} Without sources I would have to make things up."
                yield Delta(said)
                yield Completed(opening + said)
                return
        async for made in writer.write(request, size):
            if isinstance(made, Written):
                doc = made
            else:
                yield made
    if doc is None or not doc.parts:
        said = "I could not write it: the model gave no usable text. Please ask me again."
        yield Delta(said)
        yield Completed(opening + said)
        return
    kinds = wanted.kinds or (before.kinds if before else ()) or ("page",)
    story = story_of(doc)
    done: list[str] = []
    failed: list[str] = []
    async for event in produce(kinds, story, workspace, done, failed):
        yield event
    if done:
        pages.forget(workspace, key)
        await asyncio.to_thread(make.keep, workspace, key, story, doc=doc.dump(), kinds=list(kinds))
    said = closing(story, done, failed, sources=len(story.sources), again=wanted.again)
    yield Delta(said)
    yield Completed(opening + said, extra={"options": others(kinds)} if done and not spoken else {})


async def produce(
    kinds: tuple[str, ...], story: Story, workspace: Path, done: list[str], failed: list[str]
) -> AsyncIterator[ToolStarted | ToolFinished]:
    """One step for each file. `done` and `failed` get the kinds."""
    for kind in kinds:
        tool, label, folder = TOOLS[kind]
        suffix, name = make.FORMATS[kind]
        path = documents.new_file(workspace, folder, story.title, suffix)
        call = uuid4().hex
        yield ToolStarted(call, tool, label, path.name)
        why = ""
        try:
            ok = await asyncio.to_thread(make.write, path, kind, story)
        except Exception as e:
            # One format that fails must not take the finished ones away.
            log.exception("could not make the %s", name)
            ok, why = False, str(e)[:160]
        (done if ok else failed).append(kind)
        shown = {"name": path.name, "path": path.relative_to(workspace).as_posix(), "location": str(path)}
        yield ToolFinished(
            call,
            tool,
            f"{path.name}: created" if ok else f"{name} not made: {why or 'it did not open again'}",
            ok,
            {"file": shown, "opened": False} if ok else {},
        )


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _named(kind: str) -> str:
    name = make.FORMATS[kind][1]
    return f"{'an' if name[0] in 'aeiou' else 'a'} {name}"


def closing(
    story: Story, done: list[str], failed: list[str], *, sources: int = 0, again: bool = False
) -> str:
    """What was made, its main finding, and what did not work."""
    if not done:
        return f"The text of \u201c{story.title}\u201d is written, but I could not make {_listed([_named(k) for k in failed])} from it."
    out = [f"**{story.title}** is {'now ' if again else ''}ready as {_listed([_named(k) for k in done])}."]
    if story.subtitle and not again:
        out.append(story.subtitle if story.subtitle[-1] in ".!?" else story.subtitle + ".")
    if sources and not again:
        where = "named in the notes of the last slide" if story.tight else "listed at the end"
        out.append(f"It rests on {sources} source{'s' if sources != 1 else ''}, {where}.")
    if failed:
        out.append(f"I could not make {_listed([_named(k) for k in failed])}.")
    return " ".join(out)


def others(kinds: tuple[str, ...]) -> list[str]:
    """Quick answers: the same document in the formats people ask for next."""
    more = [
        ("deck", "Also as PowerPoint"),
        ("pdf", "Also as PDF"),
        ("word", "Also as Word"),
        ("page", "Also as an artifact"),
    ]
    return [text for kind, text in more if kind not in kinds][:3]


CLAIM = re.compile(
    r"\b(?:i(?:'ve|\shave)?\s(?:just\s)?(?:created|generated|made|prepared|saved|built|compiled|put\stogether|written)|(?:is|are)\s(?:now\s)?(?:ready|saved|created|available|attached))\b"
    r"[^.!?\n]{0,80}\b(?:artifacts?|files?|word\sdocuments?|documents?|spreadsheets?|workbooks?|pdfs?|presentations?|slide\sdecks?|ppt|reports?)\b"
    r"|\b(?:artifacts?|files?|documents?|spreadsheets?|workbooks?|pdfs?|presentations?|slide\sdecks?|ppt|reports?)\b[^.!?\n]{0,40}\b(?:is|are|has\sbeen|have\sbeen)\s(?:now\s)?(?:ready|saved|created|generated|attached|available)\b",
    re.I,
)
"""A sentence that says a file exists. It is only allowed to stand after a tool really made one."""


def about_document(text: str) -> bool:
    """A question that may be about the document made before."""
    return (
        bool(
            re.search(
                rf"\b(report|deck|slides?|presentation|document|artifact|pdf|sources?|{_PARTS})\b", text, re.I
            )
        )
        or len(text.split()) <= 8
    )
