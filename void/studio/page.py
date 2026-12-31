"""A story as a designed web page: one file, no downloads, for the pane, a browser or paper."""

from __future__ import annotations

import html
import re
from datetime import date

from void.studio import charts
from void.studio.art import cover, svg
from void.studio.look import Look, choose, contrast, mix, turn
from void.studio.story import Block, Chart, Item, Section, Story, bare, number, runs

_LOCK = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:"
_STACK = {
    "Georgia": 'Georgia, "Iowan Old Style", "Times New Roman", serif',
    "Segoe UI": '"Segoe UI Variable Display", "Segoe UI", system-ui, -apple-system, "Helvetica Neue", sans-serif',
    "Bahnschrift": 'Bahnschrift, "DIN Alternate", "Segoe UI Semibold", "Arial Narrow", sans-serif',
}

_CSS = """
*{box-sizing:border-box;margin:0}
html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
body{background:var(--paper);color:var(--ink);font:17px/1.65 var(--text);-webkit-font-smoothing:antialiased;overflow-wrap:break-word}
a{color:inherit;text-decoration:underline;text-decoration-color:var(--accent);text-decoration-thickness:1.5px;text-underline-offset:3px}
a:hover{text-decoration-thickness:3px}
a:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:3px}
sup{font-size:.68em;line-height:0;margin-left:2px;font-variant-numeric:tabular-nums}sup+sup{margin-left:4px}sup a{text-decoration:none;color:var(--loud);font-weight:600}
h1,h2,h3{font-family:var(--display);line-height:1.12;text-wrap:balance;font-weight:var(--heavy);letter-spacing:var(--tight)}
p{text-wrap:pretty}
.wrap{width:min(1180px,100% - 2 * var(--edge));margin-inline:auto}
:root{--edge:clamp(20px,5vw,64px)}
.read{position:fixed;inset:0 0 auto;height:3px;background:var(--accent);transform-origin:0 0;transform:scaleX(0);z-index:9}
.hero{position:relative;overflow:hidden;isolation:isolate}
.hero .art{position:absolute;inset:0;z-index:-2}
.hero .art svg,.plate svg{width:100%;height:100%;display:block}
.hero .kick{font:600 14px/1.4 var(--text);color:var(--soft)}
.hero .kick::before{content:"";display:inline-block;width:34px;height:3px;background:var(--accent);margin-right:14px;vertical-align:middle}
.hero h1{font-size:clamp(34px,6.2vw,76px);margin:18px 0 0}
.hero .sub{font-size:clamp(17px,2vw,21px);line-height:1.55;color:var(--ink);opacity:.86;margin-top:22px;max-width:56ch}
.facts{display:flex;flex-wrap:wrap;gap:6px 26px;margin-top:30px;color:var(--soft);font-size:14.5px;list-style:none;padding:0}
.full .wrap{padding:clamp(90px,17vh,190px) 0 clamp(70px,13vh,140px)}
.full .in{max-width:min(720px,74%)}
.full::before{content:"";position:absolute;inset:0;z-index:-1;background:linear-gradient(90deg,var(--paper) 18%,color-mix(in srgb,var(--paper) 72%,transparent) 52%,transparent 86%)}
.split .wrap{display:grid;grid-template-columns:minmax(0,11fr) minmax(0,9fr);gap:clamp(28px,5vw,72px);align-items:center;padding:clamp(40px,8vh,90px) 0}
.split .art{position:relative;inset:auto;z-index:0;aspect-ratio:4/4.4;border-radius:3px 90px 3px 3px;overflow:hidden}
.split h1{font-size:clamp(34px,5vw,64px)}
.frame .wrap{padding:clamp(56px,10vh,110px) 0 0}
.frame h1{font-size:clamp(36px,7vw,88px);max-width:15ch}
.frame .art{position:relative;inset:auto;z-index:0;height:clamp(200px,38vh,400px);margin-top:clamp(30px,5vh,56px)}
.frame .low{display:grid;grid-template-columns:minmax(0,7fr) minmax(0,4fr);gap:30px;align-items:end}
.stats{display:grid;grid-template-columns:repeat(var(--n,4),minmax(0,1fr));border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.stats>div{padding:34px 26px 32px 0}
.stats>div+div{padding-left:26px;border-left:1px solid var(--line)}
.stats b{display:block;font:var(--heavy) clamp(34px,4.6vw,58px)/1.05 var(--display);letter-spacing:var(--tight);color:var(--loud)}
.stats span{display:block;margin-top:10px;color:var(--soft);font-size:15px;line-height:1.45;max-width:30ch}
.toc{padding:44px 0 6px;columns:2;column-gap:48px;list-style:none;counter-reset:n}
.toc li{break-inside:avoid;counter-increment:n;border-bottom:1px solid var(--line)}
.toc a{display:flex;gap:18px;padding:12px 0;text-decoration:none;font-size:16px}
.toc a::before{content:counter(n);min-width:20px;color:var(--soft);font-variant-numeric:tabular-nums}
.toc a:hover{color:var(--loud)}
.sec{padding:clamp(52px,8vh,92px) 0;scroll-margin-top:10px}
.sec+.sec{border-top:1px solid var(--line)}
.sec .side h2{font-size:clamp(26px,3vw,38px)}
.sec .side .no{display:block;font:var(--heavy) 15px/1 var(--display);color:var(--loud);margin-bottom:14px}
.main{min-width:0;margin-top:24px}
.main>*+*{margin-top:26px}
.lead{font-size:clamp(19px,2vw,22px);line-height:1.5}
.main p{max-width:68ch}
.main h3{font-size:clamp(20px,2vw,24px);margin-top:44px}
.main h3+*{margin-top:14px}
.drop::first-letter{font:var(--heavy) 4.1em/.8 var(--display);float:left;padding:.09em .1em 0 0;color:var(--loud)}
ul.dots{list-style:none;padding:0;display:grid;gap:13px;max-width:72ch}
ul.dots li{position:relative;padding-left:28px}
ul.dots li::before{content:"";position:absolute;left:2px;top:.62em;width:9px;height:9px;background:var(--accent);border-radius:var(--dot)}
ul.dots.two{max-width:none;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:13px 40px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(250px,100%),1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:24px 24px 26px}
.card svg{width:44px;height:44px;display:block;margin-bottom:20px}
.card h3,.main .card h3{font-size:19px;margin:0;line-height:1.25}
.card p{margin-top:9px;font-size:15.5px;line-height:1.58;color:var(--soft)}
ol.steps{list-style:none;padding:0;counter-reset:s}
ol.steps li{counter-increment:s;position:relative;padding:0 0 30px 66px;min-height:62px;max-width:74ch}
ol.steps li::before{content:counter(s);position:absolute;left:0;top:0;width:42px;height:42px;border-radius:50%;display:grid;place-items:center;background:var(--accent);color:var(--on);font:var(--heavy) 17px/1 var(--display)}
ol.steps li:not(:last-child)::after{content:"";position:absolute;left:20.5px;top:50px;bottom:8px;width:1px;background:var(--line)}
ol.steps b,ol.time b{display:block;font:var(--heavy) 19px/1.3 var(--display)}
ol.steps li>span{display:block;padding-top:7px}
ol.steps b+span{padding-top:4px;color:var(--soft)}
ol.time{list-style:none;padding:0;border-left:1px solid var(--line);margin-left:7px}
ol.time li{position:relative;padding:0 0 28px 30px;max-width:72ch}
ol.time li:last-child{padding-bottom:0}
ol.time li::before{content:"";position:absolute;left:-7px;top:.42em;width:13px;height:13px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 4px var(--paper)}
ol.time span{color:var(--soft)}
figure.fig{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:24px 26px 20px}
.fig figcaption{display:flex;gap:16px;align-items:flex-start;justify-content:space-between;margin-bottom:18px}
.fig figcaption b{font:var(--heavy) 18px/1.3 var(--display)}
.fig figcaption small{display:block;font:400 14px/1.4 var(--text);color:var(--soft);margin-top:3px}
.fig svg{width:100%;height:auto;display:block;font-family:var(--text);font-variant-numeric:tabular-nums}
.fig .slim{display:none}
.fig button{flex:none;font:500 13.5px/1 var(--text);color:var(--soft);background:none;border:1px solid var(--line);border-radius:99px;padding:8px 14px;cursor:pointer}
.fig button:hover{color:var(--ink);border-color:var(--soft)}
.fig [data-tip]:hover{fill:color-mix(in srgb,var(--ink) 6%,transparent)}
.fig polygon[data-tip]:hover{fill:inherit;opacity:.85}
.tip{position:fixed;z-index:20;pointer-events:none;background:var(--ink);color:var(--paper);border-radius:8px;padding:9px 13px;font:13.5px/1.5 var(--text);max-width:260px;box-shadow:0 6px 24px rgb(0 0 0/.28)}
.tip b{display:block}
.tip i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:7px}
.sheet{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--card)}
.fig .sheet{border:0;border-radius:0}
table{border-collapse:collapse;width:100%;font-size:15.5px;line-height:1.45}
th{text-align:left;font-weight:600;color:var(--soft);font-size:14px;padding:14px 18px;border-bottom:1.5px solid var(--line);vertical-align:bottom}
td{padding:13px 18px;border-top:1px solid var(--line);vertical-align:top;min-width:92px}
tbody tr:first-child td{border-top:0}
tbody tr:hover td{background:color-mix(in srgb,var(--accent) 6%,transparent)}
td:first-child{font-weight:600}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
blockquote{position:relative;background:var(--accent);color:var(--on);border-radius:12px;padding:clamp(30px,4.5vw,54px)}
blockquote p{font:var(--heavy) clamp(21px,2.6vw,31px)/1.32 var(--display);letter-spacing:var(--tight);max-width:34ch}
blockquote cite{display:block;font:500 15px/1.4 var(--text);margin-top:20px;opacity:.88}
.note{background:color-mix(in srgb,var(--second) 13%,var(--paper));border-radius:12px;padding:24px 28px}
.note b{display:block;font:var(--heavy) 18px/1.3 var(--display);margin-bottom:6px}
.plate{height:clamp(150px,26vh,250px);border-radius:12px;overflow:hidden}
pre{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;overflow-x:auto;font:14px/1.6 Consolas,"SF Mono",Menlo,monospace}
code{font-family:Consolas,"SF Mono",Menlo,monospace;font-size:.92em;background:color-mix(in srgb,var(--ink) 8%,transparent);border-radius:4px;padding:1px 5px}
pre code{background:none;padding:0;font-size:1em}
.from{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:0 40px;list-style:none;padding:0;counter-reset:q}
.from li{counter-increment:q;border-top:1px solid var(--line);min-width:0}
.from a{display:grid;grid-template-columns:30px minmax(0,1fr);padding:14px 0;text-decoration:none;font-size:15px;line-height:1.4}
.from a::before{content:counter(q);color:var(--soft);font-variant-numeric:tabular-nums}
.from a:hover b{text-decoration:underline;text-underline-offset:3px;text-decoration-color:var(--accent)}
.from b{font-weight:600;display:block}
.from small{display:block;color:var(--soft);font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
footer{border-top:1px solid var(--line);padding:26px 0 40px;color:var(--soft);font-size:14px}
@media(min-width:1060px){
.sec .wrap{display:grid;grid-template-columns:minmax(0,3.4fr) minmax(0,8.6fr);gap:clamp(36px,5vw,76px)}
.sec .side{position:sticky;top:38px;align-self:start}
.main{margin-top:0}
ol.time.few{display:flex;border-left:0;border-top:1px solid var(--line);margin:8px 0 0}
ol.time.few li{flex:1;padding:26px 20px 0 0}
ol.time.few li::before{left:0;top:-7px}
}
@media(max-width:760px){
.split .wrap,.frame .low{grid-template-columns:1fr}
.split .art{aspect-ratio:16/10;border-radius:3px 60px 3px 3px;order:-1}
.full .in{max-width:none}
.full::before{background:linear-gradient(180deg,color-mix(in srgb,var(--paper) 62%,transparent),var(--paper) 88%)}
.toc{columns:1}
.fig{padding:20px 18px 16px}
}
@media(max-width:620px){
.stats{grid-template-columns:1fr 1fr}
.stats>div{padding:22px 14px 22px 0}
.stats>div+div{padding-left:0;border-left:0}
.fig .wide{display:none}.fig .slim{display:block}
}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
.flow,.flow>tbody,.flow>tbody>tr,.flow>tbody>tr>td{display:block;width:100%;padding:0;border:0;min-width:0;font:inherit;background:none!important}
.flow>thead,.flow>tfoot{display:none}
@media print{
@page{size:A4;margin:0}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font-size:10.6pt;line-height:1.5}
.read,.fig button,.tip{display:none!important}
.wrap{width:auto;margin:0 16mm}
.flow{display:table}.flow>tbody{display:table-row-group}.flow>tbody>tr{display:table-row}.flow>tbody>tr>td{display:table-cell}
.flow>thead{display:table-header-group}.flow>tfoot{display:table-footer-group}
.flow>thead td,.flow>tfoot td{height:15mm;padding:0;border:0;background:none!important}
.hero{height:296.8mm;break-after:page;display:flex;flex-direction:column;justify-content:center}
.hero.full{justify-content:flex-end}.full .wrap{padding:0 0 26mm}.full .in{max-width:none}
.full::before{background:linear-gradient(180deg,transparent 30%,color-mix(in srgb,var(--paper) 88%,transparent) 62%,var(--paper) 80%)}
.frame{justify-content:flex-start}.frame .wrap{padding-top:34mm}.frame .art{flex:1;height:auto;margin-top:16mm}
.frame h1{font-size:46pt}.frame .low{display:block}
.split .wrap{display:flex;flex-direction:column-reverse;align-items:stretch;gap:14mm;padding:0}.split .art{aspect-ratio:auto;height:128mm;width:100%}
.sec{padding:9mm 0}
.sec .wrap{display:block}
.sec .side{position:static;break-after:avoid;break-inside:avoid}.sec .no{break-after:avoid}
.main{margin-top:5mm}.main p{max-width:none}
h2,h3,figcaption,.lead{break-after:avoid}
.card,figure.fig,blockquote,.note,.steps li,.time li,.from li,.sheet tr,.stats,.plate,.time.few{break-inside:avoid}
.stats b{font-size:25pt}
.toc{padding-top:7mm;columns:2}
}
"""

_JS = """
const bar=document.querySelector('.read'),far=()=>{const h=document.documentElement;bar.style.transform=`scaleX(${h.scrollTop/Math.max(1,h.scrollHeight-h.clientHeight)})`};
addEventListener('scroll',far,{passive:true});far();
document.querySelectorAll('.fig button').forEach(b=>b.addEventListener('click',()=>{const f=b.closest('.fig'),t=f.querySelector('.asrows'),on=t.hidden;t.hidden=!on;f.querySelector('.asdraw').hidden=on;b.textContent=on?'Show chart':'Show figures';b.setAttribute('aria-expanded',on)}));
const tip=document.createElement('div');tip.className='tip';tip.hidden=true;document.body.append(tip);
document.querySelectorAll('[data-tip]').forEach(m=>{m.addEventListener('pointermove',e=>{const[name,...rows]=m.dataset.tip.split('\\n'),hues=m.closest('.fig').dataset.hues.split(' ');
tip.replaceChildren(Object.assign(document.createElement('b'),{textContent:name}));
for(const r of rows){const[i,who,what]=r.split('\\t'),d=document.createElement('div'),s=document.createElement('i');if(who){s.style.background=hues[i];d.append(s)}d.append(who?`${who}: ${what}`:what);tip.append(d)}
tip.hidden=false;const w=tip.offsetWidth,h=tip.offsetHeight;tip.style.left=Math.min(innerWidth-w-10,Math.max(10,e.clientX+16))+'px';tip.style.top=(e.clientY-h-14<8?e.clientY+20:e.clientY-h-14)+'px'});
m.addEventListener('pointerleave',()=>{tip.hidden=true})});
"""


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def inline(text: str) -> str:
    out: list[str] = []
    for r in runs(text):
        said = _esc(r.text)
        if r.code:
            said = f"<code>{said}</code>"
        if r.italic:
            said = f"<em>{said}</em>"
        if r.bold:
            said = f"<strong>{said}</strong>"
        if r.url and r.text.isdigit():
            out[-1:] = [out[-1].rstrip()] if out else []
            said = f'<sup><a href="{_esc(r.url)}" target="_blank" rel="noopener noreferrer" aria-label="Source {said}">{said}</a></sup>'
        elif r.url:
            said = f'<a href="{_esc(r.url)}" target="_blank" rel="noopener noreferrer">{said}</a>'
        out.append(said)
    return "".join(out)


def glyph(look: Look, n: int) -> str:
    """A small sign for a card. There are eight; neighbours always differ."""
    a, b = look.accent, look.second
    inside = (
        f'<circle cx="16" cy="28" r="14" fill="{a}"/><circle cx="29" cy="16" r="12" fill="{b}" opacity=".85"/>',
        f'<path d="M4 40V24h9v16zM17.500 40V14h9v26zM31 40V4h9v36z" fill="{a}"/><path d="M31 4h9v9h-9z" fill="{b}"/>',
        f'<circle cx="22" cy="22" r="19" fill="none" stroke="{a}" stroke-width="3"/><path d="M22 22V3a19 19 0 0 1 19 19z" fill="{b}"/>',
        f'<path d="M3 41 22 5l19 36z" fill="{a}"/><path d="M13 41l9-17 9 17z" fill="{b}"/>',
        f'<path d="M3 3h17v17H3zM24 24h17v17H24z" fill="{a}"/><path d="M24 3h17v17H24zM3 24h17v17H3z" fill="{b}" opacity=".85"/>',
        f'<path d="M3 32c9-18 13 6 20-7s10-12 18-16" fill="none" stroke="{a}" stroke-width="4" stroke-linecap="round"/><circle cx="39" cy="9" r="5" fill="{b}"/>',
        f'<circle cx="22" cy="22" r="6" fill="{b}"/><circle cx="22" cy="22" r="13" fill="none" stroke="{a}" stroke-width="3"/><circle cx="22" cy="22" r="20" fill="none" stroke="{a}" stroke-width="2" opacity=".5"/>',
        f'<path d="M22 3a19 19 0 0 1 0 38z" fill="{a}"/><path d="M22 3a19 19 0 0 0 0 38z" fill="{b}" opacity=".85"/>',
    )[n % 8]
    return f'<svg viewBox="0 0 44 44" aria-hidden="true">{inside}</svg>'


def table(head: tuple[str, ...], rows: tuple[tuple[str, ...], ...]) -> str:
    figures = [
        c > 0 and all(not r[c].strip(" -\u2013\u2014") or number(r[c]) for r in rows)
        for c in range(len(head))
    ]
    kind = [' class="num"' if f else "" for f in figures]
    top = "".join(f"<th{k}>{inline(h)}</th>" for h, k in zip(head, kind, strict=True))
    body = "".join(
        "<tr>" + "".join(f"<td{k}>{inline(c)}</td>" for c, k in zip(r, kind, strict=True)) + "</tr>"
        for r in rows
    )
    return f'<div class="sheet"><table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table></div>'


def _figure(chart: Chart, look: Look, rows: str) -> str:
    small = charts.caption(chart)
    head = f"<b>{_esc(chart.title)}{f'<small>{_esc(small)}</small>' if small else ''}</b>"
    return (
        f'<figure class="fig" data-hues="{" ".join(look.marks)}"><figcaption>{head}<button type="button" aria-expanded="false">Show figures</button></figcaption>'
        f'<div class="asdraw"><div class="wide">{charts.svg(chart, look, 760)}</div><div class="slim">{charts.svg(chart, look, 400)}</div></div>'
        f'<div class="asrows" hidden>{rows}</div></figure>'
    )


def chart_rows(chart: Chart) -> str:
    rows = tuple(
        (label, *(charts.say(s.values[i], chart.unit) for s in chart.series))
        for i, label in enumerate(chart.labels)
    )
    return table(("", *(s.name for s in chart.series)), rows)


def _block(b: Block, look: Look, n: int) -> str:
    if b.kind == "text":
        return f"<p>{inline(b.text)}</p>"
    if b.kind == "heading":
        return f"<h3>{_esc(b.text)}</h3>"
    if b.kind == "bullets":
        two = " two" if len(b.items) >= 6 and all(len(bare(i.title + i.text)) < 90 for i in b.items) else ""
        return f'<ul class="dots{two}">' + "".join(f"<li>{_point(i)}</li>" for i in b.items) + "</ul>"
    if b.kind == "cards":
        made = (
            f'<div class="card">{glyph(look, n + c)}<h3>{_esc(i.title)}</h3><p>{inline(i.text)}</p></div>'
            for c, i in enumerate(b.items)
        )
        return f'<div class="cards">{"".join(made)}</div>'
    if b.kind == "steps":
        made = (
            f"<li>{f'<b>{_esc(i.title)}</b>' if i.title else ''}<span>{inline(i.text)}</span></li>"
            for i in b.items
        )
        return f'<ol class="steps">{"".join(made)}</ol>'
    if b.kind == "timeline":
        few = " few" if len(b.items) <= 4 else ""
        return (
            f'<ol class="time{few}">'
            + "".join(f"<li><b>{_esc(i.title)}</b><span>{inline(i.text)}</span></li>" for i in b.items)
            + "</ol>"
        )
    if b.kind == "stats":
        return _stats(b.items)
    if b.kind == "table":
        return table(b.head, b.rows)
    if b.kind == "chart" and b.chart:
        return _figure(b.chart, look, chart_rows(b.chart))
    if b.kind == "quote":
        return f"<blockquote><p>\u201c{inline(b.text)}\u201d</p>{f'<cite>{_esc(b.title)}</cite>' if b.title else ''}</blockquote>"
    if b.kind == "callout":
        return f'<div class="note"><b>{_esc(b.title)}</b><p>{inline(b.text)}</p></div>'
    return f"<pre><code>{_esc(b.text)}</code></pre>"


def _point(i: Item) -> str:
    return f"<strong>{_esc(i.title)}</strong>: {inline(i.text)}" if i.title else inline(i.text)


def _stats(items: tuple[Item, ...]) -> str:
    return (
        f'<div class="stats" style="--n:{len(items)}">'
        + "".join(f"<div><b>{_esc(i.title)}</b><span>{inline(i.text)}</span></div>" for i in items)
        + "</div>"
    )


def _section(s: Section, n: int, look: Look, plate: int) -> str:
    out = [f'<p class="lead">{inline(s.lead)}</p>'] if s.lead else []
    if plate:
        out.append(f'<div class="plate">{svg(cover(turn(look, plate), s.title, 1600, 460))}</div>')
    skip = False
    for i, b in enumerate(s.blocks):
        if skip:
            skip = False
            continue
        following = s.blocks[i + 1] if i + 1 < len(s.blocks) else None
        if b.kind == "table" and following and following.kind == "chart" and following.chart:
            # The figures and their chart are one thing: the chart shows, a button turns it into the table.
            out.append(_figure(following.chart, look, table(b.head, b.rows)))
            skip = len(b.head) == len(following.chart.series) + 1
            if not skip:
                out.append(table(b.head, b.rows))
                skip = True
        else:
            out.append(_block(b, look, n * 3 + i))
    if (
        n == 1
        and look.display == "Georgia"
        and not s.lead
        and out
        and out[0].startswith("<p>")
        and s.blocks[0].text[:1].isalpha()
    ):
        out[0] = '<p class="drop">' + out[0][3:]
    return (
        f'<section class="sec" id="s{n}"><div class="wrap"><div class="side"><span class="no">{n}</span><h2>{_esc(s.title)}</h2></div>'
        f'<div class="main">{"".join(out)}</div></div></section>'
    )


def _plates(story: Story) -> list[int]:
    """Sections that get a picture: those without anything drawn, at most three, never two in a row."""
    drawn = {"chart", "cards", "timeline", "quote", "steps", "stats"}
    chosen: list[int] = []
    for n, s in enumerate(story.sections, 1):
        if (
            n > 1
            and n - 1 not in chosen
            and len(chosen) < 3
            and not any(b.kind in drawn for b in s.blocks)
            and len(s.blocks) > 1
        ):
            chosen.append(n)
    return chosen


def _hero(story: Story, look: Look, today: date) -> str:
    facts = [f"{today.day} {today:%B %Y}", f"{max(1, round(story.words / 220))} min read"]
    if story.sources:
        facts.append(f"{len(story.sources)} source{'s' if len(story.sources) > 1 else ''}")
    said = f'<ul class="facts">{"".join(f"<li>{x}</li>" for x in facts)}</ul>'
    kick = f'<p class="kick">{_esc(story.kicker)}</p>' if story.kicker else ""
    sub = f'<p class="sub">{inline(story.subtitle)}</p>' if story.subtitle else ""
    subject = story.subject or story.title
    if look.dark:
        art = f'<div class="art">{svg(cover(look, subject))}</div>'
        return f'<header class="hero full">{art}<div class="wrap"><div class="in">{kick}<h1>{_esc(story.title)}</h1>{sub}{said}</div></div></header>'
    if look.display == "Georgia":
        art = f'<div class="art">{svg(cover(look, subject, 1800, 520))}</div>'
        return f'<header class="hero frame"><div class="wrap">{kick}<h1>{_esc(story.title)}</h1><div class="low">{sub or "<span></span>"}{said}</div></div>{art}</header>'
    art = f'<div class="art">{svg(cover(look, subject, 1100, 1200))}</div>'
    return f'<header class="hero split"><div class="wrap"><div>{kick}<h1>{_esc(story.title)}</h1>{sub}{said}</div>{art}</div></header>'


def build(story: Story, *, today: date | None = None) -> str:
    today = today or date.today()
    look = choose(story.subject or story.title, story.look)
    loud = next(
        (
            c
            for c in (look.accent, mix(look.accent, look.ink, 0.25), look.ink)
            if contrast(c, look.paper) >= 4.5
        ),
        look.ink,
    )
    names = {
        "paper": look.paper, "card": look.card, "ink": look.ink, "soft": look.soft, "line": look.line, "accent": look.accent,
        "second": look.second, "on": look.on_accent, "loud": loud, "display": _STACK[look.display], "text": _STACK[look.text],
        "heavy": "600" if look.display != "Georgia" else "400", "tight": "-0.018em" if look.display != "Bahnschrift" else "-0.005em",
        "dot": "50%" if look.display != "Bahnschrift" else "0",
    }  # fmt: skip
    plates = _plates(story)
    body: list[str] = []
    if story.stats:
        body.append(f'<div class="wrap">{_stats(story.stats)}</div>')
    if len(story.sections) >= 4:
        rows = "".join(
            f'<li><a href="#s{n}">{_esc(s.title)}</a></li>' for n, s in enumerate(story.sections, 1)
        )
        body.append(f'<nav class="wrap" aria-label="Contents"><ol class="toc">{rows}</ol></nav>')
    body += [
        _section(s, n, look, plates.index(n) + 1 if n in plates else 0)
        for n, s in enumerate(story.sections, 1)
    ]
    if story.sources:
        rows = "".join(
            f'<li><a href="{_esc(s.text)}" target="_blank" rel="noopener noreferrer"><span><b>{_esc(s.title)}</b><small>{_esc(site(s.text))}</small></span></a></li>'
            for s in story.sources
        )
        body.append(
            f'<section class="sec" id="sources"><div class="wrap"><div class="side"><h2>Sources</h2></div><div class="main"><ol class="from">{rows}</ol></div></div></section>'
        )
    css = (
        ":root{color-scheme:"
        + ("dark" if look.dark else "light")
        + ";"
        + "".join(f"--{k}:{v};" for k, v in names.items())
        + "}"
        + _CSS
    )
    return (
        f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{_LOCK}"><meta name="generator" content="VOID"><title>{_esc(story.title)}</title>'
        f'<style>{css}</style></head><body><div class="read"></div>{_hero(story, look, today)}'
        f'<table class="flow" role="presentation"><thead><tr><td></td></tr></thead><tbody><tr><td>{"".join(body)}</td></tr></tbody><tfoot><tr><td></td></tr></tfoot></table>'
        f'<footer><div class="wrap">Made by VOID, {today.day} {today:%B %Y}</div></footer><script>{_JS}</script></body></html>'
    )


def site(url: str) -> str:
    return re.sub(r"^www\.", "", url.split("/")[2]) if url.count("/") >= 2 else url
