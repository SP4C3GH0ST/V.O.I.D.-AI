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
from typing import Any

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
  const clear = (ink, ground) => {
    const on = light(ground), ratio = (c) => { const [a, b] = [light(c), on].sort((x, y) => y - x); return (a + 0.05) / (b + 0.05); };
    const end = ratio([255, 255, 255]) > ratio([0, 0, 0]) ? 255 : 0;
    for (let t = 0; ; t += 0.1) {
      const c = ink.map((v) => Math.round(v + (end - v) * Math.min(t, 1)));
      if (ratio(c) >= 4.6 || t >= 1) return "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
    }
  };
  const hovers = (el, rules) => [...rules].some((r) => r.selectorText && r.selectorText.includes(":hover") && r.style.color
    ? el.matches(r.selectorText.replace(/:hover/g, "")) : r.cssRules && r.cssRules.length && hovers(el, r.cssRules));
  const path = (el) => {
    const steps = [];
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (e.id) { steps.unshift("#" + CSS.escape(e.id)); return steps.join(" > "); }
      steps.unshift(e.tagName.toLowerCase() + ":nth-child(" + ([...e.parentElement.children].indexOf(e) + 1) + ")");
    }
    return ["body", ...steps].join(" > ");
  };
  const rules = (dim) => {
    const out = new Set();
    for (const [el, color] of dim) {
      const named = el.tagName.toLowerCase() + [...el.classList].map((c) => "." + CSS.escape(c)).join("");
      const same = [...document.querySelectorAll(named)].every((e) => dim.get(e) === color);
      let over = false;
      try { over = [...document.styleSheets].some((s) => hovers(el, s.cssRules)); } catch (e) { /* not readable */ }
      out.add((same ? named : path(el)) + (over ? ":not(:hover)" : "") + " { color: " + color + " !important; }");
    }
    return [...out].slice(0, 40);
  };
  // What to change in what reaches over the right edge, and in the grid or row that it stands in.
  const slim = () => {
    const out = new Set(), name = (el) => {
      const named = el.tagName.toLowerCase() + [...el.classList].map((c) => "." + CSS.escape(c)).join("");
      return el.id ? "#" + CSS.escape(el.id) : el.classList.length ? named : path(el);
    };
    const row = (el) => {
      const d = getComputedStyle(el).display;
      if (d.includes("grid")) out.add(name(el) + " { grid-template-columns: minmax(0, 1fr) !important; }");
      else if (d.includes("flex")) out.add(name(el) + " { flex-wrap: wrap !important; }");
    };
    for (const el of document.body.querySelectorAll("*")) {
      const box = el.getBoundingClientRect(), s = getComputedStyle(el), tag = el.tagName.toLowerCase();
      if (el.closest("svg") !== null && tag !== "svg" || s.position === "fixed" || !box.width) continue;
      if (box.right <= innerWidth + 1 && el.scrollWidth <= el.clientWidth + 1 || box.right <= innerWidth + 1 && s.overflowX !== "visible") continue;
      row(el);
      if (el.parentElement !== document.body) row(el.parentElement);
      if (/^(canvas|img|svg|video)$/.test(tag)) out.add(name(el) + " { max-width: 100% !important; height: auto !important; }");
      else if (/^(table|pre)$/.test(tag)) out.add(name(el) + " { display: block; max-width: 100%; overflow-x: auto; }");
      else {
        out.add(name(el) + " { max-width: 100% !important; min-width: 0 !important; box-sizing: border-box; overflow-wrap: anywhere; white-space: normal !important; }");
        const size = parseFloat(s.fontSize);
        if (size > 28) out.add(name(el) + " { font-size: clamp(1.6rem, 9vw, " + size + "px) !important; }");
      }
    }
    return [...out].slice(0, 60);
  };
  setTimeout(() => {
    const edge = [], faint = [], dim = new Map();
    for (const el of document.querySelectorAll("h1,h2,h3,h4,p,li,dt,dd,td,th,label,button,a")) {
      const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ").trim();
      const box = el.getBoundingClientRect(), s = getComputedStyle(el);
      if (text.length < 3 || box.width < 8 || box.height < 8 || s.visibility === "hidden") continue;
      const left = box.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth);
      if (left >= 0 && left < 6 && s.textAlign !== "center" && !el.closest("svg")) edge.push(text.slice(0, 40));
      const ground = behind(el), ink = rgb(s.color);
      if (ground && (ink.length < 4 || ink[3] > 0.95)) {
        const [a, b] = [light(ink.slice(0, 3)), light(ground)].sort((x, y) => y - x);
        if ((a + 0.05) / (b + 0.05) < 3) { faint.push(text.slice(0, 40)); dim.set(el, clear(ink.slice(0, 3), ground)); }
      }
    }
    const over = document.documentElement.scrollWidth - innerWidth;
    parent.postMessage({ void: name, wrong, over, slim: over > 8 ? slim() : [], edge: edge.slice(0, 3), faint: faint.slice(0, 3), mend: rules(dim),
      seen: (document.body.innerText || "").trim().length, drawn: document.querySelectorAll("canvas,svg,img").length }, "*");
  }, 1500);
})();</script>"""
_FRAME = """<!doctype html><html><body><script>
const got = {};
addEventListener("message", (e) => { if (e.data && e.data.void) { got[e.data.void] = e.data; document.documentElement.setAttribute("data-void-tried", JSON.stringify(got)); } });
</script><iframe src="page.html?void=wide" width="1000" height="800"></iframe><iframe src="page.html?void=narrow" width="390" height="800"></iframe></body></html>"""


_FAINT = "text is hardly readable against its background"
_BROAD = "pixels too wide"


def problems(page: str, *, timeout_s: float = 40.0) -> list[str]:
    """What went wrong while the page ran, in plain words. Empty when all is well or this PC has no browser."""
    dom = _opened(page, timeout_s)
    return ["the page never comes to rest: a loop without an end blocks it"] if dom is None else read(dom)


def mended(page: str, found: list[str], *, timeout_s: float = 40.0) -> str:
    """The page with what its styles got wrong put right: text too faint to read gets the same hue lighter or darker, and
    what is too wide for a window is made to fit it.

    Done here and not by the model, which would write the whole page again and often err a second time. The caller
    tries the page out again and decides.
    """
    faint, broad = any(f.startswith(_FAINT) for f in found), any(_BROAD in f for f in found)
    head = re.search(r"</head\s*>", page, re.I)
    if not (faint or broad) or head is None:
        return page
    wide, narrow = _told(_opened(page, timeout_s) or "")
    css = ""
    if rules := [r for r in wide.get("mend") or [] if "<" not in r] if faint else []:
        css += "\n/* Text that was too faint to read */\n" + "\n".join(rules) + "\n"
    for told, width in ((wide, 1_100), (narrow, 700)):
        if rules := [r for r in told.get("slim") or [] if "<" not in r] if broad else []:
            css += (
                f"\n/* What was too wide for the window */\n@media (max-width: {width}px) {{\n"
                + "\n".join(rules)
                + "\n}\n"
            )
    if not css:
        return page
    last = page[: head.start()].lower().rfind("</style")
    if last < 0:
        last, css = head.start(), f"<style>{css}</style>\n"
    return page[:last] + css + page[last:]


def _opened(page: str, timeout_s: float) -> str | None:
    """The document after the page ran in it. None when it never came to rest."""
    app = browser()
    if app is None:
        return ""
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
            return None
        except OSError:
            return ""
    return ran.stdout.decode("utf-8", "replace")


def _told(dom: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """What the page said of itself in a wide and in a narrow window."""
    found = re.search(r'data-void-tried="([^"]*)"', dom)
    try:
        told = json.loads(markup.unescape(found[1])) if found else {}
        return told.get("wide") or {}, told.get("narrow") or {}
    except (ValueError, AttributeError):
        return {}, {}


def read(dom: str) -> list[str]:
    wide, narrow = _told(dom)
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
        out.append(f"{_FAINT}, such as \u201c{faint[0]}\u201d")
    if wide and int(wide.get("seen") or 0) < 3 and not int(wide.get("drawn") or 0):
        out.append("the page stays empty")
    return out
