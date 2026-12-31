"""Pictures made of shapes: a cover for a subject, and charts.

A picture is a list of simple shapes in a 1600-unit wide space. It is written as SVG for a page and painted with
Pillow for files that need a bitmap, so both show the same thing. Nothing is downloaded.
"""

from __future__ import annotations

import base64
import hashlib
import io
import math
import random
from dataclasses import dataclass

from void.studio.look import Look, mix, rgb

Point = tuple[float, float]


@dataclass(frozen=True)
class Shape:
    points: tuple[Point, ...]
    fill: str = ""
    stroke: str = ""
    width: float = 0.0
    alpha: float = 1.0
    radius: float = 0.0
    """More than 0: a circle around the first point."""


@dataclass(frozen=True)
class Picture:
    width: float
    height: float
    top: str
    bottom: str
    """The background runs from `top` to `bottom`."""
    shapes: tuple[Shape, ...]


def cover(look: Look, subject: str, width: float = 1600, height: float = 900) -> Picture:
    """An abstract picture of the subject, always the same one for the same words."""
    rnd = random.Random(hashlib.sha256(subject.lower().encode()).digest())  # noqa: S311 - drawing, not secrets
    make = {
        "sun": _sun, "waves": _waves, "orbit": _orbit, "network": _network, "strata": _strata,
        "cells": _cells, "city": _city, "leaves": _leaves, "speed": _speed,
    }[look.art]  # fmt: skip
    deep = mix(look.paper, look.accent, 0.10 if look.dark else 0.16)
    return Picture(width, height, look.paper, deep, tuple(make(look, rnd, width, height)))


def _ring(x: float, y: float, r: float, colour: str, width: float, alpha: float = 1.0) -> Shape:
    return Shape(((x, y),), stroke=colour, width=width, alpha=alpha, radius=r)


def _disc(x: float, y: float, r: float, colour: str, alpha: float = 1.0) -> Shape:
    return Shape(((x, y),), fill=colour, alpha=alpha, radius=r)


def _band(ys: list[Point], height: float, colour: str, alpha: float) -> Shape:
    """Everything below a line."""
    return Shape((*ys, (ys[-1][0], height + 5), (ys[0][0], height + 5)), fill=colour, alpha=alpha)


def _curve(
    rnd: random.Random, width: float, base: float, swing: float, waves: float, rough: float = 0.0
) -> list[Point]:
    a, b, c = (rnd.uniform(0, math.tau) for _ in range(3))
    out = []
    for i in range(121):
        t = i / 120
        y = math.sin(t * math.tau * waves + a) * 0.6 + math.sin(t * math.tau * waves * 2.3 + b) * 0.28
        y += math.sin(t * math.tau * waves * 5.1 + c) * 0.12 + rnd.uniform(-rough, rough)
        out.append((t * width * 1.01, base + y * swing))
    return out


def _sun(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    x, y = w * rnd.uniform(0.64, 0.76), h * rnd.uniform(0.36, 0.46)
    red, green, blue = rgb(k.accent)
    disc = k.accent if red > green and red > blue else k.third
    out = [_disc(x, y, h * r, k.third, a) for r, a in ((0.62, 0.10), (0.48, 0.14), (0.36, 0.22))]
    out += [
        _disc(x, y, h * 0.25, disc),
        _disc(x, y, h * 0.19, mix(disc, k.third if disc != k.third else k.paper, 0.4)),
    ]
    for i in range(4):
        base = h * (0.60 + i * 0.09)
        shade = mix(k.second, k.paper if k.dark else k.ink, 0.10 + 0.14 * i)
        out.append(_band(_curve(rnd, w, base, h * 0.045, 1.1 + i * 0.35), h, shade, 0.92))
    # A field of panels in front, drawn toward the horizon.
    foot, head = h * 1.02, h * 0.80
    left, step = w * 0.40, w * 0.075
    for i in range(8):
        a, b = left + i * step, left + i * step + step * 0.86
        lean = (a - w * 0.55) * 0.22
        panel = ((a, foot), (b, foot), (b - lean - step * 0.2, head), (a - lean - step * 0.1, head))
        out.append(
            Shape(panel, fill=mix(k.ink, k.second, 0.35) if not k.dark else mix(k.paper, k.second, 0.35))
        )
        for f in (1 / 3, 2 / 3):
            p = tuple(
                (q[0] + (s[0] - q[0]) * f, q[1] + (s[1] - q[1]) * f)
                for q, s in ((panel[0], panel[3]), (panel[1], panel[2]))
            )
            out.append(Shape(p, stroke=k.paper, width=2.2, alpha=0.55))
        out.append(
            Shape(
                (((a + b) / 2, foot), ((panel[2][0] + panel[3][0]) / 2, head)),
                stroke=k.paper,
                width=2.2,
                alpha=0.55,
            )
        )
    return out


def _waves(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    out = [
        _disc(w * 0.74, h * 0.30, h * 0.16, k.second, 0.95),
        _ring(w * 0.74, h * 0.30, h * 0.22, k.second, 2, 0.5),
    ]
    for i in range(9):
        t = i / 8
        colour = mix(mix(k.accent, k.third, t), k.paper, 0.62 - 0.5 * t)
        points = _curve(rnd, w, h * (0.42 + 0.07 * i), h * (0.05 + 0.012 * i), 1.0 + 0.25 * i)
        out += [
            _band(points, h, colour, 0.86),
            Shape(
                tuple(points),
                stroke=k.ink if not k.dark else mix(k.accent, k.ink, 0.5),
                width=1.6,
                alpha=0.30,
            ),
        ]
    return out


def _orbit(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    x, y = w * 0.70, h * 0.50
    out = [
        _disc(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(0.8, 2.8), k.ink, rnd.uniform(0.25, 0.9))
        for _ in range(150)
    ]
    for r in (0.60, 0.47, 0.35, 0.24):
        out.append(_ring(x, y, h * r, mix(k.accent, k.paper, 0.35), 2, 0.8))
        turn = rnd.uniform(0, math.tau)
        out.append(
            _disc(
                x + math.cos(turn) * h * r,
                y + math.sin(turn) * h * r,
                h * rnd.uniform(0.018, 0.045),
                rnd.choice([k.second, k.third, k.accent]),
            )
        )
    out += [
        _disc(x, y, h * 0.20, k.accent, 0.16),
        _disc(x, y, h * 0.145, k.accent),
        _disc(x - h * 0.035, y - h * 0.035, h * 0.10, mix(k.accent, k.ink, 0.28), 0.55),
    ]
    return out


def _network(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    nodes = [(rnd.uniform(w * 0.34, w * 1.02), rnd.uniform(-0.02 * h, h * 1.02)) for _ in range(64)]
    out: list[Shape] = []
    for i, a in enumerate(nodes):
        near = sorted(nodes, key=lambda b: (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)[1:4]
        out += [Shape((a, b), stroke=mix(k.accent, k.paper, 0.45), width=1.8, alpha=0.75) for b in near]
        if i % 9 == 0:
            out.append(Shape((a, near[0], near[1]), fill=k.accent, alpha=0.13))
    for i, (x, y) in enumerate(nodes):
        r = rnd.uniform(4, 9) if i % 7 else rnd.uniform(16, 30)
        colour = k.accent if i % 3 else rnd.choice([k.second, k.third])
        out += [_disc(x, y, r * 2.2, colour, 0.14), _disc(x, y, r, colour)]
    return out


def _strata(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    out = [_disc(w * 0.70, h * 0.34, h * 0.20, k.accent, 0.92)]
    for i in range(7):
        points: list[Point] = []
        x, base = -20.0, h * (0.44 + 0.085 * i)
        while x < w + 60:
            points.append((x, base + rnd.uniform(-1, 1) * h * 0.075 * (1 - i * 0.09)))
            x += w * rnd.uniform(0.05, 0.11)
        points.append((w + 80, base))
        out.append(
            _band(
                points,
                h,
                mix(mix(k.second, k.third, i / 6), k.paper if not k.dark else k.card, 0.55 - 0.075 * i),
                1.0,
            )
        )
    return out


def _cells(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    out: list[Shape] = []
    placed: list[tuple[float, float, float]] = []
    for _ in range(900):
        r = h * rnd.choice([0.03, 0.045, 0.06, 0.09, 0.15])
        x, y = rnd.uniform(w * 0.40, w * 1.02), rnd.uniform(0, h)
        if any((x - a) ** 2 + (y - b) ** 2 < (r + c + 7) ** 2 for a, b, c in placed):
            continue
        placed.append((x, y, r))
        colour = rnd.choice([k.accent, k.accent, k.second, k.third])
        out += [
            _disc(x, y, r, colour, 0.20),
            _ring(x, y, r, colour, 2.6, 0.9),
            _disc(x + r * 0.18, y - r * 0.12, r * 0.34, colour, 0.9),
        ]
        if len(placed) > 46:
            break
    return out


def _city(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    out = [_disc(w * 0.76, h * 0.32, h * 0.21, k.third, 0.85)]
    for row in range(3):
        x = w * (0.30 - 0.04 * row)
        while x < w * 1.02:
            wide = w * rnd.uniform(0.028, 0.06)
            tall = h * rnd.uniform(0.16, 0.52) * (1 - row * 0.22) * (0.55 + 0.6 * min(1, (x / w)))
            top = h - tall
            colour = (
                mix(k.accent, k.paper, (0.72, 0.42, 0.0)[row])
                if row < 2
                else (k.ink if not k.dark else mix(k.accent, k.paper, 0.15))
            )
            out.append(Shape(((x, h + 5), (x, top), (x + wide, top), (x + wide, h + 5)), fill=colour))
            if row == 2:
                y = top + h * 0.022
                while y < h - 12:
                    for c in range(3):
                        if rnd.random() < 0.5:
                            a = x + wide * (0.16 + c * 0.27)
                            out.append(
                                Shape(
                                    ((a, y), (a + wide * 0.14, y), (a + wide * 0.14, y + 9), (a, y + 9)),
                                    fill=k.third,
                                    alpha=0.9,
                                )
                            )
                    y += h * 0.032
            x += wide + w * rnd.uniform(0.004, 0.014)
    return out


def _leaves(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    out: list[Shape] = []
    for i in range(26):
        x, y = rnd.uniform(w * 0.42, w * 1.02), rnd.uniform(-0.05 * h, h * 1.05)
        length, turn = h * rnd.uniform(0.18, 0.40), rnd.uniform(0, math.tau)
        colour = mix(rnd.choice([k.accent, k.accent, k.second, k.third]), k.paper, rnd.uniform(0.0, 0.55))
        cos, sin = math.cos(turn), math.sin(turn)
        edge = [(t / 14 * length, math.sin(t / 14 * math.pi) ** 1.15 * length * 0.21) for t in range(15)]
        points = [*edge, *((a, -b) for a, b in reversed(edge))]
        out.append(
            Shape(
                tuple((x + a * cos - b * sin, y + a * sin + b * cos) for a, b in points),
                fill=colour,
                alpha=0.92,
            )
        )
        out.append(
            Shape(((x, y), (x + length * cos, y + length * sin)), stroke=k.paper, width=2.4, alpha=0.7)
        )
        if i % 5 == 0:
            out.append(_disc(rnd.uniform(w * 0.45, w), rnd.uniform(0, h), h * 0.018, k.third))
    return out


def _speed(k: Look, rnd: random.Random, w: float, h: float) -> list[Shape]:
    out: list[Shape] = []
    for i in range(46):
        y, tall = rnd.uniform(0, h), h * rnd.choice([0.004, 0.008, 0.016, 0.034, 0.055])
        a, b = w * rnd.uniform(0.28, 0.78), w * rnd.uniform(0.82, 1.1)
        lean = tall * 1.7
        colour = rnd.choice([k.accent, k.accent, k.second, k.third, k.ink])
        out.append(
            Shape(
                ((a, y + tall), (a + lean, y), (b + lean, y), (b, y + tall)),
                fill=colour,
                alpha=rnd.uniform(0.25, 0.95),
            )
        )
        if i % 11 == 0:
            out.append(_disc(a, y + tall / 2, tall * 0.9 + 3, colour))
    return out


# Writing them out


def svg(p: Picture, *, name: str = "", crop: str = "slice") -> str:
    """Markup to put straight into a page. `name` describes it for a screen reader; without one it is decoration."""
    key = "g" + hashlib.sha256(repr(p).encode()).hexdigest()[:8]
    label = f'role="img" aria-label="{name}"' if name else 'aria-hidden="true"'
    out = [
        f'<svg {label} viewBox="0 0 {p.width:g} {p.height:g}" preserveAspectRatio="xMidYMid {crop}" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><linearGradient id="{key}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{p.top}"/><stop offset="1" stop-color="{p.bottom}"/></linearGradient></defs>',
        f'<rect width="{p.width:g}" height="{p.height:g}" fill="url(#{key})"/>',
    ]
    for s in p.shapes:
        paint = f'fill="{s.fill or "none"}"' + (
            f' stroke="{s.stroke}" stroke-width="{s.width:g}"' if s.stroke else ""
        )
        paint += f' opacity="{s.alpha:.2f}"' if s.alpha < 1 else ""
        if s.radius:
            out.append(
                f'<circle cx="{s.points[0][0]:.1f}" cy="{s.points[0][1]:.1f}" r="{s.radius:.1f}" {paint}/>'
            )
        else:
            tag = "polygon" if s.fill else "polyline"
            out.append(f'<{tag} points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in s.points)}" {paint}/>')
    return "".join(out) + "</svg>"


def png(p: Picture, width: int = 1600) -> bytes:
    from PIL import Image, ImageDraw

    over = 2  # painted at twice the size, then made smaller: smooth edges
    scale = width * over / p.width
    size = (width * over, round(p.height * scale))
    top, bottom = rgb(p.top), rgb(p.bottom)
    ramp = Image.new("RGB", (1, 256))
    for y in range(256):
        ramp.putpixel((0, y), tuple(round(a + (b - a) * y / 255) for a, b in zip(top, bottom, strict=True)))
    image = ramp.resize(size).convert("RGBA")
    for s in p.shapes:
        layer = image if s.alpha >= 1 else Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        shade = round(255 * min(1.0, s.alpha))
        fill = (*rgb(s.fill), shade) if s.fill else None
        stroke = (*rgb(s.stroke), shade) if s.stroke else None
        line = max(1, round(s.width * scale))
        points = [(x * scale, y * scale) for x, y in s.points]
        if s.radius:
            (mid, top_), reach = points[0], s.radius * scale
            draw.ellipse(
                (mid - reach, top_ - reach, mid + reach, top_ + reach), fill=fill, outline=stroke, width=line
            )
        elif fill:
            draw.polygon(points, fill=fill)
        else:
            draw.line(points, fill=stroke, width=line, joint="curve")
        if layer is not image:
            image = Image.alpha_composite(image, layer)
    out = io.BytesIO()
    image.convert("RGB").resize((width, size[1] // over), Image.Resampling.LANCZOS).save(
        out, "PNG", optimize=True
    )
    return out.getvalue()


def data_url(data: bytes, kind: str = "png") -> str:
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
