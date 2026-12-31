"""Charts, drawn once and written as SVG for a page or painted as a bitmap for a file.

Slides and workbooks get real charts of their own program instead (`deck`, `sheet`).
"""

from __future__ import annotations

import html
import io
import math
from dataclasses import dataclass
from typing import Literal

from void.studio.letters import font, width, wrap
from void.studio.look import Look, mix, rgb
from void.studio.story import Chart, bare

Point = tuple[float, float]
_SIGNS = "$\u20ac\u00a3\u20b9\u00a5"


@dataclass(frozen=True)
class Mark:
    kind: Literal["bar", "line", "area", "dot", "slice", "text", "hit"]
    points: tuple[Point, ...]
    """A bar or a hit area: two corners. A slice: the centre, then (outer, inner radius), then (from, to) in turns."""
    colour: str = ""
    size: float = 0.0
    text: str = ""
    anchor: Literal["start", "middle", "end"] = "start"
    bold: bool = False
    end: Literal["", "right", "left", "top", "bottom"] = ""
    """The end of a bar that carries the value; it is rounded, the foot stays square."""


@dataclass(frozen=True)
class Drawing:
    width: float
    height: float
    marks: tuple[Mark, ...]


def say(value: float, unit: str = "", short: bool = False) -> str:
    """A figure the way a person writes it: $1.2B, 34%, 12,400 GW."""
    size = abs(value)
    tail = ""
    if short or size >= 1e6:
        for limit, letter in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e4 if short else 1e6, "K")):
            if size >= limit:
                value, tail = value / {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}[letter], letter
                break
    digits = 0 if float(value).is_integer() or abs(value) >= 1000 else 1 if abs(value) >= 10 or tail else 2
    said = f"{value:,.{digits}f}"
    if "." in said:
        said = said.rstrip("0").rstrip(".")
    if unit in _SIGNS and unit:
        return (f"-{unit}{said[1:]}" if said.startswith("-") else unit + said) + tail
    return said + tail + (unit if unit in ("", "%", "\u00b0") or unit.startswith("\u00b0") else f" {unit}")


def _value(chart: Chart, value: float) -> str:
    """One way of writing for the whole chart: never 2.5M next to 900,000."""
    big = max(abs(v) for s in chart.series for v in s.values) >= 1e6
    return say(value, chart.unit, big)


def ticks(low: float, high: float, most: int = 5) -> list[float]:
    """Round steps that cover the figures and hold zero."""
    low, high = min(0.0, low), max(0.0, high)
    if high == low:
        high = 1.0
    raw = (high - low) / most
    power = 10.0 ** math.floor(math.log10(raw))
    step = next(power * m for m in (1, 2, 2.5, 5, 10) if power * m >= raw * 0.999)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(i * step, 10) for i in range(first, last + 1)]


def draw(chart: Chart, look: Look, room: float = 760) -> Drawing:
    marks: list[Mark] = []
    y = 4.0
    if len(chart.series) > 1:
        x = 0.0
        for i, s in enumerate(chart.series):
            wide = width(s.name, look.text, 13)
            if x and x + wide + 18 > room:
                x, y = 0.0, y + 22
            marks.append(Mark("bar", ((x, y + 3), (x + 11, y + 14)), look.marks[i], size=3))
            marks.append(Mark("text", ((x + 17, y + 13),), look.soft, 13, s.name))
            x += wide + 38
        y += 32
    if chart.kind == "donut":
        height = _donut(chart, look, room, y, marks)
    elif chart.kind == "line":
        height = _line(chart, look, room, y, marks)
    elif _short(chart, look, room):
        height = _columns(chart, look, room, y, marks)
    else:
        height = _bars(chart, look, room, y, marks)
    return Drawing(room, height, tuple(marks))


def _short(chart: Chart, look: Look, room: float) -> bool:
    slot = room / len(chart.labels)
    return len(chart.labels) <= 8 and all(width(x, look.text, 13) < slot - 10 for x in chart.labels)


def _bars(chart: Chart, k: Look, room: float, y: float, out: list[Mark]) -> float:
    many = len(chart.series)
    thick = 20.0 if many == 1 else 14.0
    names = [wrap(x, k.text, 13.5, room * 0.34)[:2] for x in chart.labels]
    left = min(room * 0.36, max(width(line, k.text, 13.5) for lines in names for line in lines) + 14)
    values = [v for s in chart.series for v in s.values]
    tip = max(width(_value(chart, v), k.text, 13, True) for v in values) + 12
    low, high = min(0.0, *values), max(0.0, *values)
    under = tip if low < 0 else 0.0
    span = room - left - tip - under
    zero = left + under + span * (-low / ((high - low) or 1))
    each = thick * many + 2 * (many - 1)
    pitch = each + (16 if many == 1 else 20)
    for r, lines in enumerate(names):
        top = y + r * pitch
        for n, line in enumerate(lines):
            shift = (n - (len(lines) - 1) / 2) * 15
            out.append(Mark("text", ((left - 14, top + each / 2 + 4.7 + shift),), k.ink, 13.5, line, "end"))
        for i, s in enumerate(chart.series):
            v = s.values[r]
            far = zero + v / ((high - low) or 1) * span
            a, b = top + i * (thick + 2), top + i * (thick + 2) + thick
            out.append(
                Mark(
                    "bar",
                    ((min(zero, far), a), (max(zero, far, min(zero, far) + 1.5), b)),
                    k.marks[i],
                    4,
                    end="right" if v >= 0 else "left",
                )
            )
            out.append(
                Mark(
                    "text",
                    ((far + (7 if v >= 0 else -7), (a + b) / 2 + 4.5),),
                    k.ink,
                    13,
                    _value(chart, v),
                    "start" if v >= 0 else "end",
                    True,
                )
            )
        out.append(Mark("hit", ((0, top - 6), (room, top + each + 6)), text=_tip(chart, r)))
    bottom = y + len(names) * pitch - (pitch - each)
    out.append(Mark("line", ((zero, y - 4), (zero, bottom + 4)), k.line, 1))
    return bottom + 8


def _scale(
    chart: Chart, k: Look, room: float, y: float, tall: float, out: list[Mark]
) -> tuple[float, float, list[float]]:
    """Gridlines with their figures. Gives back where the plot starts, and the value steps."""
    values = [v for s in chart.series for v in s.values]
    steps = ticks(min(values), max(values), 4)
    short = max(abs(v) for v in steps) >= 1e4
    said = [say(v, chart.unit if chart.unit in (*_SIGNS, "%") else "", short) for v in steps]
    left = max(width(x, k.text, 12) for x in said) + 12
    for v, text in zip(steps, said, strict=True):
        at = y + tall * (1 - (v - steps[0]) / (steps[-1] - steps[0]))
        out.append(Mark("line", ((left, at), (room, at)), k.line if v else mix(k.line, k.soft, 0.5), 1))
        out.append(Mark("text", ((left - 10, at + 4),), k.soft, 12, text, "end"))
    return left, room - left, steps


def _columns(chart: Chart, k: Look, room: float, y: float, out: list[Mark]) -> float:
    tall, many = 230.0, len(chart.series)
    y += 18
    left, span, steps = _scale(chart, k, room, y, tall, out)
    slot = span / len(chart.labels)
    thick = min(24.0, (slot * 0.72 - 2 * (many - 1)) / many)

    def at(v: float) -> float:
        return y + tall * (1 - (v - steps[0]) / (steps[-1] - steps[0]))

    room_each = slot - 8 if many == 1 else thick + 3
    fits = all(
        width(_value(chart, v), k.text, 12.5, True) < room_each for s in chart.series for v in s.values
    )
    for c, name in enumerate(chart.labels):
        middle = left + slot * (c + 0.5)
        start = middle - (thick * many + 2 * (many - 1)) / 2
        for i, s in enumerate(chart.series):
            v, x = s.values[c], start + i * (thick + 2)
            out.append(
                Mark(
                    "bar",
                    ((x, min(at(0), at(v))), (x + thick, max(at(0), at(v)))),
                    k.marks[i],
                    4,
                    end="top" if v >= 0 else "bottom",
                )
            )
            if fits:
                out.append(
                    Mark(
                        "text",
                        ((x + thick / 2, at(v) + (-7 if v >= 0 else 17)),),
                        k.ink,
                        12.5,
                        _value(chart, v),
                        "middle",
                        True,
                    )
                )
        out.append(Mark("text", ((middle, y + tall + 20),), k.soft, 13, name, "middle"))
        out.append(
            Mark(
                "hit",
                ((left + slot * c, y - 14), (left + slot * (c + 1), y + tall + 24)),
                text=_tip(chart, c),
            )
        )
    return y + tall + 30


def _line(chart: Chart, k: Look, room: float, y: float, out: list[Mark]) -> float:
    tall, count = 240.0, len(chart.labels)
    y += 14
    ends = [_value(chart, s.values[-1]) for s in chart.series]
    margin = max(width(x, k.text, 13, True) for x in ends) + 16
    left, span, steps = _scale(chart, k, room - margin, y, tall, out)
    pad = 14.0
    xs = [left + pad + (span - 2 * pad) * i / (count - 1) for i in range(count)]

    def at(v: float) -> float:
        return y + tall * (1 - (v - steps[0]) / (steps[-1] - steps[0]))

    if len(chart.series) == 1:
        points = tuple((x, at(v)) for x, v in zip(xs, chart.series[0].values, strict=True))
        out.append(Mark("area", (*points, (xs[-1], at(0)), (xs[0], at(0))), k.marks[0]))
    for i, s in enumerate(chart.series):
        out.append(Mark("line", tuple((x, at(v)) for x, v in zip(xs, s.values, strict=True)), k.marks[i], 2))
    taken: list[float] = []
    for i, s in enumerate(chart.series):
        end = at(s.values[-1])
        out.append(Mark("dot", ((xs[-1], end),), k.marks[i], 4.5))
        if all(abs(end - other) > 15 for other in taken):
            out.append(Mark("text", ((xs[-1] + 11, end + 4.5),), k.ink, 13, ends[i], bold=True))
            taken.append(end)
    every = max(
        1,
        math.ceil(max(width(x, k.text, 12.5) + 14 for x in chart.labels) / ((xs[-1] - xs[0]) / (count - 1))),
    )
    for i, name in enumerate(chart.labels):
        if (count - 1 - i) % every == 0:
            out.append(Mark("text", ((xs[i], y + tall + 20),), k.soft, 12.5, name, "middle"))
        half = (xs[1] - xs[0]) / 2
        out.append(Mark("hit", ((xs[i] - half, y - 8), (xs[i] + half, y + tall + 24)), text=_tip(chart, i)))
    return y + tall + 30


def _donut(chart: Chart, k: Look, room: float, y: float, out: list[Mark]) -> float:
    r = min(105.0, room * 0.24)
    x, middle, at = r + 6, y + r + 4, 0.0
    values = chart.series[0].values
    total = sum(values) or 1.0
    for i, v in enumerate(values):
        out.append(
            Mark("slice", ((x, middle), (r, r * 0.64), (at, at + v / total)), k.marks[i], text=_tip(chart, i))
        )
        at += v / total
    big = max(range(len(values)), key=lambda i: values[i])
    out.append(Mark("text", ((x, middle + 10),), k.ink, 28, _value(chart, values[big]), "middle", True))
    start = x + r + 34
    pitch = 46.0
    for i, (name, v) in enumerate(zip(chart.labels, values, strict=True)):
        top = middle - pitch * len(values) / 2 + pitch * i + 8
        out.append(Mark("bar", ((start, top + 3), (start + 11, top + 14)), k.marks[i], 3))
        line = wrap(name, k.text, 13.5, room - start - 24)[:1]
        out.append(Mark("text", ((start + 20, top + 13),), k.soft, 13.5, line[0] if line else name))
        out.append(Mark("text", ((start + 20, top + 32),), k.ink, 16, _value(chart, v), bold=True))
    return middle + max(r, pitch * len(values) / 2) + 8


def _tip(chart: Chart, row: int) -> str:
    many = len(chart.series) > 1
    lines = [
        f"{i}\t{s.name if many else ''}\t{_value(chart, s.values[row])}" for i, s in enumerate(chart.series)
    ]
    return "\n".join([chart.labels[row], *lines])


def summary(chart: Chart) -> str:
    """The chart in one sentence, for a screen reader."""
    first = chart.series[0]
    high, low = max(first.values), min(first.values)
    top, foot = chart.labels[first.values.index(high)], chart.labels[first.values.index(low)]
    return f"{chart.title}. Highest: {top}, {_value(chart, high)}. Lowest: {foot}, {_value(chart, low)}."


# Writing them out


def _corner(m: Mark) -> str:
    (a, b), (c, d) = m.points
    r = min(m.size, (c - a) / 2, (d - b) / 2) if not m.end else min(m.size, (d - b) / 2, (c - a) / 2, 4)
    tl, tr, br, bl = {
        "": (r, r, r, r), "right": (0, r, r, 0), "left": (r, 0, 0, r), "top": (r, r, 0, 0), "bottom": (0, 0, r, r),
    }[m.end]  # fmt: skip
    return (
        f"M{a + tl:.1f} {b:.1f}H{c - tr:.1f}Q{c:.1f} {b:.1f} {c:.1f} {b + tr:.1f}V{d - br:.1f}Q{c:.1f} {d:.1f} {c - br:.1f} {d:.1f}"
        f"H{a + bl:.1f}Q{a:.1f} {d:.1f} {a:.1f} {d - bl:.1f}V{b + tl:.1f}Q{a:.1f} {b:.1f} {a + tl:.1f} {b:.1f}Z"
    )


def _arc(m: Mark) -> list[Point]:
    (x, y), (outer, inner), (a, b) = m.points
    steps = max(2, round((b - a) * 90))
    turn = [math.tau * (a + (b - a) * i / steps) - math.pi / 2 for i in range(steps + 1)]
    return [(x + outer * math.cos(t), y + outer * math.sin(t)) for t in turn] + [
        (x + inner * math.cos(t), y + inner * math.sin(t)) for t in reversed(turn)
    ]


def svg(chart: Chart, look: Look, room: float = 760) -> str:
    made = draw(chart, look, room)
    out = [
        f'<svg viewBox="0 0 {made.width:.0f} {made.height:.0f}" role="img" aria-label="{html.escape(summary(chart), quote=True)}">'
    ]
    for m in made.marks:
        x, y = m.points[0]
        if m.kind == "bar":
            out.append(f'<path d="{_corner(m)}" fill="{m.colour}"/>')
        elif m.kind == "line":
            join = ' stroke-linejoin="round" stroke-linecap="round"' if m.size > 1 else ""
            out.append(
                f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in m.points)}" fill="none" stroke="{m.colour}" stroke-width="{m.size:g}"{join}/>'
            )
        elif m.kind == "area":
            out.append(
                f'<polygon points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in m.points)}" fill="{m.colour}" opacity="0.1"/>'
            )
        elif m.kind == "dot":
            out.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{m.size:g}" fill="{m.colour}" stroke="{look.card}" stroke-width="2"/>'
            )
        elif m.kind == "slice":
            points = " ".join(f"{a:.1f},{b:.1f}" for a, b in _arc(m))
            out.append(
                f'<polygon points="{points}" fill="{m.colour}" stroke="{look.card}" stroke-width="2" data-tip="{html.escape(m.text, quote=True)}"/>'
            )
        elif m.kind == "text":
            heavy = ' font-weight="600"' if m.bold else ""
            out.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-size="{m.size:g}" fill="{m.colour}" text-anchor="{m.anchor}"{heavy}>{html.escape(m.text)}</text>'
            )
        else:
            (a, b), (c, d) = m.points
            out.append(
                f'<rect x="{a:.1f}" y="{b:.1f}" width="{c - a:.1f}" height="{d - b:.1f}" fill="transparent" data-tip="{html.escape(m.text, quote=True)}"/>'
            )
    return "".join(out) + "</svg>"


def png(chart: Chart, look: Look, room: float = 760, scale: int = 3) -> tuple[bytes, float]:
    """The chart on its card, and how tall it is for its width."""
    from PIL import Image, ImageDraw

    made = draw(chart, look, room)
    edge = 22.0
    size = (round((made.width + 2 * edge) * scale), round((made.height + 2 * edge) * scale))
    image = Image.new("RGB", size, rgb(look.card))
    pen = ImageDraw.Draw(image)

    def to(p: Point) -> Point:
        return ((p[0] + edge) * scale, (p[1] + edge) * scale)

    for m in made.marks:
        points = [to(p) for p in m.points] if m.kind != "slice" else [to(p) for p in _arc(m)]
        if m.kind == "bar":
            (a, b), (c, d) = points
            r = min(m.size * scale, (c - a) / 2, (d - b) / 2)
            on = {
                "": (1, 1, 1, 1),
                "right": (0, 1, 1, 0),
                "left": (1, 0, 0, 1),
                "top": (1, 1, 0, 0),
                "bottom": (0, 0, 1, 1),
            }[m.end]
            pen.rounded_rectangle(
                (a, b, max(a, c - 1), max(b, d - 1)),
                r,
                fill=m.colour,
                corners=(on[0] > 0, on[1] > 0, on[2] > 0, on[3] > 0),
            )
        elif m.kind == "line":
            pen.line(points, fill=m.colour, width=max(1, round(m.size * scale)), joint="curve")
        elif m.kind == "area":
            pen.polygon(points, fill=mix(look.card, m.colour, 0.1))
        elif m.kind == "dot":
            (x, y), r = points[0], m.size * scale
            pen.ellipse(
                (x - r - 2 * scale, y - r - 2 * scale, x + r + 2 * scale, y + r + 2 * scale), fill=look.card
            )
            pen.ellipse((x - r, y - r, x + r, y + r), fill=m.colour)
        elif m.kind == "slice":
            pen.polygon(points, fill=m.colour)
            pen.line([*points, points[0]], fill=look.card, width=2 * scale)
        elif m.kind == "text":
            anchor = {"start": "ls", "middle": "ms", "end": "rs"}[m.anchor]
            pen.text(
                points[0],
                m.text,
                fill=m.colour,
                font=font(look.text, round(m.size * scale), m.bold),
                anchor=anchor,
            )
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue(), size[1] / size[0]


def caption(chart: Chart) -> str:
    """The small line under a chart's title: what its figures are."""
    if len(chart.series) == 1 and bare(chart.series[0].name).lower() not in ("value", chart.title.lower()):
        return chart.series[0].name
    return (
        f"In {chart.unit}"
        if chart.unit and chart.unit not in _SIGNS and chart.unit not in chart.title
        else ""
    )
