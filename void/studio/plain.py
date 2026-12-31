"""A story as plain text or Markdown, set so that it reads well without any program that understands it."""

from __future__ import annotations

import textwrap
from datetime import date

from void.studio.page import site
from void.studio.story import Block, Story, bare, number

_WIDE = 78


def _wrap(text: str, first: str = "", rest: str = "") -> str:
    return textwrap.fill(
        bare(text),
        _WIDE,
        initial_indent=first,
        subsequent_indent=rest,
        break_long_words=False,
        break_on_hyphens=False,
    )


def _table(b: Block) -> list[str]:
    rows = [[bare(c) for c in r] for r in (b.head, *b.rows)]
    wide = [max(len(r[c]) for r in rows) for c in range(len(b.head))]
    if sum(wide) + 3 * (len(wide) - 1) > _WIDE:
        out: list[str] = []
        for r in rows[1:]:
            out.append(r[0])
            out += [_wrap(f"{h}: {v}", "  ", "    ") for h, v in zip(rows[0][1:], r[1:], strict=True) if v]
            out.append("")
        return out[:-1]
    right = [c > 0 and all(number(r[c]) for r in b.rows if r[c].strip()) for c in range(len(wide))]

    def line(r: list[str]) -> str:
        return "   ".join(
            v.rjust(w) if side else v.ljust(w) for v, w, side in zip(r, wide, right, strict=True)
        ).rstrip()

    return [line(rows[0]), "   ".join("-" * w for w in wide), *(line(r) for r in rows[1:])]


def text(story: Story, *, today: date | None = None) -> str:
    today = today or date.today()
    out = [_wrap(story.title.upper()), "=" * min(_WIDE, len(story.title)), f"{today.day} {today:%B %Y}", ""]
    if story.subtitle:
        out += [_wrap(story.subtitle), ""]
    if story.stats:
        wide = max(len(i.title) for i in story.stats)
        out += [_wrap(i.text, f"  {i.title.ljust(wide)}   ", " " * (wide + 5)) for i in story.stats] + [""]
    single = len(story.sections) == 1 and story.sections[0].title == "Overview"
    for n, s in enumerate(story.sections, 1):
        if not single:
            head = f"{n}. {s.title}"
            out += ["", head, "-" * min(_WIDE, len(head))]
        if s.lead:
            out += [_wrap(s.lead), ""]
        for b in s.blocks:
            if b.kind == "chart":
                continue
            if b.kind == "text":
                out.append(_wrap(b.text))
            elif b.kind == "heading":
                out.append(b.text)
                continue
            elif b.kind == "table":
                out += ([b.title, ""] if b.title else []) + _table(b)
            elif b.kind == "quote":
                out.append(_wrap(f"\u201c{b.text}\u201d", "    ", "    "))
                if b.title:
                    out.append(f"    {b.title}")
            elif b.kind == "callout":
                out.append(_wrap(f"{b.title}: {b.text}", "  | ", "  | "))
            elif b.kind == "code":
                out += [f"    {x}" for x in b.text.split("\n")]
            elif b.kind == "steps":
                out += [
                    _wrap(f"{i.title}: {i.text}" if i.title else i.text, f"  {m}. ", "     ")
                    for m, i in enumerate(b.items, 1)
                ]
            elif b.kind == "timeline":
                wide = max(len(i.title) for i in b.items)
                out += [_wrap(i.text, f"  {i.title.ljust(wide)}   ", " " * (wide + 5)) for i in b.items]
            else:
                out += [_wrap(f"{i.title}: {i.text}" if i.title else i.text, "  - ", "    ") for i in b.items]
            out.append("")
    if story.sources:
        out += ["", "Sources", "-------"]
        for n, i in enumerate(story.sources, 1):
            out += [_wrap(f"{i.title} ({site(i.text)})", f"  {n}. ", "     "), f"     {i.text}"]
    lines = "\n".join(out).split("\n")
    kept = [
        x
        for i, x in enumerate(lines)
        if x
        or (i and lines[i - 1])
        or (i > 1 and lines[i - 2] and i + 1 < len(lines) and lines[i + 1][:2].strip("0123456789."))
    ]
    return "\n".join(kept).strip() + "\n"
