"""A story as slides: real PowerPoint titles, tables and charts, so everything can still be edited."""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise
from typing import Any

from void.studio import charts
from void.studio.art import Picture, cover, png
from void.studio.letters import fit, width, wrap
from void.studio.look import Look, choose, contrast, mix, turn
from void.studio.page import site
from void.studio.story import Block, Chart, Item, Section, Story, bare, number, runs, shorter

W, H, EDGE = 960.0, 540.0, 54.0
"""Everything here is in points; a wide slide is 960 by 540."""
_SIGNS = "$\u20ac\u00a3\u20b9\u00a5"


@dataclass
class Frame:
    """One slide: its heading, a few words, and one thing to look at."""

    title: str
    prose: list[str] = field(default_factory=list)
    block: Block | None = None
    note: Block | None = None
    part: int = 0
    first: int = 0
    """How many items of the same list stand on the slides before."""
    more: list[str] = field(default_factory=list)
    """What the section says beside that, for the notes."""


def shared[T](items: Sequence[T], most: int) -> list[tuple[int, tuple[T, ...]]]:
    """At most `most` for each slide, evenly, so the last one is never left with a single item."""
    slides = max(1, -(-len(items) // most))
    cuts = [round(n * len(items) / slides) for n in range(slides + 1)]
    return [(a, tuple(items[a:b])) for a, b in pairwise(cuts)]


def plan(section: Section, part: int) -> list[Frame]:
    frames: list[Frame] = []
    prose = [section.lead] if section.lead else []
    title = section.title
    blocks = section.blocks
    for i, b in enumerate(blocks):
        if b.kind == "heading":
            if prose:
                frames.append(Frame(title, prose, part=part))
                prose = []
            title = b.text
        elif b.kind == "text":
            prose.append(b.text)
        elif (
            b.kind == "callout"
            and frames
            and not frames[-1].note
            and not prose
            and frames[-1].block
            and frames[-1].block.kind in ("cards", "chart", "timeline")
        ):
            frames[-1].note = b
        elif (
            b.kind == "table"
            and i + 1 < len(blocks)
            and blocks[i + 1].kind == "chart"
            and _same(b, blocks[i + 1].chart)
        ):
            continue
        else:
            most = {"cards": 6, "bullets": 6, "steps": 5, "timeline": 5}.get(b.kind, 0)
            if b.kind == "cards" and len(b.items) > 4 and max(len(i.text) for i in b.items) > 100:
                # Three large cards say more than six with their ends cut off.
                most = 3
            for first, items in shared(b.items, most) if most else ((0, b.items),):
                one = Block(b.kind, b.text, b.title, items, b.head, b.rows, b.chart) if most else b
                frames.append(Frame(title, prose, one, part=part, first=first))
                prose = []
    if prose:
        if (
            frames
            and not frames[-1].prose
            and frames[-1].block
            and frames[-1].block.kind in ("cards", "chart", "timeline", "steps", "bullets", "table")
        ):
            frames[-1].prose = prose
        else:
            frames.append(Frame(title, prose, part=part))
    seen: dict[str, int] = {}
    for f in frames:
        own = (
            f.block.chart.title
            if f.block and f.block.chart
            else f.block.title
            if f.block and f.block.kind == "table"
            else ""
        )
        if f.title in seen and own and own not in seen:
            f.title = own
        elif f.title in seen:
            seen[f.title] += 1
            f.title = f"{f.title} ({seen[f.title]})"
        seen.setdefault(f.title, 1)
    return frames


def one(section: Section, part: int) -> Frame:
    """A section on a single slide. What does not fit there is said in its notes."""
    frames = plan(section, part)
    best = next((f for f in frames if f.block and f.block.kind != "callout"), None)
    if best is None:
        # Words alone: all of them on the one slide, which shortens what is too long.
        return Frame(
            section.title, [p for f in frames for p in (*f.prose, f.block.text if f.block else "")], part=part
        )
    prose = next((f.prose for f in frames if f.prose), [])
    return Frame(section.title, prose[:1], best.block, best.note, part, best.first, [spoken(section)])


def spoken(section: Section) -> str:
    """Everything a section says, for the notes."""
    said = [section.lead]
    for b in section.blocks:
        said += [b.title, b.text, *(f"{i.title}: {i.text}" if i.text else i.title for i in b.items)]
        said += ["; ".join(row) for row in b.rows]
    return "\n\n".join(s for s in said if s)


def _same(b: Block, chart: Chart | None) -> bool:
    return chart is not None and len(b.head) == len(chart.series) + 1


class _Deck:
    def __init__(self, story: Story, today: date) -> None:
        from pptx import Presentation
        from pptx.util import Pt

        self.pt: Callable[[float], Any] = Pt
        self.story, self.today = story, today
        self.look = choose(story.subject or story.title, story.look)
        k = self.look
        self.loud = next(
            (c for c in (k.accent, mix(k.accent, k.ink, 0.25), k.ink) if contrast(c, k.paper) >= 4.5), k.ink
        )
        self.pictures = 0
        self.show = Presentation()
        self.show.slide_width, self.show.slide_height = Pt(W), Pt(H)
        self.heavy = k.display != "Georgia"
        self._theme()
        self._masters()
        info = self.show.core_properties
        info.title, info.author, info.subject = story.title, "VOID", story.kicker
        info.keywords, info.comments = "", ""

    # The template

    def _theme(self) -> None:
        """New shapes and text the owner adds later get the same colours and letters."""
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT

        k = self.look
        part = self.show.slide_master.part.part_related_by(RT.THEME)
        xml = part.blob.decode("utf-8")
        hues = {
            "dk1": k.ink, "lt1": k.paper, "dk2": k.soft, "lt2": k.card, "accent1": k.marks[0], "accent2": k.marks[1], "accent3": k.marks[2],
            "accent4": k.accent, "accent5": k.second, "accent6": k.third, "hlink": self.loud, "folHlink": k.soft,
        }  # fmt: skip
        for name, hue in hues.items():
            xml = re.sub(
                rf"(<a:{name}>).*?(</a:{name}>)",
                rf'\g<1><a:srgbClr val="{hue[1:].upper()}"/>\g<2>',
                xml,
                count=1,
                flags=re.S,
            )
        for kind, face in (("major", k.display), ("minor", k.text)):
            xml = re.sub(rf'(<a:{kind}Font>\s*<a:latin typeface=")[^"]*', rf"\g<1>{face}", xml, count=1)
        part._blob = xml.encode("utf-8")

    def _masters(self) -> None:
        layouts = self.show.slide_layouts
        keep = {"Title Slide", "Title Only", "Blank"}
        for layout in [x for x in layouts if x.name not in keep]:
            layouts.remove(layout)
        master = self.show.slide_master
        master.background.fill.solid()
        master.background.fill.fore_color.rgb = self._rgb(self.look.paper)
        for holder in (master, *layouts):
            for shape in list(holder.placeholders):
                kind = shape.placeholder_format.type
                if "TITLE" in str(kind):
                    self._place(shape, EDGE, 44, W - 2 * EDGE, 66)
                elif "BODY" in str(kind) or "SUBTITLE" in str(kind):
                    self._place(shape, EDGE, 130, W - 2 * EDGE, 340)
                else:
                    shape._element.getparent().remove(shape._element)
        self.layout = {x.name: x for x in layouts}

    # Small tools

    def _rgb(self, colour: str) -> Any:
        from pptx.dml.color import RGBColor

        return RGBColor.from_string(colour[1:].upper())

    def _place(self, shape: Any, x: float, y: float, w: float, h: float) -> None:
        shape.left, shape.top, shape.width, shape.height = (self.pt(v) for v in (x, y, w, h))

    def new(
        self,
        title: str,
        *,
        size: float = 30,
        room: float = W - 2 * EDGE,
        x: float = EDGE,
        y: float = 46,
        colour: str = "",
        part: int = 0,
    ) -> Any:
        slide = self.show.slides.add_slide(self.layout["Title Only"])
        shape = slide.shapes.title
        sizes = tuple(s for s in (size, size - 3, size - 6, size - 9) if s >= 18)
        chosen = fit(title, self.look.display, sizes, room, 74, self.heavy, 1.12)
        lines = len(wrap(title, self.look.display, chosen, room, self.heavy))
        self._place(shape, x, y, room, max(1, lines) * chosen * 1.2 + 4)
        self._fill(
            shape.text_frame,
            [title],
            chosen,
            colour or self.look.ink,
            self.look.display,
            bold=self.heavy,
            plain=True,
            leading=0.95,
        )
        slide.top = y + max(1, lines) * chosen * 1.2 + 4
        if part:
            self.text(slide, EDGE, H - 34, 26, 16, [str(len(self.show.slides))], 10, self.look.ink, bold=True)
            self.text(slide, EDGE + 26, H - 34, 500, 16, [self.story.title], 10, self.look.soft, plain=True)
        return slide

    def _fill(
        self, frame: Any, paras: Iterable[str], size: float, colour: str, face: str, *, bold: bool = False, align: str = "left",
        anchor: str = "top", gap: float = 0, leading: float = 1.12, plain: bool = False, strong: str = "",
    ) -> None:  # fmt: skip
        from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN

        frame.word_wrap, frame.auto_size = True, MSO_AUTO_SIZE.NONE
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        frame.vertical_anchor = {
            "top": MSO_ANCHOR.TOP,
            "middle": MSO_ANCHOR.MIDDLE,
            "bottom": MSO_ANCHOR.BOTTOM,
        }[anchor]
        for i, said in enumerate(paras):
            said = said if plain else uncited(said)
            p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
            p.line_spacing = leading
            p.space_before = self.pt(gap if i else 0)
            for piece in runs(said) if not plain else [None]:
                r = p.add_run()
                r.text = said if piece is None else piece.text
                r.font.size, r.font.name = self.pt(size), face
                r.font.bold = bold or (piece is not None and piece.bold)
                r.font.italic = bool(piece and piece.italic) or None
                r.font.color.rgb = self._rgb(strong if strong and piece and piece.bold else colour)
                if piece and piece.url:
                    r.hyperlink.address = piece.url

    def text(
        self,
        slide: Any,
        x: float,
        y: float,
        w: float,
        h: float,
        paras: Iterable[str],
        size: float,
        colour: str = "",
        face: str = "",
        **how: Any,
    ) -> Any:
        box = slide.shapes.add_textbox(*(self.pt(v) for v in (x, y, w, h)))
        self._fill(box.text_frame, paras, size, colour or self.look.ink, face or self.look.text, **how)
        return box

    def shape(
        self,
        slide: Any,
        kind: str,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str = "",
        line: str = "",
        corner: float = 0,
        thick: float = 1,
    ) -> Any:
        from pptx.enum.shapes import MSO_SHAPE

        made = slide.shapes.add_shape(getattr(MSO_SHAPE, kind), *(self.pt(v) for v in (x, y, w, h)))
        if fill:
            made.fill.solid()
            made.fill.fore_color.rgb = self._rgb(fill)
        else:
            made.fill.background()
        if line:
            made.line.color.rgb, made.line.width = self._rgb(line), self.pt(thick)
        else:
            made.line.fill.background()
        made.shadow.inherit = False
        if corner and kind == "ROUNDED_RECTANGLE":
            made.adjustments[0] = min(0.5, corner / min(w, h))
        return made

    def side(self, slide: Any, words: str, x: float, y: float = 0, w: float = 0, h: float = H) -> None:
        """A picture at the edge, another one each time."""
        w = w or W - x
        self.pictures += 1
        long = max(w, h)
        self.picture(
            slide, cover(turn(self.look, self.pictures), words, 1200 * w / long, 1200 * h / long), x, y, w, h
        )

    def picture(
        self, slide: Any, p: Picture, x: float, y: float, w: float, h: float, behind: bool = False
    ) -> None:
        made = slide.shapes.add_picture(
            io.BytesIO(png(p, round(w * 1.7))), *(self.pt(v) for v in (x, y, w, h))
        )
        made._element.nvPicPr.cNvPr.set("descr", "")
        made.name = "Artwork"
        if behind:
            tree = slide.shapes._spTree
            tree.remove(made._element)
            tree.insert(2, made._element)

    def glyph(self, slide: Any, n: int, x: float, y: float) -> None:
        a, b, s = self.look.accent, self.look.second, 30.0
        if n % 5 == 0:
            self.shape(slide, "OVAL", x, y + 5, s * 0.72, s * 0.72, a)
            self.shape(slide, "OVAL", x + s * 0.5, y, s * 0.5, s * 0.5, b)
        elif n % 5 == 1:
            for i, tall in enumerate((0.45, 0.7, 1.0)):
                self.shape(
                    slide, "RECTANGLE", x + i * 10.5, y + s * (1 - tall), 7.5, s * tall, b if i == 2 else a
                )
        elif n % 5 == 2:
            self.shape(slide, "OVAL", x + 1, y + 1, s - 2, s - 2, "", a, thick=2.5)
            self.shape(slide, "OVAL", x + s * 0.3, y + s * 0.3, s * 0.4, s * 0.4, b)
        elif n % 5 == 3:
            self.shape(slide, "RECTANGLE", x, y, s * 0.46, s * 0.46, a)
            self.shape(slide, "RECTANGLE", x + s * 0.54, y + s * 0.54, s * 0.46, s * 0.46, a)
            self.shape(slide, "OVAL", x + s * 0.54, y, s * 0.46, s * 0.46, b)
        else:
            self.shape(slide, "ISOSCELES_TRIANGLE", x, y, s, s, a)
            self.shape(slide, "ISOSCELES_TRIANGLE", x + s * 0.27, y + s * 0.5, s * 0.46, s * 0.5, b)

    def notes(self, slide: Any, said: list[str]) -> None:
        words = "\n\n".join(bare(x) for x in said if x.strip())
        if words:
            slide.notes_slide.notes_text_frame.text = words

    # Slides

    def front(self) -> None:
        k, s = self.look, self.story
        slide = self.show.slides.add_slide(self.layout["Title Slide"])
        self.picture(slide, cover(k, s.subject or s.title, 1600, 900), 0, 0, W, H, behind=True)
        veil = self.shape(slide, "RECTANGLE", 0, 0, W * 0.86, H, k.paper)
        self._fade(veil)
        slide.shapes._spTree.remove(veil._element)
        slide.shapes._spTree.insert(3, veil._element)
        room = W * 0.56
        title, sub = slide.shapes.title, slide.placeholders[1]
        size = fit(s.title, k.display, (54, 48, 42, 36, 32, 28), room, 210, self.heavy, 1.08)
        lines = len(wrap(s.title, k.display, size, room, self.heavy))
        tall = lines * size * 1.12 + 6
        said = shorter(s.subtitle, 230) if s.subtitle else ""
        under = fit(said, k.text, (18, 16, 15), room * 0.94, 96, leading=1.25) if said else 16
        deep = len(wrap(said, k.text, under, room * 0.94)) * under * 1.3 if said else 0
        y = max(96, (H - tall - deep - 40) / 2)
        if s.kicker:
            self.shape(slide, "RECTANGLE", EDGE, y - 25, 30, 3, k.accent)
            self.text(slide, EDGE + 42, y - 32, room, 18, [s.kicker], 13, k.soft, bold=True)
        self._place(title, EDGE, y, room + 20, tall)
        self._fill(
            title.text_frame, [s.title], size, k.ink, k.display, bold=self.heavy, plain=True, leading=0.95
        )
        if said:
            self._place(sub, EDGE, y + tall + 16, room * 0.94 + 10, deep + 8)
            self._fill(sub.text_frame, [said], under, k.ink, k.text, leading=1.12)
            for p in sub.text_frame.paragraphs:
                self._no_bullet(p)
        else:
            sub._element.getparent().remove(sub._element)
        self.text(slide, EDGE, H - 58, 400, 18, [f"{self.today.day} {self.today:%B %Y}"], 12, k.soft)

    def _fade(self, shape: Any) -> None:
        """Paper on the left that clears toward the right, so the words stay readable over the picture."""
        from lxml import etree

        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        paper = self.look.paper[1:].upper()
        stops = "".join(
            f'<a:gs pos="{at}"><a:srgbClr val="{paper}"><a:alpha val="{alpha}"/></a:srgbClr></a:gs>'
            for at, alpha in ((0, 100000), (52000, 90000), (100000, 0))
        )
        made = etree.fromstring(
            f'<a:gradFill xmlns:a="{a}" rotWithShape="1"><a:gsLst>{stops}</a:gsLst><a:lin ang="0" scaled="0"/></a:gradFill>'
        )
        solid = shape._element.spPr.find(f"{{{a}}}solidFill")
        solid.getparent().replace(solid, made)

    def _no_bullet(self, paragraph: Any) -> None:
        from lxml import etree

        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        props = paragraph._p.get_or_add_pPr()
        props.set("marL", "0")
        props.set("indent", "0")
        if props.find(f"{{{a}}}buNone") is None:
            props.append(etree.SubElement(props, f"{{{a}}}buNone"))

    def glance(self) -> None:
        k, items = self.look, self.story.stats[:4]
        slide = self.new("At a glance", part=1)
        wide = (W - 2 * EDGE - 18 * (len(items) - 1)) / len(items)
        longest = max(width(i.title, k.display, 1, self.heavy) for i in items)
        size = max(20.0, min(50.0, (wide - 48) / longest))
        for n, i in enumerate(items):
            x = EDGE + n * (wide + 18)
            self.shape(slide, "ROUNDED_RECTANGLE", x, 160, wide, 250, k.card, k.line, 12)
            self.glyph(slide, n, x + 22, 182)
            self.text(
                slide,
                x + 22,
                238,
                wide - 40,
                70,
                [i.title],
                size,
                self.loud if contrast(self.loud, k.card) >= 3 else k.ink,
                k.display,
                bold=self.heavy,
                anchor="bottom",
            )
            self.text(slide, x + 22, 318, wide - 44, 84, [shorter(i.text, 110)], 14, k.soft)
        self.notes(slide, [f"{i.title}: {i.text}" for i in items])

    def agenda(self) -> None:
        k, rows = self.look, self.story.sections
        slide = self.new("What this covers", part=1)
        half = (len(rows) + 1) // 2 if len(rows) > 7 else len(rows)
        columns = 2 if len(rows) > 7 else 1
        art = columns == 1
        wide = (W - 2 * EDGE - 40) / 2 if columns == 2 else W * 0.52
        pitch = min(62.0, 350 / half)
        for n, s in enumerate(rows):
            x, y = EDGE + (n // half) * (wide + 40), 138 + (n % half) * pitch
            self.text(
                slide,
                x,
                y,
                40,
                pitch - 10,
                [str(n + 1)],
                22,
                self.loud,
                k.display,
                bold=self.heavy,
                anchor="middle",
            )
            self.text(
                slide,
                x + 46,
                y,
                wide - 50,
                pitch - 10,
                [shorter(s.title, 90)],
                18 if pitch > 44 else 15,
                k.ink,
                anchor="middle",
            )
            self.shape(slide, "RECTANGLE", x, y + pitch - 5, wide, 0.75, k.line)
        if art:
            self.side(slide, self.story.title + " contents", W - 300)

    def frame(self, f: Frame) -> None:
        b = f.block
        if b is None:
            self._statement(f)
        elif b.kind == "quote":
            self._quote(b)
        elif b.kind == "callout":
            self._statement(Frame(b.title or f.title, [*f.prose, b.text], part=f.part))
        elif b.kind == "chart" and b.chart:
            self._chart(f, b.chart)
        elif b.kind == "table":
            self._table(f, b)
        elif b.kind == "cards":
            self._cards(f, b.items)
        elif b.kind == "timeline":
            self._timeline(f, b.items)
        elif b.kind == "steps":
            self._steps(f, b.items)
        elif b.kind == "bullets":
            self._bullets(f, b.items)
        elif b.kind == "code":
            self._code(f, b.text)

    def single(self, f: Frame) -> None:
        """A section's only slide. Its notes hold the whole section, and the last one's also the sources."""
        self.frame(f)
        last = f.part == len(self.story.sections)
        listed = (
            [f"{n}. {bare(s.title)}: {s.text}" for n, s in enumerate(self.story.sources, 1)] if last else []
        )
        slide = self.show.slides[len(self.show.slides) - 1]
        before = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        self.notes(slide, f.more or [before])
        if listed:
            # As they are: the notes of a slide are read out without addresses, and here the address is the point.
            words = slide.notes_slide.notes_text_frame
            words.text = "\n\n".join(x for x in (words.text, "Sources", *listed) if x)

    def saved(self) -> bytes:
        out = io.BytesIO()
        self.show.save(out)
        return out.getvalue()

    def _lead(self, slide: Any, f: Frame, room: float = W - 2 * EDGE) -> float:
        """The words under the heading. Gives back where the content can start."""
        y = float(slide.top) + 8
        if not f.prose:
            return y + 14
        said = shorter(" ".join(f.prose), 230)
        lines = wrap(said, self.look.text, 16, min(room, 780))
        self.text(slide, EDGE, y, min(room, 780) + 6, len(lines) * 21 + 4, [said], 16, self.look.soft)
        return y + len(lines) * 21 + 24

    def _statement(self, f: Frame) -> None:
        k = self.look
        slide = self.new(f.title, room=W * 0.56, part=f.part)
        self.side(slide, f.title, W - 316)
        room, y = W * 0.56, float(slide.top) + 18
        words = [p for p in f.prose if p.strip()]
        first = shorter(words[0], 240)
        rest = (
            [bare(words[0])[len(first) :].strip(), *words[1:]]
            if first and not first.endswith("\u2026")
            else words[1:]
        )
        rest = [x for x in rest if x.strip()]
        size = fit(first, k.text, (22, 20, 18), room, 170, leading=1.3)
        tall = len(wrap(first, k.text, size, room)) * size * 1.32
        self.text(slide, EDGE, y, room + 6, tall, [first], size, k.ink, leading=1.1)
        y += tall + 20
        left = H - 62 - y
        paras: list[str] = []
        for p in rest:
            for most in (320, 200, 120):
                cut = shorter(p, most)
                need = sum(len(wrap(bare(q), k.text, 14.5, room)) * 19.5 + 9 for q in (*paras, cut))
                if need <= left:
                    paras.append(cut)
                    break
        if paras:
            self.text(slide, EDGE, y, room + 6, left, paras, 14.5, k.soft, gap=9)
        self.notes(slide, words)

    def _quote(self, b: Block) -> None:
        k = self.look
        slide = self.new("Quote", x=EDGE, y=60, size=20, colour=k.on_accent)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = self._rgb(k.accent)
        said = f"\u201c{bare(b.text)}\u201d"
        self.side(slide, b.text, W - 270)
        room = W - 270 - 2 * EDGE
        size = fit(said, k.display, (40, 36, 32, 28, 24, 20), room, 280, self.heavy, 1.25)
        tall = len(wrap(said, k.display, size, room, self.heavy)) * size * 1.27
        shape = slide.shapes.title
        top = (H - tall - 50) / 2
        self._place(shape, EDGE, top, room + 6, tall + 6)
        shape.text_frame.clear()
        self._fill(
            shape.text_frame, [said], size, k.on_accent, k.display, bold=self.heavy, plain=True, leading=1.05
        )
        if b.title:
            self.text(slide, EDGE, top + tall + 24, room, 24, [b.title], 16, k.on_accent)

    def _note(self, slide: Any, note: Block, y: float) -> None:
        k = self.look
        said = f"**{note.title}:** {shorter(note.text, 230)}" if note.title else shorter(note.text, 230)
        self.shape(
            slide, "ROUNDED_RECTANGLE", EDGE, y, W - 2 * EDGE, 58, mix(k.paper, k.second, 0.14), corner=10
        )
        self.text(slide, EDGE + 20, y + 4, W - 2 * EDGE - 40, 50, [said], 13.5, k.ink, anchor="middle")

    def _cards(self, f: Frame, items: tuple[Item, ...]) -> None:
        k = self.look
        slide = self.new(f.title, part=f.part)
        y = self._lead(slide, f)
        foot = H - 56 - (72 if f.note else 0)
        columns = {1: 1, 2: 2, 3: 3, 4: 2, 5: 3, 6: 3}[len(items)]
        rows = -(-len(items) // columns)
        wide = (W - 2 * EDGE - 16 * (columns - 1)) / columns
        tall = min((foot - y - 16 * (rows - 1)) / rows, 236 if rows == 1 else 180)
        beside = tall < 150
        room = wide - 40 - (44 if beside else 0)
        space = tall - (54 if beside else 100)
        small = min(
            fit(shorter(i.text, 200), k.text, (16, 15, 14, 13), room, space, leading=1.31) for i in items
        )
        for n, i in enumerate(items):
            x, top = EDGE + (n % columns) * (wide + 16), y + (n // columns) * (tall + 16)
            self.shape(slide, "ROUNDED_RECTANGLE", x, top, wide, tall, k.card, k.line, 12)
            self.glyph(slide, n + f.part, x + 20, top + 18)
            left, at = (x + 64, top + 16) if beside else (x + 20, top + 62)
            head = fit(i.title, k.display, (18, 16, 14.5), room, 42, True, 1.15)
            lines = len(wrap(i.title, k.display, head, room, True))
            self.text(
                slide,
                left,
                at,
                room + 4,
                lines * head * 1.2 + 2,
                [i.title],
                head,
                k.ink,
                k.display,
                bold=True,
            )
            at += lines * head * 1.2 + 7
            space = top + tall - 12 - at
            said = next(
                (
                    s
                    for most in (260, 200, 150, 110, 80)
                    if len(wrap(s := shorter(i.text, most), k.text, small, room)) * small * 1.31 <= space
                ),
                shorter(i.text, 60),
            )
            self.text(slide, left, at, room + 4, space, [said], small, k.soft, leading=1.05)
        if f.note:
            self._note(slide, f.note, foot + 14)
        self.notes(slide, [*f.prose, *(f"{i.title}: {i.text}" for i in items)])

    def _timeline(self, f: Frame, items: tuple[Item, ...]) -> None:
        k = self.look
        slide = self.new(f.title, part=f.part)
        y = max(self._lead(slide, f) + 34, 168)
        if not f.note:
            self.side(slide, f.title, 0, H - 178, W, 138)
        wide = (W - 2 * EDGE) / len(items)
        self.shape(slide, "RECTANGLE", EDGE, y, W - 2 * EDGE, 2, k.line)
        for n, i in enumerate(items):
            x = EDGE + n * wide
            self.shape(slide, "OVAL", x, y - 7, 16, 16, k.accent, k.paper, thick=3)
            size = fit(i.title, k.display, (26, 22, 18, 15), wide - 16, 34, self.heavy, 1.1)
            self.text(slide, x, y + 24, wide - 12, 36, [i.title], size, self.loud, k.display, bold=self.heavy)
            self.text(
                slide,
                x,
                y + 64,
                wide - 22,
                130,
                [shorter(i.text, 130 if len(items) > 3 else 200)],
                14.5,
                k.ink,
            )
        if f.note:
            self._note(slide, f.note, H - 118)
        self.notes(slide, [*f.prose, *(f"{i.title}: {i.text}" for i in items)])

    def _steps(self, f: Frame, items: tuple[Item, ...]) -> None:
        k = self.look
        slide = self.new(f.title, part=f.part)
        y = self._lead(slide, f)
        pitch = min((H - 56 - y) / len(items), 92)
        for n, i in enumerate(items):
            top = y + n * pitch
            self.shape(slide, "OVAL", EDGE, top + 2, 36, 36, k.accent)
            self.text(
                slide,
                EDGE,
                top + 2,
                36,
                36,
                [str(f.first + n + 1)],
                15,
                k.on_accent,
                k.display,
                bold=True,
                align="center",
                anchor="middle",
            )
            if n + 1 < len(items):
                self.shape(slide, "RECTANGLE", EDGE + 17.5, top + 44, 1, max(1, pitch - 48), k.line)
            room = W - 2 * EDGE - 70
            if i.title:
                self.text(slide, EDGE + 58, top, 250, pitch - 8, [i.title], 17, k.ink, k.display, bold=True)
                self.text(
                    slide,
                    EDGE + 320,
                    top + 1,
                    room - 260,
                    pitch - 8,
                    [shorter(i.text, 190 if pitch > 64 else 120)],
                    16 if pitch > 64 else 14.5,
                    k.soft,
                )
            else:
                self.text(
                    slide,
                    EDGE + 58,
                    top + 6,
                    room,
                    pitch - 10,
                    [shorter(i.text, 220 if pitch > 64 else 130)],
                    16,
                    k.ink,
                )
        self.notes(slide, [*f.prose, *(f"{n}. {i.title} {i.text}" for n, i in enumerate(items, 1))])

    def _bullets(self, f: Frame, items: tuple[Item, ...]) -> None:
        k = self.look
        slide = self.new(f.title, room=W * 0.6, part=f.part)
        self.side(slide, f.title, W - 270)
        room = W - 270 - EDGE - 44
        y = self._lead(slide, f, room)
        said = [f"**{i.title}:** {i.text}" if i.title else i.text for i in items]
        for size, most in ((18, 240), (17, 190), (16, 150), (15, 120), (14, 90)):
            cut = [shorter_marked(s, most) for s in said]
            tall = [len(wrap(bare(s), k.text, size, room - 26)) * size * 1.27 for s in cut]
            if sum(tall) + 13 * len(tall) <= H - 56 - y:
                break
        gap = min(24.0, max(11.0, (H - 66 - y - sum(tall)) / max(1, len(tall))))
        for s, h in zip(cut, tall, strict=True):
            self.shape(
                slide,
                "OVAL" if k.display != "Bahnschrift" else "RECTANGLE",
                EDGE + 1,
                y + size * 0.42,
                8,
                8,
                k.accent,
            )
            self.text(slide, EDGE + 26, y, room - 20, h + 4, [s], size, k.ink)
            y += h + gap
        self.notes(slide, [*f.prose, *said])

    def _code(self, f: Frame, code: str) -> None:
        k = self.look
        slide = self.new(f.title, part=f.part)
        y = self._lead(slide, f)
        self.shape(slide, "ROUNDED_RECTANGLE", EDGE, y, W - 2 * EDGE, H - 56 - y, k.card, k.line, 12)
        lines = code.split("\n")[:22]
        size = min(14.0, (H - 92 - y) / max(1, len(lines)) / 1.25)
        self.text(
            slide,
            EDGE + 22,
            y + 18,
            W - 2 * EDGE - 40,
            H - 90 - y,
            lines,
            size,
            k.ink,
            "Consolas",
            plain=True,
            leading=1.0,
        )
        self.notes(slide, [*f.prose, code])

    def _table(self, f: Frame, b: Block) -> None:
        k = self.look
        most = 8
        for n in range(0, len(b.rows), most):
            rows = b.rows[n : n + most]
            slide = self.new(
                f.title if n == 0 else f"{f.title} (rows {n + 1} to {n + len(rows)})", part=f.part
            )
            y = self._lead(slide, f) if n == 0 else float(slide.top) + 22
            total = W - 2 * EDGE
            size = 14.0 if len(b.head) <= 5 else 12.0
            need = [
                max(width(bare(r[c]), k.text, size, True) for r in (b.head, *b.rows)) + 28
                for c in range(len(b.head))
            ]
            need = [min(x, 330) for x in need]
            wides = [x * total / sum(need) for x in need]
            tall = min(40.0, (H - 60 - y) / (len(rows) + 1))
            made = slide.shapes.add_table(
                len(rows) + 1, len(b.head), *(self.pt(v) for v in (EDGE, y, total, tall * (len(rows) + 1)))
            )
            grid = made.table
            grid.horz_banding = False
            made._element.graphic.graphicData.tbl.tblPr.find(
                "{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId"
            ).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
            for c, wide in enumerate(wides):
                grid.columns[c].width = self.pt(wide)
            right = [
                c > 0 and all(not r[c].strip(" -\u2013\u2014") or number(r[c]) for r in b.rows)
                for c in range(len(b.head))
            ]
            for r, row in enumerate((b.head, *rows)):
                grid.rows[r].height = self.pt(tall)
                for c, said in enumerate(row):
                    cell = grid.cell(r, c)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = self._rgb(k.card if r else mix(k.paper, k.accent, 0.14))
                    self._fill(
                        cell.text_frame, [shorter_marked(said, 150)], size if r else size - 1, k.ink if r else mix(k.ink, k.soft, 0.4), k.text,
                        bold=c == 0 or r == 0, align="right" if right[c] else "left", leading=1.0,
                    )  # fmt: skip
                    cell.margin_left = cell.margin_right = self.pt(14)
                    cell.margin_top = cell.margin_bottom = self.pt(5)
                    from pptx.enum.text import MSO_ANCHOR

                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    self._under(cell, k.line if r else mix(k.line, k.soft, 0.5))
            self.notes(slide, f.prose if n == 0 else [])

    def _under(self, cell: Any, colour: str) -> None:
        from lxml import etree

        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        props = cell._tc.get_or_add_tcPr()
        line = etree.fromstring(
            f'<a:lnB xmlns:a="{a}" w="9525"><a:solidFill><a:srgbClr val="{colour[1:].upper()}"/></a:solidFill></a:lnB>'
        )
        props.insert(0, line)

    def _chart(self, f: Frame, chart: Chart) -> None:
        k = self.look
        slide = self.new(f.title, part=f.part)
        words = [p for p in f.prose if p.strip()]
        y = float(slide.top) + 18
        foot = H - 56 - (72 if f.note else 0)
        left = EDGE + (276 if words else 0)
        if words:
            said: list[str] = []
            for p in words:
                for most in (330, 220, 140):
                    cut = shorter(p, most)
                    if sum(len(wrap(q, k.text, 15.5, 244)) * 20.5 + 10 for q in (*said, cut)) <= foot - y:
                        said.append(cut)
                        break
            self.text(slide, EDGE, y + 4, 250, foot - y, said, 15.5, k.ink, gap=10)
        wide = W - EDGE - left
        self.shape(slide, "ROUNDED_RECTANGLE", left, y, wide, foot - y, k.card, k.line, 12)
        small = charts.caption(chart)
        title = chart.title if chart.title != f.title else small
        self.text(slide, left + 20, y + 14, wide - 40, 22, [shorter(title, 90)], 14, k.ink, bold=True)
        if small and small != title:
            self.text(slide, left + 20, y + 33, wide - 40, 18, [small], 11.5, k.soft)
        native(slide, chart, k, self.pt, left + 12, y + 50, wide - 24, foot - y - 60)
        if f.note:
            self._note(slide, f.note, foot + 14)
        self.notes(slide, words)

    def sources(self) -> None:
        k = self.look
        found = self.story.sources
        for part, (n, rows) in enumerate(shared(found, 14), 1):
            slide = self.new("Sources" if part == 1 else f"Sources ({part})", part=1)
            half = -(-len(rows) // 2) if len(rows) > 7 else len(rows)
            wide = (W - 2 * EDGE - 40) / 2 if len(rows) > 7 else W * 0.56
            if len(rows) <= 7:
                self.side(slide, self.story.title + " sources", W - 300)
            for i, s in enumerate(rows):
                x, y = EDGE + (i // half) * (wide + 40), 126 + (i % half) * 50
                self.text(slide, x, y, 26, 20, [str(n + i + 1)], 12.5, self.loud, bold=True)
                room = wide - 32
                name = s.title
                while width(name, k.text, 13.5, True) > room and " " in name:
                    name = name[: name.rstrip("\u2026").rfind(" ")] + "\u2026"
                self.text(
                    slide,
                    x + 28,
                    y,
                    room,
                    18,
                    [f"[{name.replace('[', '(').replace(']', ')')}]({s.text})"],
                    13.5,
                    k.ink,
                    bold=True,
                )
                self.text(slide, x + 28, y + 19, room, 16, [site(s.text)], 11.5, k.soft, plain=True)


def uncited(text: str) -> str:
    """Slides list their sources at the end; small numbers in the sentences would only be in the way."""
    return re.sub(r"\s*\[\d{1,3}\]\(https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*\)", "", text)


def shorter_marked(text: str, most: int) -> str:
    """Like `shorter`, but a sentence that already fits keeps its bold words and links."""
    return text if len(bare(text)) <= most else shorter(text, most)


def number_format(chart: Chart) -> str:
    values = [v for s in chart.series for v in s.values]
    sign = f'"{chart.unit}"' if chart.unit and chart.unit in _SIGNS else ""
    tail = '"%"' if chart.unit == "%" else ""
    big = max(abs(v) for v in values)
    if big >= 1e9:
        return f'{sign}#,##0.0,,,"B"'
    if big >= 1e6:
        return f'{sign}#,##0.0,,"M"'
    whole = all(float(v).is_integer() for v in values) or big >= 10000
    if big >= 1000 and not whole:
        return f"{sign}#,##0.0{tail}"
    return f"{sign}{'#,##0' if whole else '0.0' if big >= 10 else '0.00'}{tail}"


def native(
    slide: Any, chart: Chart, k: Look, pt: Callable[[float], Any], x: float, y: float, w: float, h: float
) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import (
        XL_CHART_TYPE,
        XL_LABEL_POSITION,
        XL_LEGEND_POSITION,
        XL_MARKER_STYLE,
        XL_TICK_LABEL_POSITION,
        XL_TICK_MARK,
    )

    def hue(colour: str) -> Any:
        return RGBColor.from_string(colour[1:].upper())

    figures = number_format(chart)
    data = CategoryChartData(number_format=figures)
    data.categories = list(chart.labels)
    for s in chart.series:
        data.add_series(s.name, s.values)
    long = chart.kind == "bar" and (
        len(chart.labels) > 7 or any(width(t, k.text, 12) > w / len(chart.labels) - 12 for t in chart.labels)
    )
    kind = {"line": XL_CHART_TYPE.LINE_MARKERS, "donut": XL_CHART_TYPE.DOUGHNUT}.get(
        chart.kind, XL_CHART_TYPE.BAR_CLUSTERED if long else XL_CHART_TYPE.COLUMN_CLUSTERED
    )
    made = slide.shapes.add_chart(kind, *(pt(v) for v in (x, y, w, h)), data)
    made._element.nvGraphicFramePr.cNvPr.set("descr", charts.summary(chart))
    c = made.chart
    c.font.size, c.font.name, c.font.color.rgb = pt(12), k.text, hue(k.soft)
    c.has_title = False
    c.has_legend = len(chart.series) > 1 or chart.kind == "donut"
    if c.has_legend:
        c.legend.position = XL_LEGEND_POSITION.RIGHT if chart.kind == "donut" else XL_LEGEND_POSITION.TOP
        c.legend.include_in_layout = False
        c.legend.font.size, c.legend.font.color.rgb = pt(12.5), hue(k.ink)
    plot = c.plots[0]
    if chart.kind == "donut":
        for i in range(len(chart.labels)):
            point = plot.series[0].points[i]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = hue(k.chart[i % 6])
            point.format.line.color.rgb = hue(k.card)
            point.format.line.width = pt(2)
    else:
        rows, values = c.category_axis, c.value_axis
        rows.format.line.color.rgb = hue(mix(k.line, k.soft, 0.5))
        rows.major_tick_mark = values.major_tick_mark = XL_TICK_MARK.NONE
        rows.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        rows.tick_labels.font.size, rows.tick_labels.font.color.rgb = (
            pt(12.5 if len(chart.labels) < 9 else 11.5),
            hue(k.ink),
        )
        rows.has_major_gridlines = False
        values.format.line.fill.background()
        values.has_major_gridlines = not long
        values.tick_labels.font.color.rgb = hue(k.soft)
        if long:
            rows.reverse_order = True
            values.visible = False
        else:
            values.major_gridlines.format.line.color.rgb = hue(k.line)
            values.major_gridlines.format.line.width = pt(0.75)
        steps = charts.ticks(
            min(v for s in chart.series for v in s.values), max(v for s in chart.series for v in s.values), 4
        )
        values.minimum_scale, values.maximum_scale, values.major_unit = (
            steps[0],
            steps[-1],
            steps[1] - steps[0],
        )
        if max(abs(v) for v in steps) < 1e6 and all(float(v).is_integer() for v in steps):
            sign, tail = (
                (f'"{chart.unit}"' if chart.unit and chart.unit in _SIGNS else ""),
                ('"%"' if chart.unit == "%" else ""),
            )
            values.tick_labels.number_format, values.tick_labels.number_format_is_linked = (
                f"{sign}#,##0{tail}",
                False,
            )
    for i, s in enumerate(plot.series):
        if chart.kind == "line":
            s.smooth = False
            s.format.line.color.rgb, s.format.line.width = hue(k.marks[i]), pt(2.25)
            s.marker.style, s.marker.size = XL_MARKER_STYLE.CIRCLE, 7
            s.marker.format.fill.solid()
            s.marker.format.fill.fore_color.rgb = hue(k.marks[i])
            s.marker.format.line.color.rgb = hue(k.card)
            label = s.points[len(chart.labels) - 1].data_label
            label.has_text_frame = False
            label.position = XL_LABEL_POSITION.ABOVE
            label.font.size, label.font.bold, label.font.color.rgb = pt(12.5), True, hue(k.ink)
            _shows_value(label, figures)
        elif chart.kind == "bar":
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = hue(k.marks[i])
            s.invert_if_negative = False
    if chart.kind == "bar":
        plot.gap_width, plot.overlap = (70 if long else 110) if len(chart.series) == 1 else 60, -6
    if chart.kind != "line" and (long or len(chart.labels) * len(chart.series) <= 8 or chart.kind == "donut"):
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.show_value, labels.number_format, labels.number_format_is_linked = True, figures, False
        labels.font.size, labels.font.bold = pt(12), True
        labels.font.color.rgb = hue(k.ink if chart.kind != "donut" else "#ffffff")
        if chart.kind == "bar":
            labels.position = XL_LABEL_POSITION.OUTSIDE_END


def _shows_value(label: Any, figures: str) -> None:
    """One label at the end of a line, with the value only."""
    from lxml import etree

    c = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    dlbl = label._get_or_add_dLbl()
    for name in ("showLegendKey", "showVal", "showCatName", "showSerName", "showPercent", "showBubbleSize"):
        found = dlbl.find(f"{{{c}}}{name}")
        if found is not None:
            found.set("val", "1" if name == "showVal" else "0")
    if dlbl.find(f"{{{c}}}numFmt") is None:
        made = etree.Element(f"{{{c}}}numFmt", formatCode=figures, sourceLinked="0")
        before = next(
            x for x in dlbl if x.tag not in (f"{{{c}}}idx", f"{{{c}}}delete", f"{{{c}}}layout", f"{{{c}}}tx")
        )
        before.addprevious(made)


def build(story: Story, *, today: date | None = None) -> bytes:
    deck = _Deck(story, today or date.today())
    deck.front()
    if story.tight:
        for n, section in enumerate(story.sections, 1):
            deck.single(one(section, n))
        return deck.saved()
    if story.stats:
        deck.glance()
    if len(story.sections) >= 4:
        deck.agenda()
    for n, section in enumerate(story.sections, 1):
        for frame in plan(section, n):
            deck.frame(frame)
    if story.sources:
        deck.sources()
    return deck.saved()
