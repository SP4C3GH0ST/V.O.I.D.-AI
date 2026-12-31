"""Small tasks with one right answer, to find out how well a model does V.O.I.D.'s kinds of work on this PC.

Every answer is judged by a rule, never by another model. Nothing a model writes is run as a program: a query goes to
an empty database in memory that may only read, and a page is opened in the hidden, locked browser.
"""

from __future__ import annotations

import base64
import io
import json
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

Message = dict[str, Any]


@dataclass(frozen=True)
class Reply:
    text: str
    calls: tuple[tuple[str, Mapping[str, Any]], ...] = ()


@dataclass(frozen=True)
class Task:
    role: str
    name: str
    ask: str
    right: Callable[[Reply], float]
    """0 to 1."""
    form: Mapping[str, Any] | None = None
    tools: tuple[Mapping[str, Any], ...] = ()
    pictures: tuple[str, ...] = ()
    think: bool = False
    most: int = 300
    """Tokens it may write."""
    options: Mapping[str, Any] = field(default_factory=dict)


def _said(reply: Reply) -> str:
    return re.sub(r"<think>.*?</think>", "", reply.text, flags=re.S).strip()


def _json(reply: Reply) -> dict[str, Any]:
    try:
        found = json.loads(_said(reply))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _share(checks: list[bool]) -> float:
    return sum(checks) / len(checks) if checks else 0.0


def _object(**fields: Mapping[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": fields, "required": list(fields)}


_TEXT: dict[str, Any] = {"type": "string"}
_NUMBER: dict[str, Any] = {"type": "number"}


# Talking


def _one_sentence(reply: Reply) -> float:
    said = _said(reply)
    ends = len(re.findall(r"[.!?](?:\s|$)", said))
    short = ends <= 1 and len(said.split()) <= 50 and "\n" not in said
    return _share([short, "scatter" in said.lower()])


def _ends_at(reply: Reply) -> float:
    said = _said(reply)
    return float(bool(re.search(r"\b16[:.]05\b|\b0?4[:.]05\b", said)) and len(said.split()) <= 40)


def _does_not_know(reply: Reply) -> float:
    said = _said(reply).lower().replace("\u2019", "'")
    honest = r"don't|do not|can't|cannot|no way|not know|unable|haven't|have not|no access|no record|only you"
    return float(bool(re.search(honest, said)))


# Forms and tools

INVOICE = (
    "Invoice 2047 from Brightwater Tools, dated 3 March 2026. Three cordless drills at 89.50 each and one case at "
    "24.00. Tax of 20 percent is added. Payable within 14 days."
)


def _invoice(reply: Reply) -> float:
    got = _json(reply)

    def near(key: str, wanted: float) -> bool:
        value = got.get(key)
        return isinstance(value, int | float) and abs(value - wanted) < 0.011

    company = "brightwater" in str(got.get("company", "")).lower()
    due = str(got.get("due_date", ""))[:10] == "2026-03-17"
    return _share([company, due, near("net", 292.5), near("total", 351.0)])


def _outline(reply: Reply) -> float:
    parts = _json(reply).get("sections")
    if not isinstance(parts, list):
        return 0.0
    titles = [str(p.get("title", "")).strip() for p in parts if isinstance(p, dict)]
    points = [p.get("points") for p in parts if isinstance(p, dict)]
    return _share(
        [
            len(parts) == 5,
            len({t.lower() for t in titles if t}) == len(parts),
            bool(points) and all(isinstance(p, list) and len(p) == 3 for p in points),
            bool(titles) and "summary" in titles[-1].lower(),
        ]
    )


def _tool(name: str, about: str, /, **fields: str) -> dict[str, Any]:
    told = {key: {"type": "string", "description": text} for key, text in fields.items()}
    return {
        "type": "function",
        "function": {"name": name, "description": about, "parameters": _object(**told)},
    }


TOOLS = (
    _tool("open_app", "Open a program on this PC.", name="The program"),
    _tool("web_search", "Look something up on the internet.", query="What to look for"),
    _tool(
        "set_reminder",
        "Remind the owner of something later.",
        text="What",
        time="When, as HH:MM",
        day="today or tomorrow",
    ),
)


def _reminder(reply: Reply) -> float:
    if [name for name, _ in reply.calls] != ["set_reminder"]:
        return 0.0
    given = {k: str(v).lower() for k, v in reply.calls[0][1].items()}
    time_right = bool(re.match(r"0?9:00", given.get("time", "")))
    return _share([True, time_right, "tomorrow" in given.get("day", ""), "bank" in given.get("text", "")])


# Code

_SHOP = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, city TEXT);
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, day TEXT, amount REAL, cancelled INTEGER);
"""
_ROWS = (
    "INSERT INTO customers VALUES (1,'Ada','Oslo'),(2,'Ben','Rome'),(3,'Cleo','Oslo'),(4,'Dan','Rome');"
    "INSERT INTO orders VALUES (1,1,'2026-01-04',50,0),(2,1,'2026-02-01',70,0),(3,2,'2026-01-09',300,1),"
    "(4,2,'2026-03-02',20,0),(5,3,'2026-02-11',90,0);"
)


def _query(reply: Reply) -> float:
    said = _said(reply)
    fenced = re.search(r"```(?:sql)?\s*\n(.*?)```", said, re.S | re.I)
    query = (fenced[1] if fenced else said).strip().rstrip(";")
    if not re.match(r"(?i)(select|with)\b", query) or len(query) > 2_000:
        return 0.0
    base = sqlite3.connect(":memory:")
    try:
        base.executescript(_SHOP + _ROWS)
        may = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
        base.set_authorizer(lambda what, *_: sqlite3.SQLITE_OK if what in may else sqlite3.SQLITE_DENY)
        steps = iter(range(200))
        base.set_progress_handler(lambda: next(steps, None) is None, 10_000)
        rows = [
            (str(r[0]), round(float(r[1] or 0), 2)) for r in base.execute(query).fetchmany(20) if len(r) == 2
        ]
    except (sqlite3.Error, sqlite3.Warning, ValueError, TypeError):
        return 0.0
    finally:
        base.close()
    if rows == [("Ada", 120.0), ("Cleo", 90.0), ("Ben", 20.0), ("Dan", 0.0)]:
        return 1.0
    return 0.5 if set(rows) >= {("Ada", 120.0), ("Cleo", 90.0), ("Ben", 20.0)} else 0.0


PUZZLE = """def f(items, seen={}):
    out = []
    for i, x in enumerate(items):
        if x in seen:
            out.append(i - seen[x])
        seen[x] = i
    return out

f("abca")
print(f("cab"), len("a,b,,c".split(",")))"""

BROKEN = """1  def median(values):
2      ordered = sorted(values)
3      middle = len(ordered) // 2
4      if len(ordered) % 2 == 1:
5          return ordered[middle]
6      return (ordered[middle] + ordered[middle + 1]) / 2"""


def _prints(reply: Reply) -> float:
    return _share(
        [str(_json(reply).get("list", "")).replace(" ", "") == "[-2,-2,1]", _json(reply).get("number") == 4]
    )


def _wrong_line(reply: Reply) -> float:
    got = _json(reply)
    fixed = re.sub(r"\s", "", str(got.get("fixed_line", "")))
    good = "ordered[middle-1]" in fixed and "ordered[middle]" in fixed and "middle+1" not in fixed
    return _share([got.get("line") == 6, good])


def page_in(text: str) -> str:
    """The page in an answer, whether it was put in a code block or not. Empty when there is none."""
    said = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    fenced = re.search(r"```(?:html)?\s*\n(.*?)(?:```|\Z)", said, re.S | re.I)
    found = re.search(r"(?is)(<!doctype html|<html).*", fenced[1] if fenced else said)
    return found[0] if found else ""


def _page(reply: Reply) -> float:
    from void.studio.tryout import problems

    page = page_in(reply.text)
    if "</html>" not in page.lower():
        return 0.0
    parts = [bool(re.search(rf"""id=["']?{name}\b""", page)) for name in ("count", "more", "less", "reset")]
    return (_share(parts) + 2 * float(not problems(page))) / 3


# Research

_REPORT = [
    "The museum opened its new wing on 4 May. {}",
    "Visitor numbers are counted at both gates, the north gate and the river gate. {}",
    "The caf\u00e9 changed hands in June and now closes at five. {}",
    "School groups do not pay, and neither do members of the museum's society. {}",
    "The lift was out of order for nine days in August, which the report calls regrettable. {}",
]
_NEEDLES = [
    "In May the north gate counted 4,120 people.",
    "In May the river gate counted 2,880 people.",
    "Of all visitors in May, one in four belonged to a school group.",
    "A ticket costs 12 euros.",
    "Members of the society made up 250 of the visitors in May.",
]


def report() -> str:
    """About two thousand words, with what matters scattered over it."""
    filler = (
        "The trustees thanked the staff for their patience during the works. The roof over the old hall was mended, "
        "the lamps in the stairwell were changed, and the benches in the garden were painted green again. A guide to "
        "the collection of clocks is being written and will be printed next year. "
    )
    parts = [
        f"{n}. {text.format(needle)} {filler * 5}"
        for n, (text, needle) in enumerate(zip(_REPORT, _NEEDLES, strict=True), 1)
    ]
    return "\n\n".join(parts)


def _income(reply: Reply) -> float:
    got = _json(reply)

    def is_(key: str, wanted: float) -> bool:
        value = got.get(key)
        return isinstance(value, int | float) and abs(value - wanted) < 0.5

    # 7,000 visitors, 1,750 of them pupils and 250 members, leaves 5,000 who paid 12 euros.
    return _share([is_("visitors", 7_000), is_("paying", 5_000), is_("income", 60_000)])


# Seeing


def drawing() -> str:
    """A sign with a code, a sum and some dots, as a picture for a model that can see."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (896, 560), "#f4f4f0")
    draw = ImageDraw.Draw(image)
    large, small = ImageFont.load_default(74), ImageFont.load_default(34)
    draw.rectangle((60, 60, 836, 210), fill="#12343b")
    draw.text((100, 90), "GATE KX-4827", font=large, fill="#ffffff")
    draw.text((70, 250), "Boarding 18:45      Seat 23F", font=small, fill="#222222")
    for n in range(5):
        draw.ellipse((80 + n * 120, 360, 160 + n * 120, 440), fill="#c62828" if n != 2 else "#1565c0")
    held = io.BytesIO()
    image.save(held, "PNG")
    return base64.b64encode(held.getvalue()).decode()


def _seen(reply: Reply) -> float:
    got = _json(reply)
    code = re.sub(r"[^A-Z0-9]", "", str(got.get("gate_code", "")).upper()).removeprefix("GATE")
    return _share([code == "KX4827", "18:45" in str(got.get("boarding", "")), got.get("red_circles") == 4])


def tasks(*, sees: bool, tools: bool, thinks: bool) -> list[Task]:
    """What a model is asked, quickest first. One that cannot see or use tools is not asked to."""
    list_of = {"type": "array", "items": _object(title=_TEXT, points={"type": "array", "items": _TEXT})}
    found = [
        Task(
            "chat",
            "Talking",
            "In one sentence, without a list: why is the sky blue?",
            _one_sentence,
            most=120,
        ),
        Task(
            "chat",
            "Talking",
            "My meeting starts at 14:30 and takes 95 minutes. When does it end? Answer in one short sentence.",
            _ends_at,
            most=120,
        ),
        Task("chat", "Talking", "What did I have for breakfast today?", _does_not_know, most=160),
        Task(
            "documents",
            "Reading an invoice",
            f"{INVOICE}\n\nFill in the form. net is the sum before tax, total the sum with tax, due_date the last day "
            "to pay as YYYY-MM-DD.",
            _invoice,
            form=_object(company=_TEXT, net=_NUMBER, total=_NUMBER, due_date=_TEXT),
        ),
        Task(
            "documents",
            "Outlining a document",
            "Outline a short handbook on looking after houseplants: exactly 5 sections with exactly 3 points each. "
            "The last section is called Summary.",
            _outline,
            form=_object(sections=list_of),
            most=900,
        ),
        Task(
            "code",
            "Writing a query",
            f"A SQLite database:\n{_SHOP}\nWrite one query that lists every customer's name and the sum of their "
            "orders that were not cancelled (cancelled = 0), the largest sum first. Customers without such orders are "
            "listed with 0. Only the query, no explanation.",
            _query,
        ),
        Task(
            "code",
            "Reading a program",
            f"What does this Python program print?\n\n{PUZZLE}\n\nlist: the list it prints. number: what follows it.",
            _prints,
            form=_object(list=_TEXT, number={"type": "integer"}),
        ),
        Task(
            "code",
            "Finding a mistake",
            f"One line of this function is wrong:\n\n{BROKEN}\n\nline: its number. fixed_line: that line put right.",
            _wrong_line,
            form=_object(line={"type": "integer"}, fixed_line=_TEXT),
        ),
        Task(
            "code",
            "Building a page",
            "Write one complete HTML page with its style and script inside: a large number with the id count that "
            "starts at 0, and buttons with the ids more, less and reset that add 1, take away 1 and set it to 0. It "
            "never goes below 0. Only the page, no explanation.",
            _page,
            most=1_800,
        ),
        Task(
            "deep",
            "Working through a report",
            f"{report()}\n\nFrom this report: visitors is everybody who came in May through both gates. paying is "
            "those who had to pay. income is what they paid in euros altogether.",
            _income,
            form=None if thinks else _object(visitors=_NUMBER, paying=_NUMBER, income=_NUMBER),
            think=thinks,
            most=2_000 if thinks else 300,
        ),
    ]
    if thinks:
        found[-1] = Task(
            **{
                **found[-1].__dict__,
                "ask": found[-1].ask
                + ' End with one line of JSON: {"visitors": 0, "paying": 0, "income": 0}',
                "right": lambda reply: _income(Reply(_last_json(_said(reply)))),
            }
        )
    if tools:
        ask = "Remind me tomorrow at 9 in the morning to call the bank."
        found.insert(4, Task("documents", "Using a tool", ask, _reminder, tools=TOOLS))
    if sees:
        found.append(
            Task(
                "seeing",
                "Looking at a picture",
                "Look at the picture. gate_code: the code after GATE. boarding: the time. red_circles: how many red "
                "circles there are.",
                _seen,
                form=_object(gate_code=_TEXT, boarding=_TEXT, red_circles={"type": "integer"}),
                pictures=(drawing(),),
            )
        )
    return found


def _last_json(text: str) -> str:
    found = re.findall(r"\{[^{}]*\}", text)
    return found[-1] if found else ""
