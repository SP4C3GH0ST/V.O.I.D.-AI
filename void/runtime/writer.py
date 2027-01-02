"""Writes a finished document the way a careful person does: look it up, plan it, write it part by part, check it.

A small local model that is asked for "a report" in one go writes little and invents the rest. So V.O.I.D. does the
steps: it searches and reads the pages, the model plans the parts from what was found, each part is written from the
pages that fit it, and every figure is looked for in those pages. What is not in them is taken out again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

from void.runtime.base import Stage, ToolFinished, ToolStarted
from void.runtime.steps import finished, started
from void.studio.story import Item, Story, bare, clean, from_markdown

log = logging.getLogger("void.writer")

Message = dict[str, Any]
Ask = Callable[[list[Message], dict[str, Any] | None, int], Awaitable[str]]
"""Messages, a JSON form to fill in or None, and the most tokens to write. Gives back the text."""
Run = Callable[[str, dict[str, Any]], Any]
"""Runs one of VOID's own tools in the calling thread and gives back its ToolResult."""

Depth = Literal["brief", "medium", "deep", "full", "thesis"]


@dataclass(frozen=True)
class Size:
    parts: int
    words: int
    """For each part."""
    reads: int
    searches: int
    exact: bool = False
    """Slides that the owner counted: exactly so many parts, each short enough for one of them."""


SIZES: dict[str, Size] = {
    "brief": Size(3, 110, 5, 2),
    "medium": Size(5, 170, 8, 4),
    "deep": Size(7, 230, 12, 5),
    "full": Size(8, 280, 14, 6),
    "thesis": Size(12, 320, 20, 8),
}
_MATERIAL = 17_000
"""Characters of source text beside each part. More would push the instructions out of the model's window."""
_SKIP = (
    "youtube.",
    "youtu.be",
    "facebook.",
    "instagram.",
    "tiktok.",
    "pinterest.",
    "x.com",
    "twitter.",
    "linkedin.",
    "quora.",
    "scribd.",
    "slideshare.",
)


class Plan(BaseModel):
    title: str = Field(default="", max_length=200)
    kicker: str = Field(default="", max_length=60)
    facts: bool = True
    articles: list[str] = Field(default_factory=list)
    searches: list[str] = Field(default_factory=list)
    news: list[str] = Field(default_factory=list)
    days: int = Field(default=0, ge=0, le=400)
    """How far back the events may lie. 0 when the document is not about recent events."""


class Event(BaseModel):
    title: str = Field(max_length=160)
    why: str = Field(default="", max_length=500)
    search: str = Field(max_length=160)


class Picked(BaseModel):
    title: str = Field(default="", max_length=200)
    events: list[Event] = Field(default_factory=list)


class Part(BaseModel):
    title: str = Field(max_length=160)
    about: str = Field(default="", max_length=600)
    form: Literal["prose", "points", "table", "timeline", "steps"] = "prose"


class Outline(BaseModel):
    title: str = Field(default="", max_length=200)
    parts: list[Part] = Field(default_factory=list)


class Change(BaseModel):
    part: str = Field(max_length=160)
    action: Literal["rewrite", "remove", "add"] = "rewrite"
    what: str = Field(default="", max_length=600)
    form: Literal["prose", "points", "table", "timeline", "steps"] = "prose"


class Changes(BaseModel):
    title: str = Field(default="", max_length=200)
    searches: list[str] = Field(default_factory=list)
    changes: list[Change] = Field(default_factory=list)


class Name(BaseModel):
    title: str = Field(default="", max_length=200)
    kicker: str = Field(default="", max_length=60)


class Figure(BaseModel):
    figure: str = Field(max_length=40)
    meaning: str = Field(max_length=200)


class Face(BaseModel):
    subtitle: str = Field(default="", max_length=500)
    figures: list[Figure] = Field(default_factory=list)


@dataclass
class Page:
    title: str
    url: str
    text: str


@dataclass
class Written:
    """Everything needed to build the document again, or to change one part of it."""

    request: str
    title: str
    kicker: str = ""
    subtitle: str = ""
    stats: list[Item] = field(default_factory=list)
    parts: list[Item] = field(default_factory=list)
    """`title` and the part's Markdown, with [n] for page n."""
    pages: list[Page] = field(default_factory=list)
    look: str = ""
    facts: bool = True
    tight: bool = False
    """One slide for each part, because the owner said how many slides."""

    def dump(self) -> dict[str, Any]:
        kept = asdict(self)
        for p in kept["pages"]:
            p["text"] = p["text"][:7_000]
        return kept

    @staticmethod
    def load(raw: dict[str, Any]) -> Written:
        def items(found: list[dict[str, str]]) -> list[Item]:
            return [Item(i["title"], i["text"]) for i in found]

        return Written(
            **{
                **raw,
                "stats": items(raw["stats"]),
                "parts": items(raw["parts"]),
                "pages": [Page(**p) for p in raw["pages"]],
            }
        )


def _form(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required}


_TEXT = {"type": "string"}


def _list(of: dict[str, Any], most: int, least: int = 0) -> dict[str, Any]:
    return {"type": "array", "items": of, "maxItems": most} | ({"minItems": least} if least else {})


_VOICE = """\
You write finished documents that a careful editor would sign. Plain, exact English in the active voice. Say the
concrete thing: who, what, how much, when. Short words over long ones. No filler, no hype, no throat-clearing, no
"in conclusion", no talk about the document itself, no emoji. Vary the length of your sentences. Write only what was
asked for, ready to print."""

_PLAN = """\
{request}

---
Do not write the document yet. Today is {today}. Fill in this form as JSON.
title: a specific title of 3 to 9 words that says what the document is about. No colon, no year unless it matters.
kicker: 1 to 3 words for the kind of document, for example "Market report" or "Travel guide".
facts: true when the document must state facts about the real world, such as news, companies, prices, science, places or
  people. false for a letter, a story, a poem, a CV, or a text whose content I already gave you above.
articles: up to 3 exact names of encyclopedia articles for the established subjects in it. Empty when it is only about
  recent news.
searches: up to {searches} web searches, each on another side of the subject, with the year where it matters.
news: up to {news} short searches in the news, only when I ask about recent events: first the subject as a whole, such as
  "technology" or "big tech companies", then its main sides or names. You do not know what happened lately, so do not
  guess at events, products or launches.
days: when I ask about recent events, how many days back I mean: 1 for today, 7 for this week or when I do not say.
  0 for everything else."""

_OUTLINE = """\
{request}

---
Today is {today}. This was found:

{material}

---
Plan the document from this material as JSON. Do not write it yet.
title: a specific title of 3 to 9 words.
parts: about {parts} parts in the order they should be read. Every part must stand on facts in the material, and no
  two parts may cover the same thing. No introduction, no conclusion and no part for sources.{recent}
  title: 1 to 6 words that say what is in the part, not "Overview" or "Background".
  about: one sentence with the exact facts, names and figures from the material that belong in it.
  form: table when the material has 3 or more figures that can be compared, timeline for dated events, points for
  separate items side by side, steps for a real sequence, otherwise prose. Use at least two different forms."""

_PICK = """\
{request}

---
Today is {today}. These are headlines from the news searches:

{heads}

And these are passages from round-ups:

{round_ups}

---
Pick the events for this document as JSON.
title: a specific title of 3 to 9 words for the whole document.
events: the {parts} most important events since {first} that fit what I asked, the weightiest first. Weigh how many
  people, how much money and which big names an event touches, and whether several sources carry it. No stock tips, no
  market summaries, no opinion pieces, no lists of products, no local news, and never the same event twice.
  title: who did what, in 4 to 9 words. why: one sentence with the key facts from above.
  search: 3 to 6 words that find news about exactly this event."""

_RECENT = """
  This is about what happened from {first} to {last}. Give each of the most important events a part of its own, the
  weightiest first, and name the event and who did it in the title. Leave out anything older, stock tips, opinion and
  events that the material only mentions in passing. Small related events may share one part."""

_PLAIN_OUTLINE = """\
{request}

---
Plan this document as JSON. Do not write it yet.
title: its title, or for a letter its subject in 2 to 7 words.
parts: the parts in the order they should be read, at most {parts}. A letter, a poem or a short text has exactly one.
  title: 1 to 6 words. about: one sentence with what belongs in it. form: prose, points, steps, timeline or table."""

_FORMS = {
    "prose": "Two or three connected paragraphs. Set the most telling figure in **bold**, once.",
    "points": "One or two opening sentences, then 3 to 6 points, each written as: - **Short name**: one or two full sentences.",
    "table": (
        "One or two opening sentences, then a Markdown table of 3 to 8 rows that compares figures from the material. Put "
        'the unit in the column heading, for example "Revenue ($ billion)", and one plain number in each cell. After it, '
        "one or two sentences on what the figures show. If the material has no figures to compare, write paragraphs."
    ),
    "timeline": "One opening sentence, then dated points from oldest to newest, each written as: - 12 March 2025: what happened.",
    "steps": "One opening sentence, then a numbered list. Each step: 1. **Short name**: what to do and why.",
}

_ONE_SLIDE = """
It has to fit on one slide: at most 5 points, steps, dates or table rows, and only one list or table."""

_PART = """\
The document: {request}
Its title: {title}
Its parts: {parts}
Today is {today}.
{material}
---
Write only the part "{part}". It covers: {about}
{form}
About {words} words. Start with the first sentence; do not repeat the heading.{rules}{before}"""

_FROM_PAGES = """
Use only the material above. After each fact put the number of its source in square brackets, like [2]. Copy names,
dates and figures exactly. What the material does not say, you leave out."""

_LATELY = """
Write what is new since {first}. Older facts only where the reader needs them to follow."""

_FROM_OWNER = """
Use only the details the owner gave. Where a needed detail is missing, such as a name or a date, write it as a
placeholder in brackets, like [your address]. Never invent one."""

_FROM_MEMORY = """
There are no sources. State only what you are certain of, and give no exact figure you are not sure about."""

_MEND = """\
Your part:

{text}

---
These figures are not in the material: {wrong}
Write the part again in the same form. Correct each of them from the material, or leave its sentence or table row out."""

_CHANGE = """\
You wrote this document: {title}
Its parts:
{parts}

Now I say: {wish}

---
Fill in this form as JSON. Do not write the text yet.
title: the title as it should be now.
changes: only the parts that must change for what I said. For a wish about the whole text, such as shorter, simpler or
  another language, name every part.
  part: the exact title of the part, or the title of a new one. action: rewrite, remove or add.
  what: one sentence with what has to be different. form: the form the part should have.
searches: up to 2 web searches, only when new facts are needed that the document does not have."""

_NAME = """\
{text}

---
Fill in this form as JSON for the cover of this text.
title: a specific title of 3 to 9 words that says what it is about. No colon.
kicker: 1 to 3 words for the kind of document, for example "Market report" or "Travel guide"."""

_FACE = """\
{title}

{body}

---
Fill in this form as JSON for the cover of this document.
subtitle: one or two plain sentences, at most 40 words, with the main finding. Not what the document "covers".
figures: the 3 or 4 most telling figures, copied exactly from the text. figure: only the number with its unit, for
  example "$1.2 billion" or "34%". meaning: what it counts, in at most 9 words. Leave it empty when the text has none."""


def _date(now: datetime) -> str:
    return f"{now:%A} {now.day} {now:%B %Y}"


def site(url: str) -> str:
    return re.sub(r"^www\.", "", urlsplit(url).hostname or url)


# Checking figures

_NUMBER = re.compile(r"(?<![\w.])\d[\d,\u00a0\u202f]*(?:\.\d+)?")
_AMOUNT = re.compile(
    r"[$\u20ac\u00a3\u20b9]\s?\d[\d,.]*|\d[\d,.]*\s?(?:%|per\s?cent|(?:million|billion|trillion|crore|lakh|bn|mn)\b)",
    re.I,
)
_MARK = re.compile(
    r"\s*[\[(\u3010](?:sources?\s*)?(\d{1,2}(?:\s*[,;&-]\s*\d{1,2})*)(?:\s*,?\s*(?:p|line)[^\]\u3011)]*)?[\]\u3011)](?!\()",
    re.I,
)


def _plain(number: str) -> str:
    said = re.sub(r"[,\u00a0\u202f]", "", number)
    return said.rstrip("0").rstrip(".") if "." in said else said


def figures(text: str) -> set[str]:
    return {_plain(n) for n in _NUMBER.findall(text)}


def unsupported(text: str, known: set[str]) -> list[str]:
    """Figures that are in no source. Small counts such as "three of the 8 parts" are words, not claims."""
    said = re.sub(r"^\s*\d{1,2}[.)]\s", " ", _MARK.sub(" ", text), flags=re.M)
    out = []
    for n in _NUMBER.findall(said):
        plain = _plain(n)
        if plain in known or ("." not in plain and int(plain) <= 12):
            continue
        out.append(n)
    return list(dict.fromkeys(out))


def misplaced(text: str, pages: list[Page], request: str = "") -> list[str]:
    """Amounts and shares that are not in the source named after them, although some other source has the number."""
    asked, out = figures(request), []
    for piece in re.split(r"(?<=[.!?\]\u3011])\s+(?=[A-Z\u201c\"*-])|\n", text):
        cited_here = [int(n) for m in _MARK.finditer(piece) for n in re.findall(r"\d+", m[1])]
        if not cited_here:
            continue
        there = set().union(
            *(
                figures(pages[n - 1].title + " " + pages[n - 1].text)
                for n in cited_here
                if 1 <= n <= len(pages)
            )
        )
        for m in _AMOUNT.finditer(_MARK.sub(" ", piece)):
            number = _NUMBER.search(m[0])
            if number and _plain(number[0]) not in there | asked:
                out.append(number[0])
    return list(dict.fromkeys(out))


def without(text: str, wrong: list[str]) -> str:
    """The text without the sentences and table rows that hold one of these figures."""
    bad = {_plain(w) for w in wrong}

    def holds(piece: str) -> bool:
        return bool(bad & figures(_MARK.sub(" ", piece)))

    out: list[str] = []
    for line in text.split("\n"):
        if not holds(line):
            out.append(line)
        elif not line.lstrip().startswith("|"):
            lead = re.match(r"^\s*(?:[-*+]|\d{1,2}[.)])\s+(?:\*\*[^*]+\*\*\s*:?\s*)?", line)
            start = lead[0] if lead else ""
            kept = [
                s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\u201c\"*\[])", line[len(start) :]) if not holds(s)
            ]
            if kept and not holds(start):
                out.append(start + " ".join(kept))
    # A table with one row or none compares nothing.
    kept_lines: list[str] = []
    for table, group in groupby(out, key=lambda x: x.lstrip().startswith("|")):
        lines = list(group)
        if not table or len(lines) >= 4:
            kept_lines += lines
    return "\n".join(kept_lines)


# Picking what to read


def _words(text: str) -> list[str]:
    return [w[:7] for w in re.findall(r"[a-z0-9]{3,}", text.lower())]


def pieces(page: Page, most: int = 900) -> list[str]:
    out: list[str] = []
    for para in re.split(r"\n\s*\n|\n(?=[A-Z#*-])", page.text):
        para = re.sub(r"\s+", " ", para).strip()
        if len(para) < 40:
            continue
        if out and len(out[-1]) + len(para) < most:
            out[-1] += " " + para
        else:
            out.append(para[: most * 2])
    return out


def fitting(pages: list[Page], about: str, room: int = _MATERIAL) -> str:
    """The passages that fit `about` best, in the order of their pages, each page under its number."""
    split = [(n, i, p) for n, page in enumerate(pages, 1) for i, p in enumerate(pieces(page))]
    seen: dict[str, int] = {}
    bags = [set(_words(p)) for _, _, p in split]
    for bag in bags:
        for w in bag:
            seen[w] = seen.get(w, 0) + 1
    want = set(_words(about))
    score = {
        (n, i): sum(math.log(1 + len(split) / seen[w]) for w in want & bag)
        + (0.8 if i == 0 else 0.0)
        + (0.6 if re.search(r"\d", p) else 0.0)
        for (n, i, p), bag in zip(split, bags, strict=True)
    }
    taken: set[tuple[int, int]] = set()
    used = 0
    for n, i, p in sorted(split, key=lambda s: -score[s[0], s[1]]):
        if used + len(p) > room:
            continue
        taken.add((n, i))
        used += len(p)
    out = []
    for n, page in enumerate(pages, 1):
        kept = [p for m, i, p in split if m == n and (n, i) in taken]
        if kept:
            out.append(f"[{n}] {page.title} ({site(page.url)})\n" + "\n".join(kept))
    return "\n\n".join(out)


class Writer:
    def __init__(self, ask: Ask, run: Run, *, now: datetime | None = None) -> None:
        self._ask, self._run = ask, run
        self.now = now or datetime.now()
        self.plan = Plan()
        self.pages: list[Page] = []
        self.events: list[Event] = []
        """The events picked for a document about recent news."""
        self.request = ""
        self.failed = 0
        """Look-ups that did not answer."""

    async def _fill[T: BaseModel](
        self, model: type[T], text: str, form: dict[str, Any], most: int = 900
    ) -> T | None:
        """A form filled in by the model; None when it cannot be read, also after a second try."""
        for _ in range(2):
            said = await self._ask(
                [{"role": "system", "content": _VOICE}, {"role": "user", "content": text}], form, most
            )
            try:
                return model.model_validate_json(said)
            except ValidationError:
                log.info("the model's form could not be read")
        return None

    # 1. What is it, and what has to be looked up

    async def understand(self, request: str, size: Size, *, facts: bool | None = None) -> Plan:
        form = _form(
            {
                "title": _TEXT,
                "kicker": _TEXT,
                "facts": {"type": "boolean"},
                "articles": _list(_TEXT, 3),
                "searches": _list(_TEXT, size.searches),
                "news": _list(_TEXT, 5),
                "days": {"type": "integer"},
            },
            ["title", "kicker", "facts", "articles", "searches", "news", "days"],
        )
        found = await self._fill(
            Plan, _PLAN.format(request=request, today=_date(self.now), searches=size.searches, news=5), form
        )
        plan = found or Plan(title=request.strip()[:80], searches=[request.strip()[:200]])
        if facts is not None:
            plan.facts = facts
        if plan.facts and not (plan.searches or plan.articles or plan.news):
            plan.searches = [request.strip()[:200]]
        plan.days = (days_in(request) or plan.days) if plan.facts and (plan.news or days_in(request)) else 0
        if plan.days:
            # An encyclopedia and the model's own guesses know nothing of this week. Dated searches do.
            plan.articles = []
            plan.news = plan.news or [plan.title or request.strip()[:80]]
            about, before = plan.news[0], self.now - timedelta(days=1)
            dated = [f"{about} news {d.day} {d:%B %Y}" for d in (self.now, before)]
            plan.searches = [*dated, f"biggest {about} news this week", *plan.searches][
                : max(3, size.searches)
            ]
        self.plan, self.request = plan, request
        return plan

    # 2. Look it up

    async def gather(self, size: Size) -> AsyncIterator[ToolStarted | ToolFinished | Stage]:
        """Searches side by side, then reads the most promising pages in full."""
        events: list[ToolStarted | ToolFinished] = []
        asked = [
            *(("read_article", {"name": n}) for n in self.plan.articles[:3]),
            *(("news_search", {"query": q}) for q in self.plan.news[:5]),
            *(("web_search", {"query": q}) for q in self.plan.searches[: size.searches]),
        ]
        listed: list[list[dict[str, str]]] = []
        news: list[list[dict[str, str]]] = []
        async for tool, _args, result in self._each(asked, events):
            for event in events:
                yield event
            events.clear()
            if result is None:
                continue
            if not result.verified:
                self.failed += 1
            elif tool == "read_article":
                source = result.detail["sources"][0]
                self._add(source["title"], source["url"], result.for_model.split("\n\n", 1)[-1])
            else:
                found = [r for r in _results(result.for_model) if not self._too_old(r["about"])]
                (news if self.plan.days and tool == "news_search" else listed).append(found)
        if not self.plan.days:
            reads, rest = self._choose(listed, size.reads)
            async for event in self._read(reads):
                yield event
            for r in rest[:8]:
                self._add(r["title"], r["url"], r["about"])
            return
        # News: the round-ups first, then the biggest events are picked, and each is looked up on its own.
        async for event in self._read(self._choose(listed, 5)[0]):
            yield event
        yield Stage("Choosing the most important events")
        await self._pick(size, [r for group in news for r in group])
        looked: list[list[dict[str, str]]] = []
        async for _tool, _args, result in self._each(
            [("news_search", {"query": e.search}) for e in self.events], events
        ):
            for event in events:
                yield event
            events.clear()
            if result is not None and result.verified:
                looked.append([r for r in _results(result.for_model) if not self._too_old(r["about"])])
        reads, rest = self._choose(looked, 2 * len(self.events) or size.reads)
        async for event in self._read(reads):
            yield event
        for r in [*rest, *(r for group in news for r in group)][:24]:
            self._add(r["title"], r["url"], r["about"])

    def _choose(
        self, listed: list[list[dict[str, str]]], most: int
    ) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
        """The first result of every search, then the second of every search, so no single search fills the list."""
        taken = {p.url for p in self.pages}
        hosts: dict[str, int] = {}
        chosen: list[dict[str, str]] = []
        for rank in range(max((len(x) for x in listed), default=0)):
            for results in listed:
                if rank < len(results):
                    r = results[rank]
                    host = site(r["url"])
                    if r["url"] in taken or any(s in host for s in _SKIP) or hosts.get(host, 0) >= 3:
                        continue
                    taken.add(r["url"])
                    hosts[host] = hosts.get(host, 0) + 1
                    chosen.append(r)
        return chosen[:most], chosen[most:]

    async def _read(self, reads: list[dict[str, str]]) -> AsyncIterator[ToolStarted | ToolFinished]:
        """Reads these pages in full. Where a page does not open, the lines from the search stay."""
        events: list[ToolStarted | ToolFinished] = []
        by_url = {r["url"]: r for r in reads}
        async for _tool, args, result in self._each([("read_page", {"url": u}) for u in by_url], events):
            for event in events:
                yield event
            events.clear()
            if result is None:
                continue
            r = by_url[args["url"]]
            text = result.for_model.split("\n\n", 1)[-1] if result.verified else ""
            title = (
                str((result.detail.get("sources") or [{}])[0].get("title") or "") if result.verified else ""
            )
            # A page that only calls itself by the name of its site says less than the headline.
            title = title if len(title) > 18 else r["title"]
            self._add(title, r["url"], (r["about"] + "\n\n" + text) if len(text) > 300 else r["about"])

    async def _pick(self, size: Size, news: list[dict[str, str]]) -> None:
        heads = "\n".join(f"- {r['about'][:260]}" for r in news)[:9_000]
        round_ups = fitting(self.pages, "announced launches deal ruling released breach billion", 9_000)
        form = _form(
            {
                "title": _TEXT,
                "events": _list(
                    _form({"title": _TEXT, "why": _TEXT, "search": _TEXT}, ["title", "why", "search"]),
                    size.parts + 1,
                ),
            },
            ["title", "events"],
        )
        first = _date(self.now - timedelta(days=self.plan.days))
        text = _PICK.format(
            request=self.request,
            today=_date(self.now),
            first=first,
            heads=heads,
            round_ups=round_ups,
            parts=size.parts,
        )
        found = await self._fill(Picked, text, form, 1_600)
        if found is None or not found.events:
            return
        seen: set[str] = set()
        for e in found.events:
            if e.title.strip().lower() not in seen:
                seen.add(e.title.strip().lower())
                self.events.append(e)
        self.plan.title = found.title or self.plan.title

    def _too_old(self, about: str) -> bool:
        """A result that says it is older than the days asked for. One without a date stays."""
        if not self.plan.days:
            return False
        if m := re.search(r"\b(\d+)\s+days?\s+ago\b", about):
            return int(m[1]) > self.plan.days + 1
        if re.search(r"\b\d+\s+(?:weeks?|months?|years?)\s+ago\b", about):
            return not re.search(r"\b1\s+week\s+ago\b", about) or self.plan.days < 7
        for pattern, form in (
            (r"\b20\d\d-\d\d-\d\d\b", "%Y-%m-%d"),
            (r"\b[A-Z][a-z]{2} \d{1,2}, 20\d\d\b", "%b %d, %Y"),
        ):
            if m := re.search(pattern, about[:400]):
                try:
                    return (self.now - datetime.strptime(m[0], form)).days > self.plan.days + 1
                except ValueError:
                    return False
        return False

    async def _each(
        self, calls: list[tuple[str, dict[str, Any]]], events: list[ToolStarted | ToolFinished]
    ) -> AsyncIterator[tuple[str, dict[str, Any], Any]]:
        """Runs the calls together and hands each back as soon as it is done, with the steps to show put in `events`."""
        few, some = asyncio.Semaphore(2), asyncio.Semaphore(4)
        ids = {id(args): uuid4().hex for _, args in calls}
        events += [started(ids[id(args)], tool, args) for tool, args in calls]
        if events:
            yield "", {}, None

        async def named(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any], Any]:
            # Search engines refuse a burst.
            async with few if tool == "web_search" else some:
                return tool, args, await asyncio.to_thread(self._run, tool, args)

        for done in asyncio.as_completed([named(t, a) for t, a in calls]):
            tool, args, result = await done
            events.append(finished(ids[id(args)], tool, result))
            yield tool, args, result

    def _add(self, title: str, url: str, text: str) -> None:
        if text.strip() and not any(p.url == url for p in self.pages):
            self.pages.append(Page(clean(title)[:160], url, text.strip()))

    # Between two steps of a task

    def keep(self, workspace: Path, key: str) -> None:
        """What was planned and found, for the step that writes."""
        folder = workspace / ".stories"
        folder.mkdir(parents=True, exist_ok=True)
        found = {
            "plan": self.plan.model_dump(),
            "pages": [asdict(p) for p in self.pages],
            "events": [e.model_dump() for e in self.events],
        }
        (folder / f"{key}-found.json").write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")

    def take_up(self, workspace: Path, key: str) -> bool:
        try:
            found = json.loads((workspace / ".stories" / f"{key}-found.json").read_text("utf-8"))
            self.plan, self.pages = Plan.model_validate(found["plan"]), [Page(**p) for p in found["pages"]]
            self.events = [Event.model_validate(e) for e in found["events"]]
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return True

    # 3. Write it

    async def write(
        self, request: str, size: Size, *, sources: bool = True
    ) -> AsyncIterator[Stage | Written]:
        """Says what it is doing, then gives the finished text. `sources` false: from the model's own knowledge."""
        yield Stage("Planning the parts")
        outline = await self._outline(request, size)
        out = Written(
            request,
            clean(outline.title) or clean(self.plan.title) or "Report",
            clean(self.plan.kicker),
            pages=self.pages,
            facts=self.plan.facts,
            tight=size.exact,
        )
        known = figures(" ".join(f"{p.title} {p.text}" for p in self.pages) + " " + request) | {
            str(self.now.year),
            str(self.now.day),
        }
        titles = "; ".join(p.title for p in outline.parts)
        for n, part in enumerate(outline.parts, 1):
            yield Stage(
                f"Writing part {n} of {len(outline.parts)}: {part.title}"
                if len(outline.parts) > 1
                else "Writing it"
            )
            text = await self.part(request, out, part, titles, size.words, known, sources=sources)
            if text:
                out.parts.append(Item(clean(part.title), text))
        if out.parts and (out.facts or len(out.parts) > 1):
            yield Stage("Checking it and setting the cover")
            await self.face(out)
        yield out

    async def _outline(self, request: str, size: Size) -> Outline:
        form = _form(
            {
                "title": _TEXT,
                "parts": _list(
                    _form(
                        {"title": _TEXT, "about": _TEXT, "form": {"type": "string", "enum": list(_FORMS)}},
                        ["title", "about", "form"],
                    ),
                    size.parts if size.exact else size.parts + 1,
                    size.parts if size.exact else 0,
                ),
            },
            ["title", "parts"],
        )
        if self.events:
            # The events are chosen and looked up already. The biggest gets paragraphs, the ones after it vary.
            forms: tuple[Literal["prose", "points"], ...] = ("prose", "points", "prose")
            return Outline(
                title=self.plan.title,
                parts=[
                    Part(title=e.title, about=f"{e.why} ({e.search})", form=forms[n % 3])
                    for n, e in enumerate(self.events)
                ],
            )
        if self.pages:
            about = " ".join([request, self.plan.title, *self.plan.searches, *self.plan.news])
            text = _OUTLINE.format(
                request=request,
                today=_date(self.now),
                material=fitting(self.pages, about),
                parts=size.parts,
                recent=_RECENT.format(
                    first=_date(self.now - timedelta(days=self.plan.days)), last=_date(self.now)
                )
                if self.plan.days
                else "",
            )
        else:
            text = _PLAIN_OUTLINE.format(request=request, parts=size.parts)
        found = await self._fill(Outline, text, form, 1_600)
        if found is None or not found.parts:
            found = Outline(
                title=self.plan.title, parts=[Part(title=self.plan.title or "Overview", about=request[:500])]
            )
        seen: set[str] = set()
        parts = []
        for p in found.parts:
            key = p.title.strip().lower()
            if (
                key
                and key not in seen
                and not re.fullmatch(r"(sources?|references?|introduction|conclusions?)", key)
            ):
                seen.add(key)
                parts.append(p)
        found.parts = (parts or found.parts)[: size.parts if size.exact else None]
        return found

    async def part(
        self,
        request: str,
        doc: Written,
        part: Part,
        titles: str,
        words: int,
        known: set[str],
        *,
        sources: bool = True,
        now_text: str = "",
    ) -> str:
        """One part, with every figure checked. `now_text` is the part as it stands, when it is being changed."""
        before = "; ".join(f"{i.title} ({bare(i.text)[:150]})" for i in doc.parts if i.title != part.title)
        rules = _FROM_PAGES if self.pages else _FROM_OWNER if not self.plan.facts or sources else _FROM_MEMORY
        material = (
            f"\nThe material, each source under its number:\n\n{fitting(self.pages, f'{part.title} {part.about} {doc.title}')}\n"
            if self.pages
            else ""
        )
        if self.events:
            rules += _LATELY.format(first=_date(self.now - timedelta(days=self.plan.days)))
        text = _PART.format(
            request=request, title=doc.title, parts=titles, today=_date(self.now), material=material, part=part.title, about=part.about or part.title,
            form=_FORMS[part.form] + (_ONE_SLIDE if doc.tight else ""), words=words, rules=rules, before=f"\nAlready said elsewhere, so do not repeat it: {before[:1500]}" if before else "",
        )  # fmt: skip
        if now_text:
            text += f"\nThe part as it stands now:\n\n{now_text}"
        ask: list[Message] = [{"role": "system", "content": _VOICE}, {"role": "user", "content": text}]
        said = tidy(await self._ask(ask, None, words * 5 + 400), part.title)
        if not self.pages:
            return said
        wrong = unsupported(said, known) + misplaced(said, self.pages, request)
        if wrong:
            log.info("%d figures are not in their sources; asking again", len(wrong))
            mend = _MEND.format(text=said, wrong=", ".join(wrong[:20]))
            ask += [{"role": "assistant", "content": said}, {"role": "user", "content": mend}]
            again = tidy(await self._ask(ask, None, words * 5 + 400), part.title)
            said = again if len(again) > len(said) * 0.4 else said
            if wrong := unsupported(said, known) + misplaced(said, self.pages, request):
                said = without(said, wrong)
        return said.strip()

    # Changing it, or starting from a text that exists

    async def revise(self, doc: Written, wish: str) -> AsyncIterator[ToolStarted | ToolFinished | Stage]:
        """Changes only the parts the wish is about. The rest stays word for word."""
        yield Stage("Working out what has to change")
        self.pages, self.plan = doc.pages, Plan(title=doc.title, facts=doc.facts)
        listed = "\n".join(f"- {i.title}: {bare(bare_marks(i.text))[:220]}" for i in doc.parts)
        change = _form(
            {
                "part": _TEXT,
                "action": {"type": "string", "enum": ["rewrite", "remove", "add"]},
                "what": _TEXT,
                "form": {"type": "string", "enum": list(_FORMS)},
            },
            ["part", "action", "what", "form"],
        )
        form = _form(
            {"title": _TEXT, "changes": _list(change, len(doc.parts) + 3), "searches": _list(_TEXT, 2)},
            ["title", "changes", "searches"],
        )
        found = await self._fill(
            Changes, _CHANGE.format(title=doc.title, parts=listed, wish=wish), form, 1_600
        )
        if found is None:
            return
        if found.searches and doc.facts:
            self.plan.searches = found.searches[:2]
            async for event in self.gather(Size(0, 0, 3, 2)):
                yield event
        doc.title = clean(found.title) or doc.title
        known = figures(
            " ".join(f"{p.title} {p.text}" for p in self.pages) + " " + wish + " " + doc.request
        ) | {str(self.now.year), str(self.now.day)}
        shorter = bool(re.search(r"\b(short(er|en)?|brief(er)?|less|cut|trim|condense)\b", wish, re.I))
        longer = bool(re.search(r"\b(long(er)?|more detail(ed|s)?|expand|extend|deeper)\b", wish, re.I))
        for change_of in found.changes:
            at = next(
                (
                    n
                    for n, i in enumerate(doc.parts)
                    if i.title.strip().lower() == change_of.part.strip().lower()
                ),
                None,
            )
            if change_of.action == "remove":
                if at is not None and len(doc.parts) > 1:
                    doc.parts.pop(at)
                continue
            now_text = doc.parts[at].text if at is not None else ""
            words = (
                max(50, round(len(now_text.split()) * (0.55 if shorter else 1.6 if longer else 1)))
                if now_text
                else 150
            )
            yield Stage(f"{'Changing' if now_text else 'Writing'}: {change_of.part}")
            part = Part(title=change_of.part, about=f"{change_of.what} ({wish})", form=change_of.form)
            text = await self.part(
                doc.request,
                doc,
                part,
                "; ".join(i.title for i in doc.parts),
                min(words, 420),
                known,
                now_text=now_text,
            )
            if not text:
                continue
            made = Item(clean(change_of.part), text)
            if at is not None:
                doc.parts[at] = made
            else:
                doc.parts.append(made)
        doc.stats, doc.subtitle = [], ""
        await self.face(doc)

    async def from_answer(self, request: str, answer: str) -> Written:
        """An answer given in chat, as a document. Its words stay as they are."""
        found = await self._fill(
            Name,
            _NAME.format(text=answer[:9_000]),
            _form({"title": _TEXT, "kicker": _TEXT}, ["title", "kicker"]),
            200,
        )
        parts: list[Item] = []
        title, lines = "", list[str]()
        for line in [*answer.split("\n"), "## "]:
            if m := re.match(r"^#{1,3}(?:\s+(.*))?$", line):
                if "\n".join(lines).strip():
                    parts.append(Item(clean(title) or "Overview", "\n".join(lines).strip()))
                title, lines = m[1] or "", []
            else:
                lines.append(line)
        doc = Written(
            request,
            clean(found.title if found else "") or "From our conversation",
            clean(found.kicker if found else ""),
            parts=parts,
            facts=False,
        )
        await self.face(doc)
        return doc

    # 4. The cover

    async def face(self, doc: Written) -> None:
        body = "\n\n".join(f"{i.title}\n{bare_marks(i.text)}" for i in doc.parts)
        if len(body) < 700:
            return
        form = _form(
            {
                "subtitle": _TEXT,
                "figures": _list(_form({"figure": _TEXT, "meaning": _TEXT}, ["figure", "meaning"]), 4),
            },
            ["subtitle", "figures"],
        )
        found = await self._fill(Face, _FACE.format(title=doc.title, body=body[:16_000]), form)
        if found is None:
            return
        known = figures(body)
        if not unsupported(found.subtitle, known):
            doc.subtitle = clean(found.subtitle)
        doc.stats = good_figures(found.figures, body)


def days_in(text: str) -> int:
    """How far back "the last 5 days", "this week" or "today" goes. 0 when the words do not say."""
    number = r"(\d{1,3}|two|three|four|five|six|seven|ten)"
    if m := re.search(rf"\b(?:last|past|previous)\s+{number}\s+(day|week|month)s?\b", text, re.I):
        words = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}
        count = words.get(m[1].lower()) or int(m[1])
        return min(400, count * {"day": 1, "week": 7, "month": 30}[m[2].lower()])
    for pattern, days in (
        (r"\b(today|tonight|this morning)('s)?\b", 1),
        (r"\byesterday('s)?\b", 2),
        (r"\b(this|last|past) week('s)?\b|\bweekly\b|\b(latest|recent|breaking) (\w+ ){0,3}news\b", 7),
        (r"\b(this|last|past) month('s)?\b", 31),
    ):
        if re.search(pattern, text, re.I):
            return days
    return 0


def _results(listing: str) -> list[dict[str, str]]:
    """The results of a search as VOID's tools list them: title, date, address, a few lines."""
    out = []
    for piece in re.split(r"\n\n(?=\[\d+\] )", listing):
        m = re.match(r"\[\d+\] (.+?)\n(?:(.*?)\n)?(https?://\S+)\n?(.*)", piece, re.S)
        if m:
            when = f" ({m[2].strip()})" if m[2] else ""
            out.append({"title": m[1].strip(), "url": m[3], "about": f"{m[1].strip()}{when}. {m[4].strip()}"})
    return out


def good_figures(found: list[Figure], body: str) -> list[Item]:
    """Only figures that stand in the text, word for word."""
    flat, out = re.sub(r"[,\s\u00a0]", "", body).lower(), list[Item]()
    for f in found:
        figure, meaning = clean(f.figure).strip(" .:"), clean(f.meaning).strip(" .")
        stands = re.sub(r"[,\s\u00a0]", "", figure).lower() in flat or not unsupported(figure, figures(body))
        if (
            re.search(r"\d", figure)
            and len(figure) <= 18
            and meaning
            and stands
            and not any(i.title == figure for i in out)
        ):
            out.append(Item(figure, meaning[:1].lower() + meaning[1:] if meaning[1:2].islower() else meaning))
    return out[:4] if len(out) >= 2 else []


def tidy(said: str, title: str) -> str:
    """The part itself: no thoughts, no heading of its own, no "Here is the section"."""
    said = re.sub(r"<think>.*?</think>", "", said, flags=re.S).strip()
    if m := re.fullmatch(r"```(?:markdown|md)?\n(.*?)\n?```", said, re.S):
        said = m[1].strip()
    lines = said.split("\n")
    while lines and (
        not lines[0].strip()
        or re.match(r"^\s*(sure|certainly|here (is|are)|of course)\b.*[:.]\s*$", lines[0], re.I)
    ):
        lines.pop(0)
    first = re.sub(r"[#*:\s]+", " ", lines[0]).strip().lower() if lines else ""
    if lines and (lines[0].startswith("#") or first == title.strip().lower()):
        lines.pop(0)
    said = "\n".join(re.sub(r"^#{1,6}\s+", "### ", x) for x in lines).strip()
    # A model that is cut off leaves half a sentence. The last whole one is the end.
    if (
        said
        and re.search(r"\w$", said)
        and not said.split("\n")[-1].lstrip().startswith(("|", "-", "*"))
        and re.search(r"[.!?]\s", said)
    ):
        said = said[: max(said.rfind(". "), said.rfind("? "), said.rfind("! "), said.rfind(".\n")) + 1]
    return clean_lines(said)


def clean_lines(text: str) -> str:
    return "\n".join(
        clean(x) if x.strip() and not x.startswith(("  ", "\t")) else x.rstrip() for x in text.split("\n")
    )


def bare_marks(text: str) -> str:
    return _MARK.sub("", text)


def cited(doc: Written) -> tuple[str, list[Item]]:
    """The whole text as Markdown with numbered links, and the sources in the order they are first used."""
    order: list[int] = []

    def mark(m: re.Match[str]) -> str:
        out = []
        numbers = [int(x) for x in re.findall(r"\d+", m[1])]
        for n in numbers:
            if 1 <= n <= len(doc.pages):
                if n not in order:
                    order.append(n)
                out.append(f"[{order.index(n) + 1}]({doc.pages[n - 1].url})")
        if out:
            return " " + " ".join(dict.fromkeys(out))
        return "" if doc.pages else m[0]

    allowed = {p.url for p in doc.pages}
    text = []
    for part in doc.parts:
        # An address the model wrote itself may lead nowhere.
        body = re.sub(
            r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", lambda m: m[0] if m[2] in allowed else m[1], part.text
        )
        body = re.sub(
            r"(?<!\()https?://[^\s)\]>]+", lambda m: m[0] if m[0].rstrip(".,;") in allowed else "", body
        )
        text.append(f"## {part.title}\n\n{_MARK.sub(mark, body) if doc.pages else body}")
    return "\n\n".join(text), [Item(doc.pages[n - 1].title, doc.pages[n - 1].url) for n in order]


def story_of(doc: Written) -> Story:
    body, used = cited(doc)
    single = len(doc.parts) == 1
    story = from_markdown(
        doc.title, re.sub(r"^## .*\n+", "", body) if single else body, subject=f"{doc.request} {doc.title}"
    )
    story.title = doc.title
    asked_for = re.search(
        r"\b(outlines?|presentations?|slides?|decks?|documents?|ppt|pdf|requests?|files?)\b", doc.kicker, re.I
    )
    story.kicker, story.look = "" if asked_for else doc.kicker, doc.look
    if doc.subtitle:
        story.subtitle = doc.subtitle
    elif single and story.subtitle:
        # A letter has no subtitle: its first paragraph belongs to the text.
        from void.studio.story import Block, Section

        first = Block("text", text=story.subtitle)
        if story.sections:
            story.sections[0].blocks.insert(0, first)
        else:
            story.sections = [Section("Overview", "", [first])]
        story.subtitle = ""
    story.stats = tuple(doc.stats)
    story.sources, story.tight = used, doc.tight
    return story
