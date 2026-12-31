"""A web page as a small project: one document, its styles and its script, and back to one file again."""

from __future__ import annotations

import re
from pathlib import Path


def split(html: str, name: str) -> dict[str, str]:
    """The page as its files: the document, its styles and its script. Modules stay inside, or a browser refuses them."""
    files: dict[str, str] = {}
    styles = re.findall(r"<style[^>]*>(.*?)</style>", html, re.I | re.S)
    if len(styles) == 1 and len(styles[0]) > 400:
        files["style.css"] = styles[0].strip("\n") + "\n"
        html = re.sub(
            r"<style[^>]*>.*?</style>",
            '<link rel="stylesheet" href="style.css">',
            html,
            count=1,
            flags=re.I | re.S,
        )
    scripts = [
        m
        for m in re.finditer(r"<script(?P<at>[^>]*)>(?P<code>.*?)</script>", html, re.I | re.S)
        if not re.search(r"\b(src|type)=", m["at"], re.I)
    ]
    if len(scripts) == 1 and len(scripts[0]["code"]) > 200:
        files["script.js"] = scripts[0]["code"].strip("\n") + "\n"
        html = html[: scripts[0].start()] + '<script src="script.js"></script>' + html[scripts[0].end() :]
    return {name: html, **files}


def whole(path: Path) -> str:
    """The page with its own style and script files put back in."""
    html = path.read_text(encoding="utf-8", errors="replace")

    def beside(name: str) -> str | None:
        file = (path.parent / name).resolve()
        if (
            re.match(r"[a-z]+:|//", name, re.I)
            or not file.is_relative_to(path.parent.resolve())
            or not file.is_file()
        ):
            return None
        return file.read_text(encoding="utf-8", errors="replace")

    def style(m: re.Match[str]) -> str:
        href = re.search(r"""href=["']([^"'?#]+)""", m[0], re.I)
        text = beside(href[1]) if href and "stylesheet" in m[0].lower() else None
        return m[0] if text is None else f"<style>\n{text}</style>"

    def script(m: re.Match[str]) -> str:
        text = beside(m[1])
        return m[0] if text is None else "<script>\n" + text.replace("</script", "<\\/script") + "</script>"

    html = re.sub(r"<link\b[^>]*>", style, html, flags=re.I)
    return re.sub(r"""<script\b[^>]*\bsrc=["']([^"'?#]+)["'][^>]*>\s*</script>""", script, html, flags=re.I)
