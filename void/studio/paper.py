"""A story as a Word document: a cover, real headings, tables and charts, ready to edit or print."""

from __future__ import annotations

import io
from collections.abc import Iterable
from datetime import date
from typing import Any

from void.studio import charts
from void.studio.art import cover, png
from void.studio.letters import width as wide_of
from void.studio.letters import wrap
from void.studio.look import Look, choose, contrast, mix, turn
from void.studio.page import _plates, site
from void.studio.story import Block, Chart, Item, Story, bare, number, runs

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_WIDE = 6.7
"""Inches between the margins of an A4 page."""


def _light(look: Look) -> Look:
    """A page is printed: dark looks keep their colours on white paper."""
    if not look.dark:
        return look
    ink = mix(look.paper, "#000000", 0.2)
    accent = next(
        c for c in (mix(look.accent, "#000000", s / 10) for s in range(11)) if contrast(c, "#ffffff") >= 4.5
    )
    names = {
        "paper": "#ffffff",
        "card": "#ffffff",
        "ink": ink,
        "soft": mix(ink, "#ffffff", 0.38),
        "line": "#dcdee2",
        "accent": accent,
        "on_accent": "#ffffff",
    }
    return Look(**{**look.__dict__, **names, "dark": False})


class _Paper:
    def __init__(self, story: Story, today: date) -> None:
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor

        self.inches, self.pt, self.colour = Inches, Pt, lambda c: RGBColor.from_string(c[1:].upper())
        self.story, self.today = story, today
        self.cover_look = choose(story.subject or story.title, story.look)
        self.look = _light(self.cover_look)
        self.doc = Document()
        self._styles()
        info = self.doc.core_properties
        info.title, info.author, info.subject, info.comments = story.title, "VOID", story.kicker, ""

    def _styles(self) -> None:
        from docx.enum.style import WD_STYLE_TYPE

        k, styles = self.look, self.doc.styles
        body = styles["Normal"]
        body.font.name, body.font.size, body.font.color.rgb = k.text, self.pt(10.5), self.colour(k.ink)
        body.paragraph_format.space_after, body.paragraph_format.line_spacing = self.pt(8), 1.28
        heavy = k.display != "Georgia"
        for name, size, before, after, hue in (
            ("Title", 34, 0, 10, k.ink),
            ("Heading 1", 21, 30, 8, k.ink),
            ("Heading 2", 14, 18, 5, k.ink),
            ("Heading 3", 12, 12, 4, k.soft),
        ):
            s = styles[name]
            s.font.name, s.font.size, s.font.bold, s.font.color.rgb = (
                k.display,
                self.pt(size),
                heavy,
                self.colour(hue),
            )
            s.font.italic = False
            s.paragraph_format.space_before, s.paragraph_format.space_after = self.pt(before), self.pt(after)
            s.paragraph_format.keep_with_next, s.paragraph_format.line_spacing = True, 1.08
            fonts = s.element.rPr.rFonts
            for key in [x for x in fonts.attrib if x.endswith("Theme")]:
                del fonts.attrib[key]
            fonts.set(f"{{{_W}}}eastAsia", k.display)
            border = s.element.pPr.find(f"{{{_W}}}pBdr")
            if border is not None:
                s.element.pPr.remove(border)
        extra: tuple[tuple[str, float, str, float], ...] = (
            ("Lead", 13, k.ink, 12),
            ("Small", 9, k.soft, 2),
            ("Caption Line", 9.5, k.soft, 12),
        )
        for called, points, tone, below in extra:
            s = styles.add_style(called, WD_STYLE_TYPE.PARAGRAPH)
            s.base_style = body
            s.font.size, s.font.color.rgb = self.pt(points), self.colour(tone)
            s.paragraph_format.space_after = self.pt(below)
        for name in ("List Bullet", "List Number"):
            styles[name].paragraph_format.space_after = self.pt(5)

    # Small tools

    def _element(self, name: str, **values: str) -> Any:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        made = OxmlElement(name)
        for key, value in values.items():
            made.set(qn(key.replace("_", ":")), value)
        return made

    def words(self, p: Any, text: str, *, colour: str = "", size: float = 0, bold: bool = False) -> Any:
        for r in runs(text):
            if r.url:
                if r.text.isdigit() and p.runs and p.runs[-1].text.endswith(" "):
                    p.runs[-1].text = p.runs[-1].text.rstrip()
                self._link(p, r.text, r.url, bold or r.bold, mark=r.text.isdigit())
                continue
            made = p.add_run(r.text)
            made.bold, made.italic = (bold or r.bold) or None, r.italic or None
            if r.code:
                made.font.name = "Consolas"
            if colour:
                made.font.color.rgb = self.colour(colour)
            if size:
                made.font.size = self.pt(size)
        return p

    def _link(self, p: Any, text: str, url: str, bold: bool = False, *, mark: bool = False) -> None:
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.oxml.ns import qn

        link = self._element("w:hyperlink")
        link.set(qn("r:id"), p.part.relate_to(url, RT.HYPERLINK, is_external=True))
        run = p.add_run(text)
        run.font.color.rgb, run.font.underline = self.colour(self.look.accent), not mark
        run.font.superscript = mark or None
        run.bold = bold or None
        link.append(run._r)
        p._p.append(link)

    def _shade(self, cell: Any, colour: str) -> None:
        cell._tc.get_or_add_tcPr().append(
            self._element("w:shd", w_val="clear", w_color="auto", w_fill=colour[1:].upper())
        )

    def _edges(self, cell: Any, **sides: str) -> None:
        """Borders of a cell: a colour for a side, or "" for none."""
        borders = self._element("w:tcBorders")
        for side in ("top", "left", "bottom", "right"):
            hue = sides.get(side, "")
            borders.append(
                self._element(
                    f"w:{side}",
                    w_val="single" if hue else "nil",
                    **({"w_sz": "6", "w_space": "0", "w_color": hue[1:].upper()} if hue else {}),
                )
            )
        cell._tc.get_or_add_tcPr().append(borders)

    def _grid(
        self, rows: int, columns: int, widths: Iterable[float], pad: tuple[int, int] = (90, 130)
    ) -> Any:
        """A plain table without borders, with room inside its cells."""
        from docx.enum.table import WD_TABLE_ALIGNMENT

        made = self.doc.add_table(rows, columns)
        made.alignment, made.autofit = WD_TABLE_ALIGNMENT.LEFT, False
        margins = self._element("w:tblCellMar")
        for side, wide in (("top", pad[0]), ("left", pad[1]), ("bottom", pad[0]), ("right", pad[1])):
            margins.append(self._element(f"w:{side}", w_w=str(wide), w_type="dxa"))
        made._tbl.tblPr.append(margins)
        # The box starts at the margin, not its words: every table on the page lines up.
        made._tbl.tblPr.append(self._element("w:tblInd", w_w=str(pad[1]), w_type="dxa"))
        for c, inches in enumerate(widths):
            made.columns[c].width = self.inches(inches)
            for cell in made.columns[c].cells:
                cell.width = self.inches(inches)
        for row in made.rows:
            row._tr.get_or_add_trPr().append(self._element("w:cantSplit"))
        return made

    def _tight(self, p: Any, after: float = 0, before: float = 0) -> Any:
        p.paragraph_format.space_after, p.paragraph_format.space_before = self.pt(after), self.pt(before)
        return p

    def _gap(self, tall: float = 6) -> None:
        p = self._tight(self.doc.add_paragraph())
        p.paragraph_format.line_spacing = self.pt(tall)

    def _picture(self, p: Any, data: bytes, wide: float, says: str) -> None:
        made = p.add_run().add_picture(io.BytesIO(data), width=self.inches(wide))
        made._inline.docPr.set("descr", says)

    # Pages

    def front(self) -> None:
        from docx.enum.section import WD_SECTION

        s, k = self.story, self.look
        page = self.doc.sections[0]
        page.page_width, page.page_height = self.inches(8.27), self.inches(11.69)
        page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = self.inches(0)
        page.header_distance = page.footer_distance = self.inches(0)
        art = self._tight(self.doc.add_paragraph())
        self._picture(art, png(cover(self.cover_look, s.subject or s.title, 1654, 1180), 1654), 8.27, "")
        edge = self.inches(0.85)

        def line(p: Any) -> Any:
            p.paragraph_format.left_indent, p.paragraph_format.right_indent = edge, self.inches(1.2)
            return p

        if s.kicker:
            self.words(
                self._tight(line(self.doc.add_paragraph()), 0, 30),
                s.kicker,
                colour=k.accent,
                size=11.5,
                bold=True,
            )
        title = line(self.doc.add_paragraph(style="Title"))
        self._tight(title, 12, 8 if s.kicker else 34)
        title.add_run(s.title)
        room = (8.27 - 0.85 - 1.2) * 72
        for size in (34, 31, 28, 25):
            lines = wrap(s.title, k.display, size, room, True)
            title.runs[0].font.size = self.pt(size)
            if len(lines) == 1 or (
                len(lines) <= 3 and wide_of(lines[-1], k.display, size, True) > room * 0.3
            ):
                break
        if s.subtitle:
            self.words(line(self.doc.add_paragraph(style="Lead")), s.subtitle, colour=k.soft)
        self.words(
            self._tight(line(self.doc.add_paragraph()), 0, 10),
            f"{self.today.day} {self.today:%B %Y}",
            colour=k.soft,
            size=10,
        )
        rest = self.doc.add_section(WD_SECTION.NEW_PAGE)
        rest.left_margin = rest.right_margin = self.inches((8.27 - _WIDE) / 2)
        rest.top_margin, rest.bottom_margin = self.inches(0.95), self.inches(0.9)
        rest.header_distance = rest.footer_distance = self.inches(0.45)
        self._foot(rest)

    def _foot(self, section: Any) -> None:
        from docx.enum.text import WD_TAB_ALIGNMENT

        section.footer.is_linked_to_previous = False
        section._sectPr.append(self._element("w:pgNumType", w_start="1"))
        p = section.footer.paragraphs[0]
        p.style = self.doc.styles["Small"]
        for stop in list(p.paragraph_format.tab_stops):
            del stop
        p.paragraph_format.tab_stops.add_tab_stop(self.inches(_WIDE), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run(self.story.title + "\t")
        for kind, text in (("begin", ""), ("", "PAGE"), ("end", "")):
            r = p.add_run()
            if kind:
                r._r.append(self._element("w:fldChar", w_fldCharType=kind))
            else:
                code = self._element("w:instrText", xml_space="preserve")
                code.text = text
                r._r.append(code)

    def contents(self) -> None:
        self.doc.add_paragraph("Contents", style="Heading 1").paragraph_format.space_before = self.pt(0)
        table = self._grid(len(self.story.sections), 2, (0.45, _WIDE - 0.45), (70, 60))
        for n, s in enumerate(self.story.sections, 1):
            left, right = table.rows[n - 1].cells
            for cell in (left, right):
                self._edges(cell, bottom=self.look.line)
            self.words(self._tight(left.paragraphs[0]), str(n), colour=self.look.accent, bold=True)
            p = self._tight(right.paragraphs[0])
            link = self._element("w:hyperlink", w_anchor=f"section{n}")
            link.append(p.add_run(s.title)._r)
            p._p.append(link)

    def stats(self, items: tuple[Item, ...]) -> None:
        k = self.look
        items = items[:4]
        table = self._grid(1, len(items), [_WIDE / len(items)] * len(items), (140, 110))
        size = (
            25
            if max(len(i.title) for i in items) <= 9
            else 19
            if max(len(i.title) for i in items) <= 14
            else 15
        )
        for cell, i in zip(table.rows[0].cells, items, strict=True):
            self._edges(cell, top=k.accent, bottom=k.line)
            p = self._tight(cell.paragraphs[0], 3)
            r = p.add_run(i.title)
            r.font.name, r.font.size, r.font.color.rgb, r.bold = (
                k.display,
                self.pt(size),
                self.colour(k.accent),
                k.display != "Georgia" or None,
            )
            self.words(self._tight(cell.add_paragraph()), i.text, colour=k.soft, size=9.5)
        self._gap(14)

    def _together(self, table: Any) -> None:
        """A short table is not split over two pages."""
        if len(table.rows) <= 14:
            for row in table.rows[:-1]:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        p.paragraph_format.keep_with_next = True

    def heading(self, text: str, n: int) -> None:
        p = self.doc.add_paragraph(style="Heading 1")
        r = p.add_run(f"{n}  ")
        r.font.color.rgb = self.colour(self.look.accent)
        mark = self._element("w:bookmarkStart", w_id=str(n), w_name=f"section{n}")
        p._p.append(mark)
        p.add_run(text)
        p._p.append(self._element("w:bookmarkEnd", w_id=str(n)))

    def block(self, b: Block) -> None:
        k, doc = self.look, self.doc
        if b.kind == "text":
            self.words(doc.add_paragraph(), b.text)
        elif b.kind == "heading":
            doc.add_paragraph(b.text, style="Heading 2")
        elif b.kind == "bullets":
            for i in b.items:
                self.words(
                    doc.add_paragraph(style="List Bullet"), f"**{i.title}:** {i.text}" if i.title else i.text
                )
        elif b.kind == "cards":
            self._cards(b.items)
        elif b.kind in ("steps", "timeline"):
            self._steps(b.items, dated=b.kind == "timeline")
        elif b.kind == "stats":
            self.stats(b.items)
        elif b.kind == "table":
            self._table(b)
        elif b.kind == "chart" and b.chart:
            self._chart(b.chart)
        elif b.kind == "quote":
            table = self._grid(1, 1, (_WIDE,), (260, 340))
            cell = table.rows[0].cells[0]
            self._shade(cell, k.accent)
            r = self._tight(cell.paragraphs[0], 6 if b.title else 0).add_run(f"\u201c{bare(b.text)}\u201d")
            r.font.name, r.font.size, r.font.color.rgb = k.display, self.pt(17), self.colour(k.on_accent)
            if b.title:
                self.words(self._tight(cell.add_paragraph()), b.title, colour=k.on_accent, size=10)
            self._gap(14)
        elif b.kind == "callout":
            table = self._grid(1, 1, (_WIDE,), (190, 260))
            cell = table.rows[0].cells[0]
            self._shade(cell, mix("#ffffff", k.second, 0.14))
            self.words(self._tight(cell.paragraphs[0], 3), b.title, bold=True, size=11.5)
            self.words(self._tight(cell.add_paragraph()), b.text)
            self._gap(14)
        elif b.kind == "code":
            table = self._grid(1, 1, (_WIDE,), (150, 200))
            cell = table.rows[0].cells[0]
            self._shade(cell, "#f3f4f6")
            p = self._tight(cell.paragraphs[0])
            p.paragraph_format.line_spacing = 1.1
            r = p.add_run(b.text)
            r.font.name, r.font.size = "Consolas", self.pt(9)
            self._gap(12)

    def _cards(self, items: tuple[Item, ...]) -> None:
        k = self.look
        rows = -(-len(items) // 2)
        gap = 0.18
        wide = (_WIDE - gap) / 2
        table = self._grid(rows * 2 - 1, 3, (wide, gap, wide), (150, 190))
        for r in range(1, rows * 2 - 1, 2):
            table.rows[r].height = self.inches(0.14)
            for cell in table.rows[r].cells:
                self._tight(cell.paragraphs[0]).paragraph_format.line_spacing = self.pt(4)
        for n, i in enumerate(items):
            cell = table.rows[n // 2 * 2].cells[0 if n % 2 == 0 else 2]
            self._edges(cell, top=k.accent, left=k.line, bottom=k.line, right=k.line)
            r = self._tight(cell.paragraphs[0], 3).add_run(i.title)
            r.font.name, r.font.size, r.bold = k.display, self.pt(12), True
            self.words(self._tight(cell.add_paragraph()), i.text, colour=k.soft, size=10)
        self._gap(14)

    def _steps(self, items: tuple[Item, ...], *, dated: bool) -> None:
        k = self.look
        first = min(1.7, max(0.5, max(len(i.title) for i in items) * 0.095 + 0.2)) if dated else 0.5
        table = self._grid(len(items), 2, (first, _WIDE - first), (90, 70))
        for n, (row, i) in enumerate(zip(table.rows, items, strict=True), 1):
            left, right = row.cells
            for cell in (left, right):
                self._edges(cell, bottom=k.line if n < len(items) else "")
            r = self._tight(left.paragraphs[0]).add_run(i.title if dated else str(n))
            r.font.name, r.font.size, r.font.color.rgb, r.bold = (
                k.display,
                self.pt(12 if dated else 15),
                self.colour(k.accent),
                True,
            )
            p = self._tight(right.paragraphs[0])
            if i.title and not dated:
                p.add_run(i.title).bold = True
                p = self._tight(right.add_paragraph())
                self.words(p, i.text, colour=k.soft)
            else:
                self.words(p, i.text)
        self._together(table)
        self._gap(14)

    def _table(self, b: Block) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        k = self.look
        if b.title:
            p = self._tight(self.doc.add_paragraph(), 5, 6)
            p.paragraph_format.keep_with_next = True
            self.words(p, b.title, bold=True)
        size = 10 if len(b.head) <= 5 else 8.5
        need = [min(26, max(6, *(len(bare(r[c])) for r in (b.head, *b.rows)))) for c in range(len(b.head))]
        table = self._grid(len(b.rows) + 1, len(b.head), [_WIDE * n / sum(need) for n in need], (75, 110))
        right = [
            c > 0 and all(not r[c].strip(" -\u2013\u2014") or number(r[c]) for r in b.rows)
            for c in range(len(b.head))
        ]
        table.rows[0]._tr.get_or_add_trPr().append(self._element("w:tblHeader"))
        for r, values in enumerate((b.head, *b.rows)):
            for c, (cell, said) in enumerate(zip(table.rows[r].cells, values, strict=True)):
                self._edges(cell, bottom=k.line if r else k.accent)
                if r == 0:
                    self._shade(cell, mix("#ffffff", k.accent, 0.08))
                p = self._tight(cell.paragraphs[0])
                p.paragraph_format.line_spacing = 1.1
                if right[c]:
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                self.words(p, said, size=size, bold=r == 0 or c == 0)
        self._together(table)
        self._gap(14)

    def _chart(self, chart: Chart) -> None:
        small = charts.caption(chart)
        p = self._tight(self.doc.add_paragraph(), 0 if small else 4, 6)
        p.paragraph_format.keep_with_next = True
        self.words(p, chart.title, bold=True, size=11.5)
        if small:
            p = self._tight(self.doc.add_paragraph(), 4)
            p.paragraph_format.keep_with_next = True
            self.words(p, small, colour=self.look.soft, size=9.5)
        data, _ = charts.png(chart, self.look, 700, 3)
        self._picture(self._tight(self.doc.add_paragraph(), 14), data, _WIDE, charts.summary(chart))

    def sources(self) -> None:
        self.doc.add_paragraph("Sources", style="Heading 1")
        for n, s in enumerate(self.story.sources, 1):
            p = self.doc.add_paragraph()
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = (
                self.inches(0.35),
                self.inches(-0.35),
            )
            p.paragraph_format.tab_stops.add_tab_stop(self.inches(0.35))
            self._tight(p, 5)
            p.add_run(f"{n}\t").font.color.rgb = self.colour(self.look.soft)
            self._link(p, s.title, s.text)
            p.add_run(f"  {site(s.text)}").font.color.rgb = self.colour(self.look.soft)

    def plate(self, words: str, n: int) -> None:
        self._picture(
            self._tight(self.doc.add_paragraph(), 14, 4),
            png(cover(turn(self.cover_look, n), words, 1600, 380), 1400),
            _WIDE,
            "",
        )


def build(story: Story, *, today: date | None = None) -> bytes:
    """A long text gets a cover and a contents list; a letter or a short note stays one plain, well-set page."""
    paper = _Paper(story, today or date.today())
    long = story.words >= 260 or len(story.sections) >= 3
    if long:
        paper.front()
        if len(story.sections) >= 4:
            paper.contents()
            paper._gap(18)
        if story.stats:
            paper.stats(story.stats)
    else:
        page = paper.doc.sections[0]
        page.page_width, page.page_height = paper.inches(8.27), paper.inches(11.69)
        page.left_margin = page.right_margin = paper.inches((8.27 - _WIDE) / 2)
        title = paper.doc.add_paragraph(story.title, style="Title")
        if len(wrap(story.title, paper.look.display, 34, _WIDE * 72, True)) > 1:
            title.runs[0].font.size = paper.pt(25)
        if story.subtitle:
            paper.words(paper.doc.add_paragraph(style="Lead"), story.subtitle, colour=paper.look.soft)
        paper._foot(page)
    plates = _plates(story)
    for n, section in enumerate(story.sections, 1):
        if len(story.sections) > 1 or section.title != "Overview":
            paper.heading(section.title, n)
        if section.lead:
            paper.words(paper.doc.add_paragraph(style="Lead"), section.lead)
        if long and n in plates:
            paper.plate(section.title, plates.index(n) + 1)
        for i, b in enumerate(section.blocks):
            following = section.blocks[i + 1] if i + 1 < len(section.blocks) else None
            if (
                b.kind == "table"
                and following
                and following.chart
                and len(b.rows) > 6
                and len(b.head) == len(following.chart.series) + 1
            ):
                continue  # the chart under it shows every figure
            paper.block(b)
    if story.sources:
        paper.sources()
    out = io.BytesIO()
    paper.doc.save(out)
    return out.getvalue()
