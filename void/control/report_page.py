"""Turn a finished cited report into one self-contained page: contents, tables, and a source list.

The report text comes from a model and from web pages, so every character is escaped and only http(s) links
survive. The page loads nothing from the network, which is what the artifact viewer's policy requires.
"""

from __future__ import annotations

import re
from datetime import datetime
from html import escape
from urllib.parse import urlsplit

_LINK = re.compile(
    r"\[([^\]\n]{1,300})\]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)|(https?://[^\s<>\"\]]+)"
)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_BULLET = re.compile(r"^\s*[-*+•]\s+(.+)$")
_NUMBER = re.compile(r"^\s*\d{1,3}[.)]\s+(.+)$")
_RULE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_DIVIDER = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_FINAL_STEP = re.compile(r"^## review[ \t]*\n+", re.M)
_ANY_STEP = re.compile(r"^## (?:research|review)[ \t]*\n+", re.M)

_STYLE = """
:root { color-scheme: dark; --accent: #ffe014; --text: #ececec; --muted: #9a9a9a; --line: #242424; }
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body { margin: 0; background: #000; color: var(--text); 
  font: 16px/1.65 "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif; }
.page { max-width: 1120px; margin: 0 auto; padding: 48px 28px 72px; }
header { border-bottom: 1px solid var(--line); padding-bottom: 24px; margin-bottom: 32px; }
h1 { margin: 0 0 12px; font-size: clamp(28px, 5vw, 44px); line-height: 1.12; text-wrap: balance; }
.facts { margin: 0; color: var(--muted); font-size: 14px; }
.layout { display: grid; gap: 40px; }
.layout > * { min-width: 0; }
nav h2, .sources h2 { font-size: 14px; color: var(--accent); margin: 0 0 10px; }
nav ol { list-style: none; margin: 0; padding: 0; font-size: 14px; }
nav li { margin: 0 0 8px; }
nav a { color: var(--muted); text-decoration: none; }
nav a:hover, nav a:focus-visible { color: var(--accent); }
article { max-width: 72ch; overflow-wrap: anywhere; }
article h2 { font-size: 25px; line-height: 1.25; margin: 44px 0 12px; }
article h3 { font-size: 19px; margin: 30px 0 8px; }
article h4 { font-size: 16px; margin: 24px 0 6px; color: var(--accent); }
article > :first-child { margin-top: 0; }
a { color: var(--accent); text-underline-offset: 3px; }
li { margin: 5px 0; }
blockquote { margin: 20px 0; padding: 2px 0 2px 18px; border-left: 1px solid var(--accent); color: #cfcfcf; }
code, pre { font-family: "Cascadia Mono", Consolas, monospace; font-size: 0.9em; }
pre, .table { overflow-x: auto; }
pre { border: 1px solid var(--line); padding: 14px; }
.table { margin: 22px 0; }
table { border-collapse: collapse; width: 100%; font-size: 15px; overflow-wrap: normal; }
th, td { text-align: left; vertical-align: top; padding: 9px 12px; border-bottom: 1px solid var(--line); }
th { color: var(--accent); font-weight: 600; }
hr { border: 0; border-top: 1px solid var(--line); margin: 32px 0; }
.sources { margin-top: 52px; padding-top: 24px; border-top: 1px solid var(--line); font-size: 14px; }
.sources li { overflow-wrap: anywhere; }
@media (min-width: 900px) {
  .layout.with-nav { grid-template-columns: 220px minmax(0, 1fr); }
  nav { position: sticky; top: 28px; align-self: start; max-height: calc(100vh - 56px); overflow-y: auto; }
}
@media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } }
@media print {
  :root { color-scheme: light; --accent: #000; --text: #000; --muted: #444; --line: #bbb; }
  body { background: #fff; } nav { display: none; } .layout.with-nav { display: block; }
}
"""


def final_text(body: str) -> str:
    """The reviewed report on its own. Earlier steps' notes would repeat the same content."""
    found = list(_FINAL_STEP.finditer(body))
    if found:
        last = body[found[-1].end() :].strip()
        if len(last) >= 80:
            return last
    return _ANY_STEP.sub("", body).strip()


def _split_url(url: str) -> tuple[str, str]:
    """A bare URL often drags sentence punctuation along."""
    clean = url.rstrip(".,;:!?*_'")
    if clean.endswith(")") and clean.count("(") < clean.count(")"):
        clean = clean[:-1]
    return clean, url[len(clean) :]


def _plain(text: str) -> str:
    safe = escape(text)
    safe = re.sub(r"`([^`]+)`", r"<code>\1</code>", safe)
    safe = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<strong>{m[1] or m[2]}</strong>", safe)
    return re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", safe)


def _inline(text: str, sources: list[str]) -> str:
    """Escaped text with links and simple emphasis. Every link is also kept for the source list."""
    out: list[str] = []
    links: list[str] = []
    at = 0
    for m in _LINK.finditer(text):
        out.append(text[at : m.start()])
        url, tail = (m[2], "") if m[2] else _split_url(m[3])
        label = _plain(m[1]) if m[1] else escape(urlsplit(url).netloc or url)
        if url not in sources:
            sources.append(url)
        links.append(
            f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>'
        )
        out.append(f"\x00{len(links) - 1}\x00{tail}")
        at = m.end()
    out.append(text[at:])
    # Emphasis is applied around the links, never inside a URL.
    return re.sub(r"\x00(\d+)\x00", lambda m: links[int(m[1])], _plain("".join(out)))


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _blocks(text: str, sources: list[str]) -> tuple[str, list[tuple[str, str]]]:
    lines = text.replace("\x00", "").replace("\r\n", "\n").split("\n")
    levels = [len(m[1]) for line in lines if (m := _HEADING.match(line))]
    top = min(levels, default=1)
    html: list[str] = []
    contents: list[tuple[str, str]] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.lstrip().startswith("```"):
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            html.append(f"<pre>{escape(chr(10).join(code))}</pre>")
        elif m := _HEADING.match(line):
            level = min(4, len(m[1]) - top + 2)
            label = _inline(m[2], sources)
            if level == 2:
                contents.append((f"s{len(contents) + 1}", re.sub(r"<[^>]+>", "", label)))
                html.append(f'<h2 id="{contents[-1][0]}">{label}</h2>')
            else:
                html.append(f"<h{level}>{label}</h{level}>")
            i += 1
        elif _RULE.match(line):
            html.append("<hr>")
            i += 1
        elif "|" in line and i + 1 < len(lines) and "|" in lines[i + 1] and _DIVIDER.match(lines[i + 1]):
            head = _cells(line)
            rows: list[list[str]] = []
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append((_cells(lines[i]) + [""] * len(head))[: len(head)])
                i += 1
            cols = "".join(f'<th scope="col">{_inline(c, sources)}</th>' for c in head)
            data = "".join(
                "<tr>" + "".join(f"<td>{_inline(c, sources)}</td>" for c in r) + "</tr>" for r in rows
            )
            html.append(
                f'<div class="table"><table><thead><tr>{cols}</tr></thead><tbody>{data}</tbody></table></div>'
            )
        elif line.lstrip().startswith(">"):
            quote: list[str] = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i].lstrip()[1:].strip())
                i += 1
            html.append(f"<blockquote><p>{_inline(' '.join(quote), sources)}</p></blockquote>")
        elif _BULLET.match(line) or _NUMBER.match(line):
            pattern, tag = (_BULLET, "ul") if _BULLET.match(line) else (_NUMBER, "ol")
            items: list[str] = []
            while i < len(lines) and (item := pattern.match(lines[i])):
                items.append(f"<li>{_inline(item[1], sources)}</li>")
                i += 1
            html.append(f"<{tag}>{''.join(items)}</{tag}>")
        else:
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not _starts_block(lines[i]):
                para.append(lines[i].strip())
                i += 1
            html.append(f"<p>{_inline(' '.join(para), sources)}</p>")
    return "\n".join(html), contents


def _starts_block(line: str) -> bool:
    return bool(
        _HEADING.match(line)
        or _BULLET.match(line)
        or _NUMBER.match(line)
        or line.lstrip().startswith((">", "```", "|"))
    )


def build(title: str, body: str, *, when: datetime | None = None) -> str:
    """The whole page as one HTML document."""
    text = final_text(body)
    heading = title.strip() or "Report"
    first = _HEADING.match(text.split("\n", 1)[0])
    if first and len(first[1]) == 1:
        # The report brought its own title. Show it once.
        heading, text = first[2], text.partition("\n")[2].strip()
    heading = re.sub(r"[*_`]", "", heading)
    sources: list[str] = []
    main, contents = _blocks(text, sources)
    words = len(re.findall(r"\w+", text))
    day = when or datetime.now()
    facts = [f"{day.day} {day:%B %Y}", f"{words:,} words", f"{max(1, round(words / 220))} min read"]
    if sources:
        facts.append(f"{len(sources)} source{'s' if len(sources) != 1 else ''}")
    nav = ""
    if len(contents) > 1:
        links = "".join(f'<li><a href="#{key}">{label}</a></li>' for key, label in contents)
        nav = f'<nav aria-label="Contents"><h2>Contents</h2><ol>{links}</ol></nav>'
    listed = ""
    if sources:
        rows = "".join(
            f'<li><a href="{escape(u, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(u)}</a></li>'
            for u in sources
        )
        listed = f'<section class="sources"><h2>Links in this report</h2><ol>{rows}</ol></section>'
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{escape(heading)}</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n<div class="page">\n'
        f'<header><h1>{escape(heading)}</h1><p class="facts">{escape(" · ".join(facts))}</p></header>\n'
        f'<div class="layout{" with-nav" if nav else ""}">{nav}<main>'
        f"<article>\n{main}\n</article>{listed}</main></div>\n"
        "</div>\n</body>\n</html>\n"
    )
