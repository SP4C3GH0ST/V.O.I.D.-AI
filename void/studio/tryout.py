"""Opens a finished page in the browser that comes with Windows, unseen, and tells what is wrong with it.

A page can look right as text and still do nothing: a missing bracket stops its whole script. The page has no way to
the internet here, and its own profile is thrown away afterwards.
"""

from __future__ import annotations

import html as markup
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from void.studio.pdf import browser

_LOCK = (
    "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline' blob:; "
    "style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:; worker-src blob:\">"
)
_WATCH = """<script>(() => {
  const wrong = [], name = new URLSearchParams(location.search).get("void") || "wide";
  const note = (m) => { if (wrong.length < 6) wrong.push(String(m).slice(0, 220)); };
  addEventListener("error", (e) => note(e.message ? e.message : "could not load " + (e.target.src || e.target.href)), true);
  addEventListener("unhandledrejection", (e) => note("unhandled: " + (e.reason && e.reason.message || e.reason)));
  const rgb = (c) => { const m = c.match(/[\\d.]+/g); return m ? m.map(Number) : [0, 0, 0, 0]; };
  const light = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const behind = (el) => {
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.backgroundImage !== "none" || s.opacity !== "1" || s.position === "absolute" || s.position === "fixed") return null;
      const c = rgb(s.backgroundColor), a = c.length > 3 ? c[3] : 1;
      if (a > 0.95) return c.slice(0, 3);
      if (a > 0.02) return null;
    }
    return [255, 255, 255];
  };
  setTimeout(() => {
    const edge = [], faint = [];
    for (const el of document.querySelectorAll("h1,h2,h3,h4,p,li,dt,dd,td,th,label,button,a")) {
      const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ").trim();
      const box = el.getBoundingClientRect(), s = getComputedStyle(el);
      if (text.length < 3 || box.width < 8 || box.height < 8 || s.visibility === "hidden") continue;
      const left = box.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth);
      if (left >= 0 && left < 6 && s.textAlign !== "center" && !el.closest("svg")) edge.push(text.slice(0, 40));
      const ground = behind(el), ink = rgb(s.color);
      if (ground && (ink.length < 4 || ink[3] > 0.95)) {
        const [a, b] = [light(ink.slice(0, 3)), light(ground)].sort((x, y) => y - x);
        if ((a + 0.05) / (b + 0.05) < 3) faint.push(text.slice(0, 40));
      }
    }
    parent.postMessage({ void: name, wrong, over: document.documentElement.scrollWidth - innerWidth, edge: edge.slice(0, 3), faint: faint.slice(0, 3),
      seen: (document.body.innerText || "").trim().length, drawn: document.querySelectorAll("canvas,svg,img").length }, "*");
  }, 1500);
})();</script>"""
_FRAME = """<!doctype html><html><body><script>
const got = {};
addEventListener("message", (e) => { if (e.data && e.data.void) { got[e.data.void] = e.data; document.documentElement.setAttribute("data-void-tried", JSON.stringify(got)); } });
</script><iframe src="page.html?void=wide" width="1000" height="800"></iframe><iframe src="page.html?void=narrow" width="390" height="800"></iframe></body></html>"""


def problems(page: str, *, timeout_s: float = 40.0) -> list[str]:
    """What went wrong while the page ran, in plain words. Empty when all is well or this PC has no browser."""
    app = browser()
    if app is None:
        return []
    head = _LOCK + _WATCH
    tried = (
        re.sub(r"(<head[^>]*>)", lambda m: m[1] + head, page, count=1, flags=re.I)
        if re.search(r"<head[^>]*>", page, re.I)
        else head + page
    )
    with tempfile.TemporaryDirectory(prefix="void-try-", ignore_cleanup_errors=True) as folder:
        (Path(folder) / "page.html").write_text(tried, encoding="utf-8")
        source = Path(folder) / "frame.html"
        source.write_text(_FRAME, encoding="utf-8")
        command = [
            str(app), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-background-networking", "--mute-audio", f"--user-data-dir={Path(folder) / 'profile'}", "--window-size=1440,900",
            "--virtual-time-budget=4000", "--dump-dom", source.as_uri(),
        ]  # fmt: skip
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            ran = subprocess.run(  # noqa: S603
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=timeout_s,
                check=False,
                creationflags=flags,
            )
        except subprocess.TimeoutExpired:
            return ["the page never comes to rest: a loop without an end blocks it"]
        except OSError:
            return []
    return read(ran.stdout.decode("utf-8", "replace"))


def read(dom: str) -> list[str]:
    found = re.search(r'data-void-tried="([^"]*)"', dom)
    if found is None:
        return []
    try:
        told = json.loads(markup.unescape(found[1]))
        wide, narrow = told.get("wide") or {}, told.get("narrow") or {}
    except (ValueError, AttributeError):
        return []
    out = [f"script error: {m}" for m in dict.fromkeys(wide.get("wrong") or narrow.get("wrong") or [])]
    if int(wide.get("over") or 0) > 8:
        out.append(f"at 1000 pixels wide the page is {wide['over']} pixels too wide, so it scrolls sideways")
    if int(narrow.get("over") or 0) > 8:
        out.append(
            f"on a narrow window of 390 pixels it is {narrow['over']} pixels too wide: let large type and grids shrink"
        )
    if edge := wide.get("edge"):
        out.append(
            f"text touches the edge of the window, such as \u201c{edge[0]}\u201d: give that section padding at the sides"
        )
    if faint := wide.get("faint"):
        out.append(f"text is hardly readable against its background, such as \u201c{faint[0]}\u201d")
    if wide and int(wide.get("seen") or 0) < 3 and not int(wide.get("drawn") or 0):
        out.append("the page stays empty")
    return out
