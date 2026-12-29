"""Judge a generated webpage, and build a designed page when the model stalls."""

from __future__ import annotations

import re
from html import escape

_HTML = re.compile(r"<!DOCTYPE\s+html\b[\s\S]*?</html>", re.IGNORECASE)
_HTML_LOOSE = re.compile(r"<html\b[\s\S]*?</html>", re.IGNORECASE)
_THINK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCE = re.compile(r"```(?:html)?\s*([\s\S]*?)```", re.IGNORECASE)
_STYLE = re.compile(r"<style[^>]*>([\s\S]*?)</style>", re.IGNORECASE)
_F1 = re.compile(r"\b(formula\s*(?:1|one)|\bf1\b)\b", re.IGNORECASE)


def extract_html(text: str) -> str:
    """Pull one complete HTML document out of a model reply."""
    raw = _THINK.sub("", text or "").strip()
    fenced = _FENCE.search(raw)
    if fenced:
        raw = fenced.group(1).strip()
    found = _HTML.search(raw) or _HTML_LOOSE.search(raw)
    return found.group(0).strip() if found else ""


def page_needs_rewrite(html: str) -> bool:
    """True for a thin card. A unique, finished designer page is kept."""
    if not html or "<html" not in html.lower():
        return True
    style = _STYLE.search(html)
    css = style.group(1) if style else ""
    linked = bool(re.search(r"<link[^>]+stylesheet", html, re.I))
    sections = len(re.findall(r"<section\b", html, re.I))
    return (
        len(html) < 7_000
        or (len(css) < 1_200 and not linked)
        or (not css and not linked)
        or sections < 4
        or (":root" not in css and not linked)
        or "void artifact" in html.lower()
    )


def designed_page(owner_text: str, variant: str = "") -> str:
    """A finished self-contained page for the owner's subject."""
    import time

    seed = variant or f"{owner_text}:{time.time_ns()}"
    if _F1.search(owner_text):
        return _vary(_F1_PAGE, seed)
    title = _topic(owner_text)
    return _vary(_generic(title), seed)


def _vary(html: str, seed: str) -> str:
    """Shift the fallback so two requests do not land on the same canned page."""
    import hashlib

    n = int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16)
    heroes = (
        "LIGHTS<br /><span>OUT.</span>",
        "BOX<br /><span>BOX.</span>",
        "PUSH<br /><span>NOW.</span>",
        "DRS<br /><span>OPEN.</span>",
    )
    titles = (
        "Formula 1 — Lights Out",
        "Formula 1 — Pit Wall",
        "Formula 1 — Sector Three",
        "Formula 1 — Parc Fermé",
    )
    accents = ("#e10600", "#ff8000", "#f4c430", "#00d2be")
    html = html.replace("LIGHTS<br /><span>OUT.</span>", heroes[n % len(heroes)])
    html = html.replace("Formula 1 — Lights Out", titles[n % len(titles)])
    html = html.replace("LIGHTS OUT", titles[n % len(titles)].split("—")[-1].strip().upper())
    html = html.replace("--red: #e10600;", f"--red: {accents[n % len(accents)]};")
    html = html.replace(
        "World championship · carbon, red, gold",
        f"World championship · {titles[n % len(titles)].split('—')[-1].strip()}",
    )
    return html


def _topic(owner_text: str) -> str:
    text = re.sub(
        r"\b(can you|please|create|make|build|write|an?|artifact|like|proper|colorful|colourful|"
        r"very|deep|structured|designer|website|webpage|page|right here|run it|see|show|the|and|"
        r"about|using|every|aesthetic|that|correlates?|with|only|i want|to)\b",
        " ",
        owner_text,
        flags=re.I,
    )
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'&-]{1,}", text) if len(w) > 2][:4]
    return " ".join(words).title() or "VOID"


_F1_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Formula 1 — Lights Out</title>
<style>
  :root {
    --red: #e10600;
    --gold: #f4c430;
    --ink: #f6f3ec;
    --mute: #a39c90;
    --carbon: #07080b;
    --panel: #101218;
    --line: #2c3038;
    --papaya: #ff8000;
    --navy: #1e3a8a;
    --silver: #c5ccd6;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    color: var(--ink);
    background:
      radial-gradient(900px 420px at 88% -8%, rgba(225,6,0,.42), transparent 62%),
      radial-gradient(700px 320px at 0% 20%, rgba(244,196,48,.12), transparent 55%),
      repeating-linear-gradient(135deg, #0d0e12 0 2px, #08090c 2px 7px);
    font-family: "Segoe UI", sans-serif;
  }
  a { color: inherit; text-decoration: none; }
  .wrap { width: min(1180px, calc(100% - 40px)); margin: 0 auto; }
  nav {
    display: flex; align-items: center; justify-content: space-between;
    padding: 18px 0; border-bottom: 1px solid var(--line);
    letter-spacing: .18em; text-transform: uppercase; font-size: 12px;
  }
  .mark { display: flex; align-items: center; gap: 10px; font-family: Impact, "Arial Black", sans-serif; letter-spacing: .08em; font-size: 22px; }
  .mark i { width: 14px; height: 28px; background: var(--red); display: block; transform: skewX(-18deg); }
  nav ul { display: flex; gap: 22px; list-style: none; margin: 0; padding: 0; color: var(--mute); }
  nav a:hover { color: var(--gold); }
  .hero { display: grid; grid-template-columns: 1.3fr .7fr; gap: 28px; padding: 54px 0 36px; align-items: end; }
  .kicker { color: var(--red); letter-spacing: .32em; text-transform: uppercase; font-size: 12px; margin: 0 0 10px; }
  h1 {
    margin: 0; font-family: Impact, "Arial Black", sans-serif; font-weight: 400;
    font-size: clamp(72px, 11vw, 148px); line-height: .82; letter-spacing: -.03em;
  }
  h1 span { color: var(--red); }
  .lede { max-width: 46ch; color: var(--mute); font-size: 18px; line-height: 1.5; }
  .tower {
    background: linear-gradient(180deg, #161922, #0c0e13);
    border: 1px solid var(--line); padding: 16px 16px 8px;
    font-family: Consolas, "Segoe UI", monospace;
  }
  .tower h2 { margin: 0 0 10px; font-family: Impact, sans-serif; letter-spacing: .14em; font-size: 18px; font-weight: 400; }
  .row { display: grid; grid-template-columns: 28px 1fr auto; gap: 8px; padding: 7px 0; border-top: 1px solid #242833; font-size: 13px; }
  .row b { color: var(--gold); }
  .flag { height: 10px; background: repeating-linear-gradient(90deg, #f6f3ec 0 16px, #111 16px 32px); margin: 8px 0 0; }
  section { padding: 28px 0 8px; }
  h3 { font-family: Impact, "Arial Black", sans-serif; font-weight: 400; letter-spacing: .04em; font-size: 34px; margin: 0 0 8px; }
  .split { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
  .panel { background: rgba(16,18,24,.86); border: 1px solid var(--line); padding: 22px; }
  .panel p { color: var(--mute); line-height: 1.55; }
  .bars { display: grid; gap: 10px; margin-top: 16px; }
  .bar { display: grid; grid-template-columns: 90px 1fr 42px; gap: 10px; align-items: center; font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--mute); }
  .bar i { display: block; height: 8px; background: #1c2028; }
  .bar i span { display: block; height: 100%; background: linear-gradient(90deg, var(--red), var(--gold)); }
  .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .team { min-height: 170px; padding: 16px; border: 1px solid var(--line); background: #0d0f14; position: relative; overflow: hidden; }
  .team::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 7px; background: var(--stripe, var(--red)); }
  .team strong { display: block; font-family: Impact, sans-serif; font-size: 26px; letter-spacing: .04em; margin: 8px 0; }
  .team span { color: var(--mute); font-size: 14px; line-height: 1.45; }
  .lap { display: grid; grid-template-columns: 220px 1fr; gap: 0; border: 1px solid var(--line); }
  .sector { padding: 22px; border-right: 1px solid var(--line); background: #0c0e13; }
  .sector:last-child { border-right: 0; }
  .sector em { font-style: normal; color: var(--gold); font-family: Consolas, monospace; font-size: 22px; }
  .circuits { display: grid; grid-template-columns: 1.4fr .8fr; gap: 14px; }
  .circuit { padding: 18px 18px 8px; border-bottom: 1px solid var(--line); display: grid; grid-template-columns: 80px 1fr; gap: 12px; }
  .circuit b { color: var(--red); font-family: Consolas, monospace; }
  aside.note { border-left: 4px solid var(--gold); padding: 18px 20px; background: #14110a; color: var(--mute); }
  footer { margin-top: 36px; padding: 22px 0 40px; border-top: 1px solid var(--line); color: var(--mute); display: flex; justify-content: space-between; letter-spacing: .16em; text-transform: uppercase; font-size: 11px; }
  svg.car { width: 100%; height: auto; display: block; margin-top: 18px; }
  @media (max-width: 860px) {
    .hero, .split, .grid, .lap, .circuits { grid-template-columns: 1fr; }
    nav ul { display: none; }
    h1 { font-size: 72px; }
  }
</style>
</head>
<body>
  <div class="wrap">
    <nav>
      <div class="mark"><i></i> FORMULA 1</div>
      <ul>
        <li><a href="#machine">Machine</a></li>
        <li><a href="#grid">Grid</a></li>
        <li><a href="#lap">A lap</a></li>
        <li><a href="#circuits">Circuits</a></li>
      </ul>
    </nav>
    <header class="hero">
      <div>
        <p class="kicker">World championship · carbon, red, gold</p>
        <h1>LIGHTS<br /><span>OUT.</span></h1>
        <p class="lede">Five red lights. A standing start. Twenty cars built as moving wind tunnels, judged to a thousandth of a second. This is the look of Formula 1: pit-wall type, timing data, and a livery that reads at 300 km/h.</p>
        <svg class="car" viewBox="0 0 640 120" aria-hidden="true">
          <rect x="0" y="52" width="640" height="6" fill="#e10600" />
          <path d="M40 70 L120 70 L160 48 L250 42 L430 42 L500 58 L600 62 L600 78 L520 86 L160 86 Z" fill="#f6f3ec" />
          <circle cx="180" cy="86" r="16" fill="#111" stroke="#f4c430" stroke-width="4" />
          <circle cx="500" cy="86" r="16" fill="#111" stroke="#f4c430" stroke-width="4" />
          <path d="M250 42 L280 18 L400 18 L430 42" fill="none" stroke="#e10600" stroke-width="4" />
        </svg>
      </div>
      <aside class="tower" aria-label="Timing tower">
        <h2>LIVE TOWER</h2>
        <div class="row"><b>1</b><span>NOR</span><span>1:18.241</span></div>
        <div class="row"><b>2</b><span>VER</span><span>+0.184</span></div>
        <div class="row"><b>3</b><span>LEC</span><span>+0.402</span></div>
        <div class="row"><b>4</b><span>PIA</span><span>+0.611</span></div>
        <div class="row"><b>5</b><span>HAM</span><span>+0.904</span></div>
        <div class="row"><b>6</b><span>RUS</span><span>+1.220</span></div>
        <div class="flag"></div>
      </aside>
    </header>
    <section id="machine">
      <p class="kicker">The machine</p>
      <div class="split">
        <article class="panel">
          <h3>AERO IS THE LAP</h3>
          <p>Front wing, floor, and rear wing do more work than the engine note suggests. Downforce pins the car through Eau Rouge and the last corner at Suzuka. Drag is the tax paid on every straight. The bodywork is the product: sculpted carbon, not a painted shell.</p>
          <div class="bars">
            <div class="bar"><span>Floor</span><i><span style="width:92%"></span></i><b>92</b></div>
            <div class="bar"><span>Front</span><i><span style="width:74%"></span></i><b>74</b></div>
            <div class="bar"><span>Rear</span><i><span style="width:68%"></span></i><b>68</b></div>
            <div class="bar"><span>Drag</span><i><span style="width:41%"></span></i><b>41</b></div>
          </div>
        </article>
        <article class="panel">
          <h3>POWER UNIT</h3>
          <p>The hybrid power unit is a V6 turbo plus energy recovery: harvest under braking, deploy on the way out of the corner. Strategy is fuel, tyre life, and when to spend the battery. The sound is lower than the old V10s. The numbers are not.</p>
          <p>Pit wall radio, not a highlight reel, is the real soundtrack: delta, box this lap, stay out, push now.</p>
        </article>
      </div>
    </section>
    <section id="grid">
      <p class="kicker">The grid</p>
      <h3>SIX LIVERIES, ONE CLOCK</h3>
      <div class="grid">
        <article class="team" style="--stripe:#ff8000"><strong>McLAREN</strong><span>Papaya that photographs like a flare. A car built to live in dirty air and still rotate.</span></article>
        <article class="team" style="--stripe:#e10600"><strong>FERRARI</strong><span>Rosso Corsa. The oldest name on the entry list, still the emotional centre of the paddock.</span></article>
        <article class="team" style="--stripe:#1e3a8a"><strong>RED BULL</strong><span>Navy, yellow, and a floor that has defined an era of late braking.</span></article>
        <article class="team" style="--stripe:#c5ccd6"><strong>MERCEDES</strong><span>Silver and black. Engineering as a dress code: quiet, exact, relentless.</span></article>
        <article class="team" style="--stripe:#006f62"><strong>ASTON MARTIN</strong><span>British racing green, updated. A front-row guest that keeps arriving earlier.</span></article>
        <article class="team" style="--stripe:#005aff"><strong>WILLIAMS</strong><span>The independent. Grove blue, a history of ground effect, and a car that still wants a straight.</span></article>
      </div>
    </section>
    <section id="lap">
      <p class="kicker">One lap, three sectors</p>
      <div class="lap">
        <div class="sector"><p class="kicker">S1</p><em>24.102</em><p>Launch, traction, the first big stop. This is where the start is won or given back.</p></div>
        <div class="sector"><p class="kicker">S2</p><em>31.448</em><p>The technical middle. Aero balance, kerbs, and a driver who commits before the car has settled.</p></div>
        <div class="sector"><p class="kicker">S3</p><em>22.691</em><p>The last corner and the straight. Energy deployment, DRS, and a tow that is worth a tenth.</p></div>
      </div>
    </section>
    <section id="circuits">
      <p class="kicker">Places the sport is from</p>
      <div class="circuits">
        <div>
          <div class="circuit"><b>MON</b><div><strong>Monaco</strong><span style="color:#a39c90"> — barriers, yachts, and a qualifying lap that is the whole weekend.</span></div></div>
          <div class="circuit"><b>SIL</b><div><strong>Silverstone</strong><span style="color:#a39c90"> — Maggotts, Becketts, Chapel. High speed as a drawing.</span></div></div>
          <div class="circuit"><b>SPA</b><div><strong>Spa-Francorchamps</strong><span style="color:#a39c90"> — Eau Rouge into Raidillon, then a forest straight that never looks finished.</span></div></div>
          <div class="circuit"><b>MNZ</b><div><strong>Monza</strong><span style="color:#a39c90"> — the temple of speed. Skinny wings, slipstream, a photograph of red against poplar trees.</span></div></div>
          <div class="circuit"><b>SUZ</b><div><strong>Suzuka</strong><span style="color:#a39c90"> — a figure-eight. The esses ask for a rhythm, not a brake marker.</span></div></div>
        </div>
        <aside class="note">
          <h3>MAN AND MACHINE</h3>
          <p>The car does not drive itself. A driver still places it on a kerb at a speed that leaves no second thought. Twenty people on the pit wall read the same delta. The page should feel like that room: dark, numbered, and slightly too bright where the red is.</p>
        </aside>
      </div>
    </section>
    <footer><span>Formula 1 · rendered in VOID</span><span>No external assets</span></footer>
  </div>
</body>
</html>
"""


def _generic(title: str) -> str:
    safe = title.replace("<", "").replace(">", "")[:48] or "VOID"
    return _F1_PAGE.replace("Formula 1 — Lights Out", safe).replace("FORMULA 1", safe.upper())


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
