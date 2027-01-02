"""Web pages, games and small tools: written whole by the model, tried in a real browser, and mended.

Nothing is filled in from a template. When the model gives no page that works, the owner is told so.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Any

from void.control import documents
from void.runtime.base import Stage
from void.runtime.page_design import extract_html
from void.studio import tryout
from void.studio.site import split

log = logging.getLogger("void.pages")

Speak = Callable[[list[dict[str, Any]], dict[str, Any]], AsyncIterator[str]]
"""Messages and model options in, the pieces of the reply out."""

_RULES = """\
You are a designer and front-end engineer whose work people keep. Answer with one complete HTML document and nothing
else: no Markdown, no comments about it.
- One file. All CSS in one <style> in the head, all JavaScript in one <script> before </body>. No libraries, no
  external images, fonts, styles or links to a CDN: the page has no internet. Draw what you need as inline SVG, CSS or
  on a canvas.
- Take the look from the subject's own world: its materials, colours, instruments, print. Decide on one strong idea and
  carry it through. Do not use the usual cream background with a serif, a purple gradient, or rows of equal rounded
  cards with an icon in each.
- Two typefaces that are on every Windows PC, with fallbacks, for example "Bahnschrift", "Segoe UI Variable Display",
  "Georgia", "Cambria", "Sitka Heading", "Consolas", "Franklin Gothic Medium". A clear scale from large to small.
- Colours as CSS variables in :root. Text has strong contrast. One accent, used where it means something.
- It fits from 360 to 1600 pixels wide without scrolling sideways: use clamp() for large type. Every section has
  padding at its sides, and long text is at most 70 characters wide. Buttons and links have hover and focus styles.
  Respect prefers-reduced-motion.
- Real words, written for the reader. No lorem ipsum, no emoji, no invented reviews, people or figures.
- The <title> is a short name for it, 2 to 5 words."""

_PAGE = """
- It is a finished page with at least four sections that differ in layout, each saying something the others do not, and
  one memorable picture or interactive figure drawn for this subject."""

_PROGRAM = """
- It is a working program. Every button does what it says. Write the whole logic, with no stubs and no "coming soon".
- A game starts by itself or with one clear button, explains its controls in one line, can be paused and started again,
  keeps score, works with the keyboard and with mouse or touch, and gets harder with time.
- A tool shows a useful result at once with sensible first values, and says plainly when an entry is not valid.
- Run the drawing in requestAnimationFrame. Check in your head that every name you use is defined."""

_MEND = """\
Here is a page you wrote:

{html}

---
{wish}
Give back the whole page again with that done and everything else as it was. Only the HTML document."""


@dataclass(frozen=True)
class Page:
    html: str
    title: str
    problems: tuple[str, ...] = ()


def title_of(html: str, otherwise: str = "Page") -> str:
    found = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    said = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(found[1]))).strip() if found else ""
    return re.split(r"\s+[|\u2013\u2014\u00b7:-]\s+", said)[0][:60].strip() or otherwise


def wrong_with(html: str, *, program: bool) -> list[str]:
    """What can be seen without running it."""
    if not html or not re.search(r"</html>\s*$", html, re.I):
        return ["the document is cut off or missing: write a shorter one that is complete"]
    css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.I | re.S))
    code = " ".join(re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.I | re.S))
    out = []
    if len(css) < 500:
        out.append("it has hardly any styling")
    if program and len(code) < 300:
        out.append("the program itself is missing")
    if (
        not program
        and len(re.sub(r"<(style|script)\b.*?</\1>|<[^>]+>", " ", html, flags=re.I | re.S).split()) < 180
    ):
        out.append("it says too little: give every section real content")
    if re.search(
        r"""(?:src|href)=["']https?://[^"']+\.(?:js|css|png|jpe?g|webp|gif|svg|woff2?)|@import\s+(?:url\()?["']?https?:|fonts\.googleapis|cdn\.""",
        html,
        re.I,
    ):
        out.append(
            "it loads files from the internet, which it cannot reach: draw or write them in the page itself"
        )
    return out


async def write(
    speak: Speak, request: str, *, program: bool, material: str = "", now: str = "", window: int = 12_288
) -> AsyncIterator[Stage | Page]:
    """The page, tried out. `now` is the page as it stands, when the request is about changing it."""
    rules = _RULES + (_PROGRAM if program else _PAGE)
    if now:
        asked = _MEND.format(html=now, wish=f"Now I say: {request}")
    else:
        asked = request + (
            f"\n\nFacts to use, and the only figures you may give:\n\n{material}" if material else ""
        )
    best: Page | None = None
    was = now
    """The page that is to be given back whole, with something changed in it."""
    for attempt in range(3):
        html = ""
        async for piece in _spoken(speak, rules, asked, window, again=was):
            if isinstance(piece, Stage):
                yield piece
            else:
                html = piece
        found = wrong_with(html, program=program)
        if html and not found:
            yield Stage("Trying it out in a browser")
            found = await asyncio.to_thread(tryout.problems, html)
            better = await asyncio.to_thread(tryout.mended, html, found)
            if better != html:
                left = await asyncio.to_thread(tryout.problems, better)
                if len(left) < len(found):
                    html, found = better, left
        page = Page(html, title_of(html), tuple(found))
        if html and (best is None or len(page.problems) < len(best.problems)):
            best = page
        if not found:
            break
        log.info("page attempt %d: %s", attempt + 1, "; ".join(found))
        if attempt < 2:
            yield Stage("Fixing what does not work yet")
            if html and re.search(r"</html>\s*$", html, re.I):
                was = html
                asked = _MEND.format(
                    html=html,
                    wish="It has these faults:\n" + "\n".join(f"- {f}" for f in found) + "\nPut them right.",
                )
            else:
                was = ""
                asked = (
                    f"{request}\n\nYour last answer was cut off. Write a complete page in at most 450 lines."
                )
    if best is not None:
        yield best


def _room(read: int, again: int, window: int) -> tuple[int, int]:
    """How long the answer may get, and the conversation it needs, in tokens. `again`: the page that is given back.

    A longer conversation than usual makes Ollama load the whole model anew, from a slow drive for minutes. So an
    answer gets less room than it could have, as long as it surely fits.
    """
    most = min(8_400, int(again * 1.4) + 1_000) if again else 8_400
    least = int(again * 1.15) + 500 if again else 6_500
    left = window - read - 200
    most = min(most, max(left, least))
    return most, read + most + 200


async def _spoken(
    speak: Speak, rules: str, asked: str, window: int, *, again: str = ""
) -> AsyncIterator[Stage | str]:
    """The model's page as it is being written, with a line on how far it is."""
    # Three and a half characters make about one token of HTML.
    most, needs = _room(int((len(rules) + len(asked)) / 3.4), int(len(again) / 3.4), window)
    options: dict[str, Any] = {"temperature": 0.7, "num_predict": most}
    if needs > window:
        options["num_ctx"] = min(32_768, (needs // 4_096 + 1) * 4_096)
    said, shown = "", 0
    async for piece in speak(
        [{"role": "system", "content": rules}, {"role": "user", "content": asked}], options
    ):
        said += piece
        lines = said.count("\n")
        if lines >= shown + 40:
            shown = lines
            part = (
                "the script"
                if "<script" in said
                else "the page"
                if "<body" in said
                else "the styles"
                if "<style" in said
                else "the page"
            )
            yield Stage(f"Writing {part}: {lines} lines")
    html = extract_html(said)
    if not html and re.search(r"<html|<!doctype", said, re.I):
        html = said[re.search(r"<!doctype|<html", said, re.I).start() :]  # type: ignore[union-attr]
    yield html.strip()


_WISH = re.compile(
    r"^\W*(?:(?:ok(?:ay)?|now|and|also|please|can\syou|could\syou|void|hey|then)\W+)*(?:make|add|change|remove|delete|fix|use|put|increase|decrease|speed|slow|turn|move|"
    r"replace|rename|let|give|show|hide|swap|try|improve|redo|rewrite|i\swant|it\sshould|the\s\w+\sshould)\b"
    r"|\b(?:doesn'?t|does\snot|isn'?t|is\snot|not|stopped)\s(?:\w+\s)?(?:work|working|move|moving|count|counting|start|starting|show|showing|respond|responding)\b|\bbroken\b|\bbugs?\b",
    re.I,
)


def wants_change(text: str) -> bool:
    """A wish about the page made just before: "make the snake faster", "the score is not counting"."""
    from void.runtime import deliver

    return (
        len(text.split()) <= 60
        and bool(_WISH.search(text))
        and not deliver.elsewhere(text)
        and not deliver.kinds_in(text)
    )


# Saving it as a small project


def save(workspace: Path, page: Page, over: Path | None = None) -> Path:
    """Writes the files into a folder of their own, or over the page they replace. Gives back the document."""
    if over is None:
        name = documents.new_file(workspace, "artifacts", page.title, ".html").stem
        folder = workspace / "artifacts" / name
        n = 2
        while folder.exists():
            folder = folder.with_name(f"{name} ({n})")
            n += 1
        folder.mkdir(parents=True)
        over = folder / f"{name}.html"
    for name, text in split(page.html, over.name).items():
        (over.parent / name).write_text(text, encoding="utf-8")
    return over


def _slip(workspace: Path, key: str) -> Path:
    return workspace / ".stories" / (re.sub(r"[^\w-]", "_", key)[:80] + "-page.json")


def keep(workspace: Path, key: str, path: Path, *, program: bool) -> None:
    slip = _slip(workspace, key)
    slip.parent.mkdir(parents=True, exist_ok=True)
    slip.write_text(
        json.dumps({"path": path.relative_to(workspace).as_posix(), "program": program}), encoding="utf-8"
    )


def forget(workspace: Path, key: str) -> None:
    _slip(workspace, key).unlink(missing_ok=True)


def kept(workspace: Path, key: str) -> tuple[Path, bool] | None:
    """The page made last in this conversation, while it still exists."""
    try:
        told = json.loads(_slip(workspace, key).read_text("utf-8"))
        path = (workspace / told["path"]).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return (
        (path, bool(told.get("program")))
        if path.is_file() and path.is_relative_to(workspace.resolve())
        else None
    )
