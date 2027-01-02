"""What a document says, apart from how it looks.

Every format is made from the same story, so the slides, the page and the Word file tell the same thing. A story comes
from Markdown, which any model can write. Figures are taken from that text and never added.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

Kind = Literal[
    "text",
    "heading",
    "bullets",
    "steps",
    "cards",
    "stats",
    "chart",
    "table",
    "quote",
    "callout",
    "timeline",
    "code",
]


@dataclass(frozen=True)
class Item:
    """A card, a step, a point on a timeline, or one big figure: `title` is what stands out."""

    title: str
    text: str = ""


@dataclass(frozen=True)
class Series:
    name: str
    values: tuple[float, ...]


@dataclass(frozen=True)
class Chart:
    kind: Literal["bar", "line", "donut"]
    title: str
    labels: tuple[str, ...]
    series: tuple[Series, ...]
    unit: str = ""


@dataclass(frozen=True)
class Block:
    kind: Kind
    text: str = ""
    title: str = ""
    items: tuple[Item, ...] = ()
    head: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    chart: Chart | None = None


@dataclass
class Section:
    title: str
    lead: str = ""
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Story:
    title: str
    kicker: str = ""
    subtitle: str = ""
    stats: tuple[Item, ...] = ()
    sections: list[Section] = field(default_factory=list)
    sources: list[Item] = field(default_factory=list)
    """`title` is the page's name, `text` its address."""
    look: str = ""
    subject: str = ""
    """The owner's own words, which choose the look and the picture."""
    tight: bool = False
    """One slide for each section and no others but the cover: the owner said how many slides."""

    @property
    def words(self) -> int:
        return len(re.findall(r"\w+", self.plain()))

    def plain(self) -> str:
        out = [self.title, self.subtitle]
        for s in self.sections:
            out += [s.title, s.lead]
            for b in s.blocks:
                out += [b.title, b.text, *(f"{i.title} {i.text}" for i in b.items), *b.head]
                out += [" ".join(r) for r in b.rows]
        return "\n".join(x for x in out if x)


_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_BULLET = re.compile(r"^(\s*)[-*+\u2022]\s+(.+)$")
_NUMBER = re.compile(r"^(\s*)\d{1,3}[.)]\s+(.+)$")
_RULE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_DIVIDER = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_LEAD_IN = re.compile(r"^(?:\*\*|__)(.{2,80}?)(?:\*\*|__)\s*[:\u2013\u2014-]?\s*(.*)$")
_COLON = re.compile(r"^([^:.!?]{3,60}):\s+(.{8,})$")
_MONTHS = "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
_WHEN = re.compile(
    rf"^\W{{0,4}}((?:(?:\d{{1,2}}\s+)?(?:{_MONTHS})\.?(?:\s+\d{{1,2}},?)?\s+)?(?:1[5-9]|20)\d\d(?:s|\s*[\u2013-]\s*(?:1[5-9]|20)?\d\d)?"
    rf"|(?:\d{{1,2}}\s+)?(?:{_MONTHS})\.?\s+\d{{1,2}}(?!\d))\W{{0,4}}\s*[:\u2013\u2014-]\s*(.+)$",
    re.I,
)
_LINK = re.compile(
    r"\[([^\]\n]{1,300})\]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)|(https?://[^\s<>\"\]]+)"
)
_SOURCES = re.compile(
    r"^(sources?|references?|links?|citations?|bibliography|further reading)( used| cited)?$", re.I
)
_EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff\ufe0f\u200d\U000e0000-\U000e007f]+\\s?")
_FIGURE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_SCALE = {
    "thousand": 1e3,
    "k": 1e3,
    "million": 1e6,
    "mn": 1e6,
    "m": 1e6,
    "billion": 1e9,
    "bn": 1e9,
    "b": 1e9,
    "trillion": 1e12,
    "tn": 1e12,
    "t": 1e12,
}
_REST = re.compile(
    r"^\s*(?:(thousand|million|billion|trillion|bn|mn|tn|[kmbt])\b\.?)?\s*(%|[A-Za-z/\u00b0\u00b2\u00b3]{1,8})?\s*$",
    re.I,
)
_IN_HEAD = re.compile(
    r"\(\s*(?:in\s+)?([$\u20ac\u00a3\u20b9\u00a5]|USD|INR|EUR|GBP)?\s*(thousand|million|billion|trillion|bn|mn|tn)?\s*([^()]{0,24}?)\s*\)\s*$",
    re.I,
)


def clean(text: str) -> str:
    """Without emoji and with even spacing. A finished document does without them."""
    return re.sub(r"[ \t]{2,}", " ", _EMOJI.sub("", text)).strip()


_CITED = re.compile(r"\s*\[(\d{1,3})\]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)")


def bare(text: str) -> str:
    """Words only: no emphasis marks, a link is its label, and a numbered citation is left out."""
    text = _CITED.sub("", text)
    text = _LINK.sub(lambda m: m[1] or "", text)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m[1] or m[2], text)
    text = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"\s*(\(\s*\)|\[\s*\])", "", text)).strip(" ,;")


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    url: str = ""


_SPAN = re.compile(
    r"\[([^\]\n]{1,300})\]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)|(https?://[^\s<>\"\]]+)"
    r"|\*\*(.+?)\*\*|`([^`]+)`|(?<![\w*])\*([^*\s](?:[^*]*[^*\s])?)\*(?![\w*])|(?<!\w)_([^_\s](?:[^_]*[^_\s])?)_(?!\w)"
)


def runs(text: str) -> list[Run]:
    """The sentence in pieces that look the same, for every format to set in its own way."""
    out: list[Run] = []
    at = 0
    for m in _SPAN.finditer(text):
        if m.start() > at:
            out.append(Run(text[at : m.start()]))
        at = m.end()
        if m[2]:
            out.append(Run(bare(m[1]), url=m[2]))
        elif m[3]:
            address = m[3].rstrip(".,;:!?*_')")
            at = m.start() + len(address)
            out.append(Run(re.sub(r"^www\.", "", address.split("/")[2]), url=address))
        elif m[4]:
            out += [Run(r.text, True, r.italic, r.code, r.url) for r in runs(m[4])]
        elif m[5]:
            out.append(Run(m[5], code=True))
        else:
            out.append(Run(m[6] or m[7], italic=True))
    if at < len(text):
        out.append(Run(text[at:]))
    return out


def links(text: str) -> list[Item]:
    out = []
    for m in _LINK.finditer(text):
        url = m[2] or m[3].rstrip(".,;:!?*_'")
        if not m[2] and url.endswith(")") and url.count("(") < url.count(")"):
            url = url[:-1]
        label = "" if (m[1] or "").isdigit() else m[1]
        out.append(Item(label or re.sub(r"^www\.", "", url.split("/")[2]), url))
    return out


def _cells(line: str) -> tuple[str, ...]:
    return tuple(clean(c) for c in line.strip().strip("|").split("|"))


def number(cell: str) -> tuple[float, str] | None:
    """ "$1.2 billion" is 1.2e9 in "$"; "34%" is 34 in "%". None for anything that is not one figure."""
    text = bare(cell).replace("\u2212", "-").strip().lstrip("~\u2248<>")
    sign = re.match(r"^([$\u20ac\u00a3\u20b9\u00a5])\s*", text)
    text = text[sign.end() :] if sign else text
    m = _FIGURE.match(text)
    if not m:
        return None
    rest = _REST.match(text[m.end() :])
    if not rest:
        return None
    word, unit = (rest[1] or "").lower(), rest[2] or ""
    if word in {"m", "b", "t", "k"} and not sign and rest[1] != rest[1].upper():
        word, unit = "", rest[1]
    return float(m[0].replace(",", "")) * _SCALE.get(word, 1.0), (sign[1] if sign else unit)


def _head_unit(head: str) -> tuple[str, float]:
    """ "Revenue ($ billion)" is in "$", times 1e9. A longer note, such as "per person", stays in the heading only."""
    m = _IN_HEAD.search(head)
    if not m:
        return ("%", 1.0) if head.rstrip().endswith("%") else ("", 1.0)
    sign = {"usd": "$", "inr": "\u20b9", "eur": "\u20ac", "gbp": "\u00a3"}.get(
        (m[1] or "").lower(), m[1] or ""
    )
    rest = m[3].strip()
    short = (
        rest
        if re.fullmatch(r"%|[A-Za-z/\u00b0\u00b2\u00b3]{1,8}", rest) and not re.search(r"\d", rest)
        else ""
    )
    return sign or short, _SCALE.get((m[2] or "").lower(), 1.0)


_MIXED = re.compile(
    r"\b(metrics?|statistics?|indicators?|details?|facts?|aspects?|features?|measures?|parameters?|specifications?|criteri(?:on|a))\b",
    re.I,
)
_ANY_VALUE = re.compile(r"values?|figures?|amounts?|numbers?|data|details?|totals?", re.I)


def chart_of(head: tuple[str, ...], rows: tuple[tuple[str, ...], ...], title: str) -> Chart | None:
    """A chart for a table that holds comparable figures; None when it would mislead."""
    if not 2 <= len(rows) <= 14 or len(head) < 2 or _MIXED.search(bare(head[0])):
        return None
    in_labels = [re.findall(r"\(([^)\d]{1,12})\)", bare(r[0])) for r in rows]
    if (
        any(in_labels)
        and len({tuple(u) for u in in_labels}) > 1
        and _ANY_VALUE.fullmatch(bare(head[1]).strip())
    ):
        # Every row counts something else: an area beside a share beside a year.
        return None
    columns: list[tuple[str, list[float], str]] = []
    for c in range(1, len(head)):
        found = [number(r[c]) if c < len(r) else None for r in rows]
        if any(f is None for f in found):
            continue
        units = {f[1] for f in found if f}
        if len(units) == 1:
            unit, times = _head_unit(bare(head[c]))
            columns.append((bare(head[c]), [f[0] * times for f in found if f], units.pop() or unit))
    if not columns:
        return None
    unit = columns[0][2]
    same = [c for c in columns if c[2] == unit][:3]
    # Columns of a very different size would flatten the smaller one to nothing.
    biggest = max(abs(v) for v in same[0][1]) or 1.0
    same = [c for c in same if biggest / 12 <= (max(abs(v) for v in c[1]) or 1.0) <= biggest * 12]
    labels = tuple(bare(r[0])[:34] for r in rows)
    years = [
        re.fullmatch(r"(?:FY\s?)?(?:1[89]|20)\d\d(?:[-/\u2013]\d\d)?(?:\s?[A-Z]?\d?)?", x) for x in labels
    ]
    if len({*labels}) != len(labels) or all(1800 <= v <= 2100 and float(v).is_integer() for v in same[0][1]):
        return None
    kind: Literal["bar", "line", "donut"] = "bar"
    if all(years) and len(rows) >= 3:
        kind = "line"
    elif unit == "%" and len(same) == 1 and len(rows) <= 3 and 97 <= sum(same[0][1]) <= 103:
        kind = "donut"
    names = [Series(name or "Value", tuple(values)) for name, values, _ in same]
    return Chart(kind, title or " and ".join(s.name for s in names), labels, tuple(names), unit)


def _list_block(items: list[str], numbered: bool) -> Block:
    whens = [_WHEN.match(bare(i)) for i in items]
    if len(items) >= 3 and all(whens):
        return Block("timeline", items=in_order(tuple(Item(m[1].strip(), m[2].strip()) for m in whens if m)))
    pairs = [_LEAD_IN.match(i) or _COLON.match(i) for i in items]
    if len(items) >= 2 and all(p and p[2].strip() for p in pairs):
        made = tuple(Item(bare(p[1]).rstrip(":"), p[2].strip()) for p in pairs if p)
        return Block("steps" if numbered else "cards" if len(items) <= 8 else "bullets", items=made)
    return Block("steps" if numbered else "bullets", items=tuple(Item("", i) for i in items))


def _starts(line: str) -> bool:
    return bool(
        _HEADING.match(line)
        or _BULLET.match(line)
        or _NUMBER.match(line)
        or line.lstrip().startswith((">", "```", "|"))
    )


def _blocks(lines: list[str], where: str) -> list[Block]:
    out: list[Block] = []
    title = where
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or _RULE.match(line):
            i += 1
        elif line.lstrip().startswith("```"):
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            out.append(Block("code", text="\n".join(code)))
        elif m := _HEADING.match(line):
            title = bare(clean(m[2]))
            out.append(Block("heading", text=title))
            i += 1
        elif "|" in line and i + 1 < len(lines) and "|" in lines[i + 1] and _DIVIDER.match(lines[i + 1]):
            head = _cells(line)
            rows: list[tuple[str, ...]] = []
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append((_cells(lines[i]) + ("",) * len(head))[: len(head)])
                i += 1
            if rows:
                own = title if title != where else ""
                out.append(Block("table", title=own, head=head, rows=tuple(rows)))
                if made := chart_of(head, tuple(rows), own):
                    out.append(Block("chart", chart=made))
        elif line.lstrip().startswith(">"):
            quote: list[str] = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i].lstrip()[1:].strip())
                i += 1
            said = clean(" ".join(quote))
            by = re.search(r"\s*(?:\u2014|\u2013|--)\s*([^\u2014\u2013]{2,80})$", said)
            words = said[: by.start()] if by else said
            if _LEAD_IN.match(said) and not by and (m := _LEAD_IN.match(said)):
                out.append(Block("callout", title=bare(m[1]).rstrip(":"), text=m[2]))
            else:
                out.append(
                    Block("quote", text=words.strip(' "\u201c\u201d'), title=bare(by[1]) if by else "")
                )
        elif _BULLET.match(line) or _NUMBER.match(line):
            pattern = _BULLET if _BULLET.match(line) else _NUMBER
            items: list[str] = []
            while i < len(lines) and (
                found := pattern.match(lines[i]) or (items and _BULLET.match(lines[i]))
            ):
                said = clean(found[2])
                # A point under a point carries on its sentence.
                if items and len(found[1]) >= 2 and not _NUMBER.match(lines[i]):
                    items[-1] += ("; " if ":" in items[-1] else ": ") + said
                else:
                    items.append(said)
                i += 1
                if (
                    i < len(lines)
                    and not lines[i].strip()
                    and i + 1 < len(lines)
                    and pattern.match(lines[i + 1])
                ):
                    i += 1
            out.append(_list_block([x for x in items if x], pattern is _NUMBER))
        else:
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not _starts(lines[i]):
                para.append(lines[i].strip())
                i += 1
            text = clean(" ".join(para))
            if (m := _LEAD_IN.match(text)) and not m[2] and len(m[1]) < 80:
                title = bare(m[1]).rstrip(":")
                out.append(Block("heading", text=title))
            elif text:
                out.append(Block("text", text=text))
    return out


def from_markdown(title: str, body: str, *, subject: str = "") -> Story:
    text = body.replace("\x00", "").replace("\r\n", "\n").strip()
    lines = text.split("\n")
    heading = bare(clean(title)) or "Untitled"
    first = _HEADING.match(lines[0]) if lines else None
    if first and len(first[1]) == 1:
        # The text brought its own title. It is shown once.
        heading, lines = bare(clean(first[2])), lines[1:]
    levels = [len(m[1]) for line in lines if (m := _HEADING.match(line))]
    top = min(levels, default=2)
    chunks: list[tuple[str, list[str]]] = [("", [])]
    fenced = False
    for line in lines:
        fenced ^= line.lstrip().startswith("```")
        m = _HEADING.match(line)
        if m and not fenced and len(m[1]) == top:
            chunks.append((bare(clean(re.sub(r"^\d{1,2}[.)]\s+", "", m[2]))), []))
        else:
            chunks[-1][1].append(line)
    story = Story(heading, subject=subject or title)
    seen: dict[str, str] = {}
    for name, part in chunks:
        for link in links("\n".join(part)):
            if link.text not in seen or seen[link.text] == re.sub(r"^www\.", "", link.text.split("/")[2]):
                seen[link.text] = bare(link.title) or link.text
        if _SOURCES.match(name.strip(" :")):
            continue
        blocks = _blocks(part, name or heading)
        # A heading with nothing under it says nothing.
        blocks = [
            b
            for n, b in enumerate(blocks)
            if b.kind != "heading" or (n + 1 < len(blocks) and blocks[n + 1].kind != "heading")
        ]
        if not blocks:
            continue
        if not name:
            if blocks[0].kind == "text":
                story.subtitle = blocks.pop(0).text
            if not blocks:
                continue
            name = "Overview"
        lead = (
            blocks.pop(0).text
            if blocks[0].kind == "text" and len(blocks) > 1 and len(blocks[0].text) < 420
            else ""
        )
        story.sections.append(Section(name, lead, blocks))
    story.sources = [Item(label, url) for url, label in seen.items()]
    return story


_CLAUSE = re.compile(r", |(?= (?:while|which|because|with|for|through|by|after|before|and) )")
_MONTH_NAMES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def when(text: str) -> tuple[int, int, int] | None:
    """The date a timeline entry begins with, as year, month and day, with 0 for what it leaves open."""
    year = re.search(r"\b(1\d{3}|20\d\d)\b", text)
    if year is None:
        return None
    month = next((n for n, m in enumerate(_MONTH_NAMES, 1) if re.search(rf"\b{m}[a-z]*\b", text, re.I)), 0)
    if not month and (quarter := re.search(r"\bQ([1-4])\b", text)):
        month = int(quarter[1]) * 3 - 2
    day = re.search(r"\b([12]?\d|3[01])\b(?!\d)", text.replace(year[0], " ")) if month else None
    return int(year[0]), month, int(day[1]) if day else 0


def in_order(items: tuple[Item, ...]) -> tuple[Item, ...]:
    """Timeline entries from old to new. They stay as they are when one of them has no year."""
    dated = [(when(i.title), i) for i in items]
    if any(d is None for d, _ in dated):
        return items
    return tuple(i for _, i in sorted(dated, key=lambda x: x[0] or (0, 0, 0)))


def shorter(text: str, most: int) -> str:
    """At most `most` characters, cut after a whole sentence, or a whole word."""
    text = bare(text)
    if len(text) <= most:
        return text
    cut = text[:most]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("; "))
    if stop > most * 0.35:
        return cut[: stop + 1].rstrip(";")
    # No whole sentence fits: leave out the end of a long one where it still reads as one.
    ends = [m.start() for m in _CLAUSE.finditer(cut) if m.start() > most * 0.45]
    if ends and "between " not in cut[: ends[-1]] and cut.count("(") == cut.count(")"):
        return cut[: ends[-1]].rstrip(" ,;:") + "."
    return cut[: cut.rfind(" ")].rstrip(" ,;:\u2013\u2014-") + "\u2026"
