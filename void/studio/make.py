"""One door to every format: a story goes in, a finished and checked file comes out.

A story is kept beside the files made from it, so "now as slides" or "in green" needs no new writing.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from void.studio import deck, page, paper, pdf, plain, sheet
from void.studio.story import Block, Chart, Item, Section, Series, Story, bare, from_markdown

FORMATS: dict[str, tuple[str, str]] = {
    "page": (".html", "artifact"),
    "deck": (".pptx", "slide deck"),
    "word": (".docx", "Word document"),
    "sheet": (".xlsx", "workbook"),
    "pdf": (".pdf", "PDF"),
    "text": (".txt", "text file"),
    "markdown": (".md", "Markdown file"),
}
"""What each kind is saved as, and what it is called in a sentence."""


def build(kind: str, story: Story) -> bytes:
    makers: dict[str, Callable[[], bytes]] = {
        "page": lambda: page.build(story).encode("utf-8"),
        "deck": lambda: deck.build(story),
        "word": lambda: paper.build(story),
        "sheet": lambda: sheet.build(story),
        "pdf": lambda: pdf.build(page.build(story)),
        "text": lambda: plain.text(story).encode("utf-8"),
        "markdown": lambda: markdown(story).encode("utf-8"),
    }
    return makers[kind]()


def opens(kind: str, data: bytes) -> bool:
    """Read the finished file back the way its own program would."""
    if kind == "deck":
        from pptx import Presentation

        return len(Presentation(io.BytesIO(data)).slides) > 0
    if kind == "word":
        from docx import Document

        return any(p.text.strip() for p in Document(io.BytesIO(data)).paragraphs)
    if kind == "sheet":
        from openpyxl import load_workbook

        book = load_workbook(io.BytesIO(data))
        found = bool(book.sheetnames)
        book.close()
        return found
    if kind == "pdf":
        import pypdfium2

        doc = pypdfium2.PdfDocument(data)
        pages = len(doc)
        doc.close()
        return pages > 0
    return bool(data.strip())


def write(path: Path, kind: str, story: Story) -> bool:
    """True when the file is on the disk and opens. A half-written file is never left behind."""
    data = build(kind, story)
    if not opens(kind, data):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".part")
    try:
        draft.write_bytes(data)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
    return path.read_bytes() == data


def markdown(story: Story) -> str:
    out = [f"# {story.title}", ""]
    if story.subtitle:
        out += [story.subtitle, ""]
    if story.stats:
        out += [f"- **{i.title}** {i.text}" for i in story.stats] + [""]
    for s in story.sections:
        if len(story.sections) > 1 or s.title != "Overview":
            out += [f"## {s.title}", ""]
        if s.lead:
            out += [s.lead, ""]
        for b in s.blocks:
            if b.kind == "chart":
                continue
            if b.kind == "heading":
                out.append(f"### {b.text}")
            elif b.kind == "table":
                out += [
                    f"| {' | '.join(b.head)} |",
                    f"|{'---|' * len(b.head)}",
                    *(f"| {' | '.join(r)} |" for r in b.rows),
                ]
            elif b.kind == "quote":
                out.append(f"> {b.text}" + (f" \u2014 {b.title}" if b.title else ""))
            elif b.kind == "callout":
                out.append(f"> **{b.title}**: {b.text}")
            elif b.kind == "code":
                out += ["```", b.text, "```"]
            elif b.items:
                marks = (f"{n}." if b.kind == "steps" else "-" for n in range(1, len(b.items) + 1))
                out += [
                    f"{m} **{i.title}**: {i.text}" if i.title else f"{m} {i.text}"
                    for m, i in zip(marks, b.items, strict=True)
                ]
            else:
                out.append(b.text)
            out.append("")
    if story.sources:
        out += [
            "## Sources",
            "",
            *(f"{n}. [{bare(i.title)}]({i.text})" for n, i in enumerate(story.sources, 1)),
            "",
        ]
    return "\n".join(out)


# Keeping stories


def _shelf(workspace: Path) -> Path:
    return workspace / ".stories"


def keep(workspace: Path, key: str, story: Story, **more: Any) -> None:
    folder = _shelf(workspace)
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w-]", "_", key)[:90]
    (folder / f"{name}.json").write_text(
        json.dumps({"story": asdict(story), **more}, ensure_ascii=False), encoding="utf-8"
    )
    old = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[200:]
    for path in old:
        path.unlink(missing_ok=True)


def forget(workspace: Path, key: str) -> None:
    (_shelf(workspace) / (re.sub(r"[^\w-]", "_", key)[:90] + ".json")).unlink(missing_ok=True)


def recall(workspace: Path, key: str) -> tuple[Story, dict[str, Any]] | None:
    path = _shelf(workspace) / (re.sub(r"[^\w-]", "_", key)[:90] + ".json")
    try:
        saved = json.loads(path.read_text("utf-8"))
        return _story(saved.pop("story")), saved
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _story(raw: dict[str, Any]) -> Story:
    def items(found: list[dict[str, str]]) -> tuple[Item, ...]:
        return tuple(Item(i["title"], i["text"]) for i in found)

    def chart(c: dict[str, Any] | None) -> Chart | None:
        return (
            None
            if c is None
            else Chart(
                c["kind"],
                c["title"],
                tuple(c["labels"]),
                tuple(Series(s["name"], tuple(s["values"])) for s in c["series"]),
                c["unit"],
            )
        )

    def block(b: dict[str, Any]) -> Block:
        return Block(
            b["kind"],
            b["text"],
            b["title"],
            items(b["items"]),
            tuple(b["head"]),
            tuple(tuple(r) for r in b["rows"]),
            chart(b["chart"]),
        )

    sections = [Section(s["title"], s["lead"], [block(b) for b in s["blocks"]]) for s in raw["sections"]]
    return Story(
        raw["title"],
        raw["kicker"],
        raw["subtitle"],
        items(raw["stats"]),
        sections,
        list(items(raw["sources"])),
        raw["look"],
        raw["subject"],
        bool(raw.get("tight")),
    )


def from_text(title: str, body: str, subject: str = "") -> Story:
    """A story from a text somebody else wrote, such as a model's Markdown."""
    story = from_markdown(title, body, subject=subject or title)
    if not story.sections:
        story.sections = [
            Section("Overview", "", [Block("text", text=story.subtitle or body.strip() or title)])
        ]
        story.subtitle = ""
    return story
