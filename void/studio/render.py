"""Any file as a page to look at inside VOID: slides as slides, Word as paper, workbooks as sheets.

Nothing in a file is run. Text is escaped, pictures are embedded, and the page may load nothing from outside.
A web page made by VOID is not touched here: the desktop shows it as it is, in a sandbox.
"""

from __future__ import annotations

import base64
import csv
import html
import io
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from void.studio import charts, sheet, site
from void.studio.look import LOOKS, contrast
from void.studio.page import _LOCK
from void.studio.page import inline as _inline
from void.studio.story import Chart, Series, from_markdown

PICTURES = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
    ".webp": "webp",
    ".bmp": "bmp",
    ".ico": "x-icon",
    ".avif": "avif",
}
FILMS = {".mp4": "mp4", ".webm": "webm"}
_MOST = 400_000
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_WD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

_CSS = """
*{box-sizing:border-box;margin:0}
:root{color-scheme:dark}
body{background:#0b0b0c;color:#e9e8e3;font:15px/1.6 "Segoe UI",system-ui,sans-serif;overflow-wrap:break-word}
.slides{padding:18px;display:grid;gap:18px;justify-items:center}
.slide{position:relative;width:min(100%,1400px);container-type:inline-size;overflow:hidden;border-radius:6px;box-shadow:0 0 0 1px #242427}
.slide>*{position:absolute}
.slide .t{white-space:pre-wrap;overflow-wrap:break-word;display:flex;flex-direction:column;line-height:1.2}
.slide table{border-collapse:collapse;width:100%;height:100%;table-layout:fixed}
.slide td{overflow:hidden}
.slide svg{width:100%;height:100%}
.slide a,.doc a{color:inherit}
.count{color:#8d8c86;font-size:13px;justify-self:start}
.doc{background:#fff;color:#1d2024;width:min(100% - 36px,820px);margin:18px auto;padding:clamp(28px,8%,76px);border-radius:4px;font-size:15px;color-scheme:light}
.doc p{margin:0 0 .7em}.doc h1{font-size:30px;line-height:1.15;margin:1.2em 0 .45em}.doc h2{font-size:22px;line-height:1.2;margin:1.2em 0 .4em}
.doc h3{font-size:17px;margin:1.1em 0 .35em}.doc .title{font-size:38px;line-height:1.1;margin:0 0 .4em}
.doc img{max-width:100%;height:auto;display:block}.doc .full{width:calc(100% + 2 * var(--in));margin:0 calc(-1 * var(--in));max-width:none}
.doc table{border-collapse:collapse;width:100%;margin:0 0 1.1em}.doc td{padding:7px 10px;vertical-align:top}.doc td p{margin:0 0 .2em}
.doc ul,.doc ol{margin:0 0 .8em;padding-left:1.5em}
.tabs{position:sticky;top:0;z-index:4;display:flex;gap:4px;padding:10px 12px;background:#0b0b0c;border-bottom:1px solid #242427;overflow-x:auto}
.tabs button{font:500 13.5px/1 "Segoe UI",sans-serif;color:#a3a29b;background:none;border:1px solid transparent;border-radius:7px;padding:9px 13px;cursor:pointer;white-space:nowrap}
.tabs button[aria-selected=true]{color:#f4f3ee;background:#1a1a1d;border-color:#2e2e32}
.tabs button:focus-visible{outline:2px solid #e9e8e3}
.grid{overflow:auto;max-height:calc(100vh - 56px)}
.grid table{border-collapse:separate;border-spacing:0;font-size:14px;line-height:1.4;background:#fff;color:#1d232b;color-scheme:light}
.grid th{position:sticky;background:#f0f1f3;color:#6b7280;font-weight:500;font-size:12px;border-right:1px solid #dcdee2;border-bottom:1px solid #dcdee2;padding:4px 8px;text-align:center;z-index:1}
.grid thead th{top:0;z-index:2}.grid tbody th{left:0;min-width:38px}
.grid td{padding:6px 10px;border-right:1px solid #eceef1;border-bottom:1px solid #eceef1;max-width:440px;vertical-align:middle}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(420px,100%),1fr));gap:16px;padding:18px}
.figs figure{background:#fff;border-radius:10px;padding:20px;color-scheme:light}.figs figcaption{color:#1d232b;font-weight:600;margin-bottom:12px}
.figs svg{width:100%;height:auto;display:block;font-family:"Segoe UI",sans-serif}
.read{width:min(100% - 44px,740px);margin:0 auto;padding:44px 0 70px;font-size:16.5px;line-height:1.7}
.read h1{font-size:32px;line-height:1.15;margin-bottom:.6em}.read h2{font-size:23px;margin:1.7em 0 .5em}.read h3{font-size:18px;margin:1.4em 0 .4em}
.read p,.read ul,.read ol,.read table,.read blockquote,.read pre{margin-bottom:1em}.read ul,.read ol{padding-left:1.4em}
.read a{color:inherit;text-underline-offset:3px}.read blockquote{padding:14px 20px;background:#161618;border-radius:8px}
.read table{border-collapse:collapse;width:100%;font-size:15px}.read th,.read td{text-align:left;padding:9px 12px;border-bottom:1px solid #2a2a2d;vertical-align:top}
.plain{white-space:pre-wrap}
.code{font:13.5px/1.65 Consolas,"SF Mono",Menlo,monospace;tab-size:4;padding:18px 0 50px;overflow-x:auto}
.code .l{display:grid;grid-template-columns:62px minmax(0,1fr);white-space:pre-wrap}
.code .l::before{content:attr(data-n);color:#56555a;text-align:right;padding-right:20px;user-select:none}
.shot{min-height:100vh;display:grid;place-items:center;padding:20px;background:repeating-conic-gradient(#111113 0 25%,#0c0c0d 0 50%) 0 0/28px 28px}
.shot img{max-width:100%;height:auto;border-radius:4px}
.none{min-height:100vh;display:grid;place-content:center;text-align:center;gap:8px;color:#a3a29b;padding:30px}.none b{color:#f4f3ee;font-size:18px}
"""
_TABS = """
const t=[...document.querySelectorAll('.tabs button')],p=[...document.querySelectorAll('[data-tab]')];
t.forEach((b,i)=>b.addEventListener('click',()=>{t.forEach((x,k)=>x.setAttribute('aria-selected',k===i));p.forEach((x,k)=>{x.hidden=k!==i})}));
"""


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _page(body: str, title: str, *, script: str = "", css: str = "") -> str:
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{_LOCK}"><title>{_esc(title)}</title><style>{_CSS}{css}</style></head>'
        f"<body>{body}{f'<script>{script}</script>' if script else ''}</body></html>"
    )


def _data(blob: bytes, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(blob).decode()}"


def render(path: Path) -> str:
    """The file as a page. Raises OSError when it cannot be read; a damaged file says so on the page."""
    suffix, name = path.suffix.lower(), path.name
    if suffix in {".html", ".htm"}:
        return site.whole(path)
    make = {
        ".pptx": _slides,
        ".docx": _paper,
        ".xlsx": _book,
        ".xlsm": _book,
        ".csv": _csv,
        ".tsv": _csv,
        ".pdf": _pdf,
        ".md": _markdown,
        ".svg": _drawing,
    }.get(suffix)
    path.stat()
    if suffix in PICTURES:
        make = _picture
    elif suffix in FILMS:
        make = _film
    try:
        if make:
            return make(path)
        return _text(path)
    except OSError:
        raise
    except Exception as exc:
        return none(name, f"This file could not be read ({type(exc).__name__}). It may be damaged.")


def none(name: str, why: str) -> str:
    return _page(f'<div class="none"><b>{_esc(name)}</b><span>{_esc(why)}</span></div>', name)


# PowerPoint


class _Deck:
    def __init__(self, path: Path) -> None:
        from pptx import Presentation
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT

        self.show = Presentation(str(path))
        self.wide, self.tall = (
            float(self.show.slide_width or 12192000),
            float(self.show.slide_height or 6858000),
        )
        self.hues: dict[str, str] = {}
        try:
            xml = self.show.slide_master.part.part_related_by(RT.THEME).blob.decode("utf-8", "replace")
            for name, inside in re.findall(
                r"<a:(dk1|lt1|dk2|lt2|accent\d|hlink|folHlink)>(.*?)</a:\1>", xml, re.S
            ):
                if m := re.search(r'(?:lastClr|srgbClr val)="([0-9A-Fa-f]{6})"', inside):
                    self.hues[name] = f"#{m[1]}"
        except KeyError:
            pass
        self.hues |= {
            "tx1": self.hues.get("dk1", "#000000"),
            "bg1": self.hues.get("lt1", "#ffffff"),
            "tx2": self.hues.get("dk2", "#333333"),
            "bg2": self.hues.get("lt2", "#eeeeee"),
        }

    def colour(self, holder: Any) -> str:
        """The colour of a `solidFill`-like element, with its see-through share."""
        if holder is None:
            return ""
        for el in holder.iter():
            hue = ""
            if el.tag == _A + "srgbClr":
                hue = "#" + el.get("val", "000000")
            elif el.tag == _A + "schemeClr":
                hue = self.hues.get(el.get("val", ""), "")
            elif el.tag == _A + "sysClr":
                hue = "#" + el.get("lastClr", "000000")
            if hue:
                alpha = el.find(_A + "alpha")
                return hue + (
                    f"{round(int(alpha.get('val', '100000')) / 100000 * 255):02x}"
                    if alpha is not None
                    else ""
                )
        return ""

    def fill(self, props: Any) -> str:
        if props is None:
            return ""
        if (g := props.find(_A + "gradFill")) is not None:
            stops = ",".join(
                f"{self.colour(s)} {int(s.get('pos', '0')) / 1000:g}%" for s in g.iter(_A + "gs")
            )
            lin = g.find(_A + "lin")
            turn = int(lin.get("ang", "0")) / 60000 + 90 if lin is not None else 180
            return f"background:linear-gradient({turn:g}deg,{stops});"
        solid = self.colour(props.find(_A + "solidFill"))
        return f"background:{solid};" if solid else ""

    def at(self, s: Any, box: tuple[float, float, float, float]) -> str:
        """Place in percent of the slide; `box` maps a group's own space onto it."""
        dx, dy, sx, sy = box
        x, y, w, h = (float(v or 0) for v in (s.left, s.top, s.width, s.height))
        style = f"left:{(dx + x * sx) / self.wide * 100:.3f}%;top:{(dy + y * sy) / self.tall * 100:.3f}%;width:{w * sx / self.wide * 100:.3f}%;height:{h * sy / self.tall * 100:.3f}%;"
        turn = float(getattr(s, "rotation", 0) or 0)
        return style + (f"transform:rotate({turn:g}deg);" if turn else "")

    def size(self, points: float) -> str:
        return f"{points * 12700 / self.wide * 100:.3f}cqw"

    def words(self, frame: Any, base: float, ink: str) -> str:
        out = []
        for p in frame.paragraphs:
            align = {1: "left", 2: "center", 3: "right", 4: "justify"}.get(int(p.alignment or 1), "left")
            inside = []
            for r in p.runs:
                f = r.font
                hue = (
                    self.colour(r._r.find(_A + "rPr/" + _A + "solidFill"))
                    if r._r.find(_A + "rPr") is not None
                    else ""
                )
                css = f"font-size:{self.size(f.size.pt if f.size else base)};" + (
                    f"color:{hue};" if hue else ""
                )
                css += (
                    f"font-family:'{_esc(f.name)}','Segoe UI',sans-serif;"
                    if f.name and not f.name.startswith("+")
                    else ""
                )
                css += ("font-weight:600;" if f.bold else "") + ("font-style:italic;" if f.italic else "")
                said = f'<span style="{css}">{_esc(r.text)}</span>'
                url = r.hyperlink.address if r.hyperlink is not None else None
                if url and url.startswith(("http://", "https://")):
                    said = f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{said}</a>'
                inside.append(said)
            bullet = (
                "\u2022 "
                if p.level or (p._p.pPr is not None and p._p.pPr.find(_A + "buChar") is not None)
                else ""
            )
            lead = (
                f"line-height:{float(p.line_spacing) * 1.2:.2f};" if isinstance(p.line_spacing, float) else ""
            )
            gap = f"margin-top:{self.size(p.space_before.pt)};" if p.space_before is not None else ""
            out.append(
                f'<div style="text-align:{align};padding-left:{p.level * 1.6}em;{lead}{gap}">{bullet}{"".join(inside) or "&nbsp;"}</div>'
            )
        return f'<div style="color:{ink}">{"".join(out)}</div>'

    def shape(self, s: Any, box: tuple[float, float, float, float], ink: str) -> str:
        style = self.at(s, box)
        kind = str(s.shape_type)
        if "GROUP" in kind:
            xfrm = s._element.grpSpPr.find(_A + "xfrm")
            inner = {
                t: xfrm.find(_A + t) if xfrm is not None else None for t in ("off", "ext", "chOff", "chExt")
            }
            if any(v is None for v in inner.values()):
                return "".join(self.shape(c, box, ink) for c in s.shapes)

            def at(tag: str, key: str) -> float:
                return float(inner[tag].get(key))  # type: ignore[union-attr]

            fx = at("ext", "cx") / (at("chExt", "cx") or 1)
            fy = at("ext", "cy") / (at("chExt", "cy") or 1)
            dx = box[0] + (at("off", "x") - at("chOff", "x") * fx) * box[2]
            dy = box[1] + (at("off", "y") - at("chOff", "y") * fy) * box[3]
            return "".join(self.shape(c, (dx, dy, fx * box[2], fy * box[3]), ink) for c in s.shapes)
        if getattr(s, "has_chart", False) and s.has_chart:
            made = _native_chart(s.chart)
            look = LOOKS["signal"] if contrast(ink, "#000000") > 8 else LOOKS["ledger"]
            colours = [
                self.colour(e)
                for e in s.chart._chartSpace.iter(
                    "{http://schemas.openxmlformats.org/drawingml/2006/chart}ser"
                )
            ]
            first, second, third = (
                c[:7] if c else m for c, m in zip([*colours[:3], "", "", ""][:3], look.marks, strict=True)
            )
            marks = (first, second, third)
            from dataclasses import replace

            room = 620.0
            drawn = charts.svg(made, replace(look, marks=marks, ink=ink[:7]), room) if made else ""
            return f'<div style="{style}display:grid;align-items:center">{drawn}</div>'
        if getattr(s, "has_table", False) and s.has_table:
            return f'<div style="{style}">{self.table(s.table, ink)}</div>'
        if s._element.tag.endswith("}pic"):
            image = s.image
            return f'<img alt="{_esc(s._element.nvPicPr.cNvPr.get("descr") or "")}" style="{style}object-fit:fill" src="{_data(image.blob, image.content_type)}">'
        props = getattr(s._element, "spPr", None)
        style += self.fill(props)
        line = props.find(_A + "ln") if props is not None else None
        if props is not None and line is not None and (hue := self.colour(line.find(_A + "solidFill"))):
            style += f"border:{self.size(max(0.5, int(line.get('w', '9525')) / 12700))} solid {hue};"
        shape = props.find(_A + "prstGeom") if props is not None else None
        form = shape.get("prst") if shape is not None else ""
        if form == "ellipse":
            style += "border-radius:50%;"
        elif form == "roundRect":
            gd = shape.find(_A + "avLst/" + _A + "gd") if shape is not None else None
            share = (
                int(re.sub(r"\D", "", gd.get("fmla", "16667")) or 16667) / 100000
                if gd is not None
                else 0.1667
            )
            style += (
                f"border-radius:{self.size(share * min(float(s.width or 0), float(s.height or 0)) / 12700)};"
            )
        elif form == "triangle":
            style += "clip-path:polygon(50% 0,100% 100%,0 100%);"
        if not getattr(s, "has_text_frame", False) or not s.text_frame.text.strip():
            return f'<div style="{style}"></div>' if "background" in style or "border:" in style else ""
        frame = s.text_frame
        holder = getattr(s, "is_placeholder", False) and str(s.placeholder_format.type)
        base = 36.0 if holder and "TITLE" in holder else 20.0 if holder else 18.0
        place = {3: "center", 4: "flex-end"}.get(int(frame.vertical_anchor or 1), "flex-start")
        pad = " ".join(
            self.size(float(v or 0) / 12700)
            for v in (frame.margin_top, frame.margin_right, frame.margin_bottom, frame.margin_left)
        )
        return f'<div class="t" style="{style}justify-content:{place};padding:{pad}">{self.words(frame, base, ink)}</div>'

    def table(self, t: Any, ink: str) -> str:
        total = float(sum(c.width for c in t.columns)) or 1
        cols = "".join(f'<col style="width:{float(c.width) / total * 100:.2f}%">' for c in t.columns)
        rows = []
        for r in t.rows:
            cells = []
            for c in r.cells:
                props = c._tc.tcPr
                under = self.colour(props.find(_A + "lnB")) if props is not None else ""
                css = (
                    self.fill(props)
                    + (f"border-bottom:1px solid {under};" if under else "")
                    + f"padding:0 {self.size(float(c.margin_left or 0) / 12700)};vertical-align:middle;"
                )
                cells.append(f'<td style="{css}">{self.words(c.text_frame, 14, ink)}</td>')
            rows.append(f"<tr>{''.join(cells)}</tr>")
        return f"<table><colgroup>{cols}</colgroup>{''.join(rows)}</table>"

    def background(self, slide: Any) -> str:
        for holder in (slide, slide.slide_layout, slide.slide_layout.slide_master):
            bg = holder._element.cSld.find("{http://schemas.openxmlformats.org/presentationml/2006/main}bg")
            if bg is not None:
                for props in bg:
                    if found := self.fill(props) or (f"background:{c};" if (c := self.colour(props)) else ""):
                        return found
        return "background:#fff;"


def _native_chart(chart: Any) -> Chart | None:
    plot = chart.plots[0]
    labels = tuple(str(c) for c in plot.categories)
    series = tuple(Series(s.name, tuple(float(v or 0) for v in s.values)) for s in list(plot.series)[:3])
    if not labels or not series:
        return None
    kind = str(chart.chart_type)
    form = next(
        (
            x
            for x in re.findall(r'formatCode="?>?([^<"]+)', chart._chartSpace.xml)
            if "%" in x or any(c in x for c in "$\u20ac\u00a3\u20b9\u00a5")
        ),
        "",
    )
    unit = "%" if "%" in form else next((c for c in "$\u20ac\u00a3\u20b9\u00a5" if c in form), "")
    return Chart(
        "line"
        if "LINE" in kind or "AREA" in kind
        else "donut"
        if ("PIE" in kind or "DOUGHNUT" in kind) and len(labels) <= 3
        else "bar",
        "",
        labels,
        series,
        unit,
    )


def _slides(path: Path) -> str:
    deck = _Deck(path)
    out = []
    count = len(deck.show.slides)
    for n, slide in enumerate(deck.show.slides, 1):
        ground = deck.background(slide)
        flat = re.search(r"#[0-9A-Fa-f]{6}", ground)
        ink = deck.hues.get("dk1", "#000000")
        if flat and contrast(ink, flat[0]) < 2:
            ink = "#ffffff" if contrast("#ffffff", flat[0]) > 3 else "#111111"
        inside = "".join(deck.shape(s, (0, 0, 1, 1), ink) for s in slide.shapes)
        ratio = f"aspect-ratio:{deck.wide:.0f}/{deck.tall:.0f}"
        out.append(
            f'<span class="count">{n} of {count}</span><section class="slide" aria-label="Slide {n}" style="{ratio};{ground}">{inside}</section>'
        )
    return _page(f'<main class="slides">{"".join(out)}</main>', path.name)


# Word


def _paper(path: Path) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))

    def colour(font: Any) -> str:
        try:
            return f"#{font.color.rgb}" if font.color is not None and font.color.rgb is not None else ""
        except (AttributeError, ValueError):
            return ""

    def run(r: Any, base: Any) -> str:
        out = []
        for blip in r._r.iter(_A + "blip"):
            key = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
            if key and key in doc.part.related_parts:
                part = doc.part.related_parts[key]
                extent = next(
                    r._r.iter(
                        "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"
                    ),
                    None,
                )
                inches = int(extent.get("cx", "0")) / 914400 if extent is not None else 0
                size = (
                    ' class="full"'
                    if inches > 7.6
                    else f' style="width:{min(100.0, inches / 6.7 * 100):.1f}%"'
                    if inches
                    else ""
                )
                out.append(f'<img alt=""{size} src="{_data(part.blob, part.content_type)}">')
        text = _esc(r.text).replace("\n", "<br>").replace("\t", "&emsp;")
        if text:
            f = r.font
            css = f"font-size:{f.size.pt * 1.36:.1f}px;" if f.size else ""
            css += f"color:{hue};" if (hue := colour(f)) else ""
            css += f"font-family:'{_esc(f.name)}',serif;" if f.name else ""
            css += (
                ("font-weight:600;" if f.bold else "")
                + ("font-style:italic;" if f.italic else "")
                + ("text-decoration:underline;" if f.underline else "")
            )
            out.append(f'<span style="{css}">{text}</span>' if css else text)
        return "".join(out)

    def para(p: Any) -> str:
        from docx.text.run import Run as WordRun

        parts = []
        for child in p._p:
            if child.tag == _WD + "r":
                parts.append(run(WordRun(child, p), p))
            elif child.tag == _WD + "hyperlink":
                inside = "".join(run(WordRun(x, p), p) for x in child if x.tag == _WD + "r")
                key = child.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                url = doc.part.rels[key].target_ref if key and key in doc.part.rels else ""
                parts.append(
                    f'<a href="{_esc(url)}" target="_blank" rel="noopener noreferrer">{inside}</a>'
                    if url.startswith(("http://", "https://"))
                    else inside
                )
        said = "".join(parts)
        if not said:
            return ""
        style = p.style.name if p.style is not None else ""
        base = p.style.font if p.style is not None else None
        css = {1: "text-align:center;", 2: "text-align:right;"}.get(int(p.alignment or 0), "")
        hue = colour(base) if base is not None else ""
        css += f"color:{hue};" if hue else ""
        if base is not None and base.name:
            css += f"font-family:'{_esc(base.name)}','Segoe UI',sans-serif;"
        if base is not None and base.size and not style.startswith(("Heading", "Title")):
            css += f"font-size:{base.size.pt * 1.36:.1f}px;"
        if base is not None and base.bold is False and style.startswith(("Heading", "Title")):
            css += "font-weight:400;"
        css = f' style="{css}"' if css else ""
        if style == "Title":
            return f'<h1 class="title"{css}>{said}</h1>'
        if m := re.match(r"Heading (\d)", style):
            return f"<h{min(3, int(m[1]))}{css}>{said}</h{min(3, int(m[1]))}>"
        if style.startswith("List"):
            return f"<li{css}>{said}</li>|{'ol' if 'Number' in style else 'ul'}"
        return f"<p{css}>{said}</p>"

    def flow(items: Iterable[Any]) -> str:
        out, open_list = [], ""
        for item in items:
            made = table(item) if isinstance(item, Table) else para(item)
            kind = made.rsplit("|", 1)[1] if made.startswith("<li") else ""
            if kind != open_list:
                out.append((f"</{open_list}>" if open_list else "") + (f"<{kind}>" if kind else ""))
                open_list = kind
            out.append(made.rsplit("|", 1)[0] if kind else made)
        return "".join(out) + (f"</{open_list}>" if open_list else "")

    def table(t: Any) -> str:
        rows = []
        for row in t.rows:
            cells = []
            for c in row.cells:
                props = c._tc.tcPr
                css = ""
                shade = props.find(_WD + "shd") if props is not None else None
                if shade is not None and re.fullmatch(r"[0-9A-Fa-f]{6}", shade.get(_WD + "fill", "")):
                    css += f"background:#{shade.get(_WD + 'fill')};"
                edges = props.find(_WD + "tcBorders") if props is not None else None
                for side in edges if edges is not None else ():
                    if side.get(_WD + "val") == "single":
                        css += f"border-{side.tag.rsplit('}', 1)[1]}:1px solid #{side.get(_WD + 'color', 'cccccc')};"
                wide = f"width:{c.width / 914400 / 6.7 * 100:.1f}%;" if c.width else ""
                cells.append(f'<td style="{wide}{css}">{flow(c.iter_inner_content())}</td>')
            rows.append(f"<tr>{''.join(cells)}</tr>")
        grid = "" if t._tbl.tblPr.find(_WD + "tblInd") is not None else ' style="border:1px solid #dcdee2"'
        return f"<table{grid}>{''.join(rows)}</table>"

    body = flow(x for x in doc.iter_inner_content() if isinstance(x, Paragraph | Table))
    css = ".doc{--in:clamp(28px,8%,76px)}.doc>p:first-child:has(.full){margin-top:calc(-1 * clamp(28px,8%,76px))}"
    return _page(f'<main class="doc">{body or "<p>This document is empty.</p>"}</main>', path.name, css=css)


# Excel


def _book(path: Path) -> str:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    book, kept = load_workbook(path), load_workbook(path, data_only=True)
    tabs, panes = [], []
    for n, ws in enumerate(book.worksheets[:20]):
        known = kept[ws.title]
        worked = sheet.worked_out(ws) if ws.max_row * ws.max_column <= 60_000 else {}
        rows, columns = min(ws.max_row, 600), min(ws.max_column, 60)
        merged = {str(r).split(":")[0]: r for r in ws.merged_cells.ranges}
        covered = {c.coordinate for r in ws.merged_cells.ranges for line in ws[r.coord] for c in line} - set(
            merged
        )
        head = "".join(f"<th>{get_column_letter(c)}</th>" for c in range(1, columns + 1))
        body = []
        for r in range(1, rows + 1):
            cells = []
            for c in range(1, columns + 1):
                cell = ws.cell(row=r, column=c)
                if cell.coordinate in covered:
                    continue
                value = known[cell.coordinate].value if cell.data_type == "f" else cell.value
                if cell.data_type == "f" and value is None:
                    value = worked.get(cell.coordinate)
                css = "".join(
                    (
                        f"background:#{rgb[2:]};"
                        if cell.fill.fill_type == "solid"
                        and (rgb := str(cell.fill.fgColor.rgb))
                        and re.fullmatch(r"[0-9A-Fa-f]{8}", rgb)
                        else "",
                        f"color:#{ink[2:]};"
                        if cell.font.color is not None
                        and re.fullmatch(r"[0-9A-Fa-f]{8}", ink := str(cell.font.color.rgb))
                        else "",
                        "font-weight:600;" if cell.font.bold else "",
                        f"font-size:{cell.font.size * 1.33:.0f}px;"
                        if cell.font.size and cell.font.size > 12
                        else "",
                        "text-align:right;"
                        if cell.alignment.horizontal == "right"
                        or (cell.alignment.horizontal is None and isinstance(value, int | float))
                        else "",
                        "white-space:nowrap;" if len(str(value or "")) < 40 else "min-width:240px;",
                    )
                )
                span = (
                    f' colspan="{m.size["columns"]}" rowspan="{m.size["rows"]}"'
                    if (m := merged.get(cell.coordinate))
                    else ""
                )
                tip = f' title="{_esc(cell.value)}"' if cell.data_type == "f" else ""
                cells.append(
                    f'<td{span}{tip} style="{css}">{_esc(sheet.shown(value, cell.number_format or ""))}</td>'
                )
            body.append(f"<tr><th>{r}</th>{''.join(cells)}</tr>")
        more = (
            f'<p class="count" style="padding:14px">{ws.max_row - rows:,} more rows are in the file.</p>'
            if ws.max_row > rows
            else ""
        )
        figures = "".join(_sheet_chart(ws, c, worked) for c in ws._charts)
        tabs.append(
            f'<button type="button" role="tab" aria-selected="{"true" if n == 0 else "false"}">{_esc(ws.title)}</button>'
        )
        panes.append(
            f"<section data-tab{'' if n == 0 else ' hidden'}>{f'<div class=figs>{figures}</div>' if figures else ''}"
            f'<div class="grid"><table><thead><tr><th></th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>{more}</div></section>'
        )
    book.close()
    kept.close()
    bar = f'<div class="tabs" role="tablist">{"".join(tabs)}</div>' if len(tabs) > 1 else ""
    return _page(bar + "".join(panes), path.name, script=_TABS)


def _sheet_chart(ws: Any, chart: Any, worked: dict[str, Any]) -> str:
    """Charts VOID put beside a table are drawn again from the cells they point to."""

    def values(ref: Any) -> list[Any]:
        if ref is None or not ref.f:
            return []
        place = ref.f.rsplit("!", 1)[-1].replace("$", "")
        found = ws[place]
        line = found if isinstance(found, tuple) else ((found,),)
        return [
            worked.get(c.coordinate, c.value)
            for row in line
            for c in (row if isinstance(row, tuple) else (row,))
        ]

    try:
        series: list[Series] = []
        labels: list[str] = []
        for s in chart.series[:3]:
            name = values(s.tx.strRef)[0] if s.tx is not None and s.tx.strRef is not None else "Value"
            series.append(Series(str(name), tuple(float(v or 0) for v in values(s.val.numRef))))
            labels = [str(v) for v in values(s.cat.numRef or s.cat.strRef)] if s.cat is not None else labels
        kind = type(chart).__name__
        if not series or not labels or len({len(labels), *(len(s.values) for s in series)}) != 1:
            return ""
        made = Chart(
            "line" if "Line" in kind else "donut" if "ough" in kind and len(labels) <= 3 else "bar",
            " and ".join(s.name for s in series),
            tuple(labels),
            tuple(series),
        )
        return f"<figure><figcaption>{_esc(made.title)}</figcaption>{charts.svg(made, LOOKS['ledger'], 560)}</figure>"
    except (AttributeError, TypeError, ValueError, IndexError):
        return ""


def _csv(path: Path) -> str:
    raw = path.read_bytes()[: _MOST * 2].decode("utf-8-sig", "replace")
    try:
        dialect: Any = csv.Sniffer().sniff(raw[:4000], ",;\t|")
    except csv.Error:
        dialect = csv.excel_tab if path.suffix.lower() == ".tsv" else csv.excel
    rows = [r for r in csv.reader(io.StringIO(raw), dialect) if r]
    most = max((len(r) for r in rows), default=0)
    lines = []
    for n, r in enumerate(rows[:1000], 1):
        cells = "".join(
            f'<td style="{"font-weight:600;" if n == 1 else ""}{"text-align:right;" if n > 1 and re.fullmatch(r"[-$€£₹]?[\d,.]+%?", v.strip()) else ""}">{_esc(v)}</td>'
            for v in (*r, *[""] * (most - len(r)))
        )
        lines.append(f"<tr><th>{n}</th>{cells}</tr>")
    more = (
        f'<p class="count" style="padding:14px">{len(rows) - 1000:,} more rows are in the file.</p>'
        if len(rows) > 1000
        else ""
    )
    return _page(
        f'<div class="grid" style="max-height:100vh"><table><tbody>{"".join(lines)}</tbody></table>{more}</div>',
        path.name,
    )


# The rest


def _pdf(path: Path) -> str:
    import pypdfium2

    doc = pypdfium2.PdfDocument(str(path))
    try:
        out = []
        for n in range(min(len(doc), 60)):
            held = io.BytesIO()
            doc[n].render(scale=1.7).to_pil().convert("RGB").save(held, "JPEG", quality=84)
            out.append(
                f'<img alt="Page {n + 1}" style="width:min(100%,900px);border-radius:4px" src="{_data(held.getvalue(), "image/jpeg")}">'
            )
        more = (
            f'<span class="count">{len(doc) - 60} more pages are in the file.</span>' if len(doc) > 60 else ""
        )
        return _page(f'<main class="slides">{"".join(out)}{more}</main>', path.name)
    finally:
        doc.close()


def _picture(path: Path) -> str:
    return _page(
        f'<div class="shot"><img alt="{_esc(path.name)}" src="{_data(path.read_bytes(), "image/" + PICTURES[path.suffix.lower()])}"></div>',
        path.name,
    )


def _film(path: Path) -> str:
    return _page(
        f'<div class="shot"><video controls loop aria-label="{_esc(path.name)}" style="max-width:100%;max-height:96vh" '
        f'src="{_data(path.read_bytes(), "video/" + FILMS[path.suffix.lower()])}"></video></div>',
        path.name,
    )


def _drawing(path: Path) -> str:
    # As an image, nothing inside it can run.
    return _page(
        f'<div class="shot"><img alt="{_esc(path.name)}" style="min-width:50%" src="{_data(path.read_bytes(), "image/svg+xml")}"></div>',
        path.name,
    )


def _markdown(path: Path) -> str:
    story = from_markdown(path.stem.replace("-", " "), path.read_text("utf-8", errors="replace")[:_MOST])
    out = [f"<h1>{_esc(story.title)}</h1>"]
    if story.subtitle:
        out.append(f"<p>{_inline(story.subtitle)}</p>")
    for s in story.sections:
        if s.title != "Overview" or len(story.sections) > 1:
            out.append(f"<h2>{_esc(s.title)}</h2>")
        if s.lead:
            out.append(f"<p>{_inline(s.lead)}</p>")
        for b in s.blocks:
            if b.kind == "text":
                out.append(f"<p>{_inline(b.text)}</p>")
            elif b.kind == "heading":
                out.append(f"<h3>{_esc(b.text)}</h3>")
            elif b.kind == "table":
                rows = "".join(
                    "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in b.rows
                )
                out.append(
                    f"<table><tr>{''.join(f'<th>{_inline(h)}</th>' for h in b.head)}</tr>{rows}</table>"
                )
            elif b.kind in ("quote", "callout"):
                out.append(
                    f"<blockquote>{f'<b>{_esc(b.title)}</b><br>' if b.title else ''}{_inline(b.text)}</blockquote>"
                )
            elif b.kind == "code":
                out.append(f"<pre><code>{_esc(b.text)}</code></pre>")
            elif b.items:
                tag = "ol" if b.kind == "steps" else "ul"
                out.append(
                    f"<{tag}>"
                    + "".join(
                        f"<li>{f'<b>{_esc(i.title)}</b>: ' if i.title else ''}{_inline(i.text)}</li>"
                        for i in b.items
                    )
                    + f"</{tag}>"
                )
    if story.sources:
        out.append(
            "<h2>Sources</h2><ol>"
            + "".join(
                f'<li><a href="{_esc(s.text)}" target="_blank" rel="noopener noreferrer">{_esc(s.title)}</a></li>'
                for s in story.sources
            )
            + "</ol>"
        )
    return _page(f'<main class="read">{"".join(out)}</main>', path.name)


def _text(path: Path) -> str:
    with path.open("rb") as f:
        raw = f.read(_MOST + 1)
    if b"\x00" in raw[:4096]:
        return none(path.name, "This kind of file cannot be shown here. Open it in its own app.")
    text = raw[:_MOST].decode("utf-8-sig", "replace")
    if path.suffix.lower() in {".txt", ".log", ""}:
        return _page(f'<main class="read"><div class="plain">{_esc(text)}</div></main>', path.name)
    from pygments import lex
    from pygments.lexers import TextLexer, get_lexer_for_filename
    from pygments.styles import get_style_by_name
    from pygments.util import ClassNotFound

    if path.suffix.lower() == ".json":
        import json

        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            pass
    try:
        lexer = get_lexer_for_filename(path.name, stripnl=False)
    except ClassNotFound:
        lexer = TextLexer(stripnl=False)
    style = get_style_by_name("github-dark")
    lines = [""]
    for token, value in lex(text, lexer):
        look = style.style_for_token(token)
        css = f"color:#{look['color']};" if look["color"] else ""
        for i, piece in enumerate(value.split("\n")):
            if i:
                lines.append("")
            if piece:
                lines[-1] += f'<span style="{css}">{_esc(piece)}</span>' if css else _esc(piece)
    if lines and not lines[-1]:
        lines.pop()
    return _page(
        f'<main class="code">{"".join(f"""<div class="l" data-n="{n}"><span>{x or " "}</span></div>""" for n, x in enumerate(lines, 1))}</main>',
        path.name,
    )
