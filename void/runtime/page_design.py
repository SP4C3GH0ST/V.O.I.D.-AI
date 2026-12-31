"""Take the HTML document out of a model's reply, and keep a web page file a web page."""

from __future__ import annotations

import re
from html import escape

_HTML = re.compile(r"<!DOCTYPE\s+html\b[\s\S]*?</html>", re.IGNORECASE)
_HTML_LOOSE = re.compile(r"<html\b[\s\S]*?</html>", re.IGNORECASE)
_THINK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCE = re.compile(r"```(?:html)?\s*([\s\S]*?)```", re.IGNORECASE)


def extract_html(text: str) -> str:
    """Pull one complete HTML document out of a model reply."""
    raw = _THINK.sub("", text or "").strip()
    fenced = _FENCE.search(raw)
    if fenced:
        raw = fenced.group(1).strip()
    found = _HTML.search(raw) or _HTML_LOOSE.search(raw)
    return found.group(0).strip() if found else ""


def as_page(text: str) -> str:
    """A webpage file always holds HTML. Markup is kept; anything else is shown as text, never as a broken page."""
    if re.search(r"<html\b|<!doctype", text, re.I):
        return text
    if re.search(
        r"<(body|main|header|section|article|div|h[1-6]|p|ul|table|form|canvas|svg|style)\b", text, re.I
    ):
        body = text
    else:
        body = f"<pre>{escape(text)}</pre>"
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8"><title>Page</title></head>\n'
        f"<body>\n{body}\n</body>\n</html>\n"
    )
