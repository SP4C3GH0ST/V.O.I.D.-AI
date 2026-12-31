"""Workbooks: real numbers, dates and formulas, a table that filters and sorts, and a chart where one helps."""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from void.studio.letters import wrap
from void.studio.look import Look, choose, contrast, mix
from void.studio.story import Chart, Item, Story, bare, chart_of

Cell = str | int | float | bool | date | None

SAFE_FUNCTIONS = frozenset(
    {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "ROUND", "IF", "SUMIF", "COUNTIF", "ABS", "MEDIAN"}
)
_FORMULA_CHARS = re.compile(r"=[A-Za-z0-9_$:,.()+\-*/%<>=& \"]+")
_NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d+)?")
_GROUPED = re.compile(r"-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?")
_MONEY = re.compile(r"(-?)([$\u20ac\u00a3\u20b9])\s?((?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)")
_PERCENT = re.compile(r"(-?\d{1,6}(?:\.\d{1,4})?)\s?%")
_DAY = re.compile(r"(20\d\d|19\d\d)-(\d\d)-(\d\d)")


def is_safe_formula(value: str) -> bool:
    if not _FORMULA_CHARS.fullmatch(value):
        return False
    return all(f.upper() in SAFE_FUNCTIONS for f in re.findall(r"([A-Za-z_][A-Za-z0-9_.]*)\s*\(", value))


def typed(value: Cell) -> tuple[Cell, str]:
    """The value Excel can calculate with, and how it is shown. Models often send numbers as text; leading zeros stay text."""
    if not isinstance(value, str):
        return value, ""
    text = value.strip()
    if m := _MONEY.fullmatch(text):
        amount = float(m[3].replace(",", ""))
        return (-amount if m[1] else amount), f'"{m[2]}"#,##0.00'
    if m := _PERCENT.fullmatch(text):
        return round(float(m[1]) / 100, 8), "0.0%" if "." in m[1] else "0%"
    if _GROUPED.fullmatch(text):
        amount = float(text.replace(",", ""))
        return (int(amount), "#,##0") if "." not in text else (amount, "#,##0.00")
    if _NUMBER.fullmatch(text):
        amount = float(text)
        return (int(amount) if amount.is_integer() and "." not in text else amount), ""
    if m := _DAY.fullmatch(text):
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), "d mmm yyyy"
        except ValueError:
            return value, ""
    return value, ""


def _hex(colour: str) -> str:
    return colour[1:].upper()


def _print(ws: Worksheet, wide: bool) -> None:
    ws.page_setup.orientation = "landscape" if wide else "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.paperSize = 9
    ws.print_options.horizontalCentered = True


def fill(ws: Worksheet, look: Look, headers: list[str], rows: list[list[Cell]], name: str) -> None:
    """The table from A1 on, so filters, sorting and other programs find it where they expect it."""
    accent = look.accent if contrast("#ffffff", look.accent) >= 3.4 else mix(look.accent, "#000000", 0.5)
    ink, line = "1D232B", Side(style="thin", color=_hex(mix(accent, "#ffffff", 0.78)))
    shown: dict[int, str] = {}
    texts: dict[int, int] = {}
    everything: list[list[Cell]] = [list(headers), *rows]
    for r, row in enumerate(everything, start=1):
        for c, raw in enumerate(row, start=1):
            cell = ws.cell(row=r, column=c)
            value, form = typed(raw) if r > 1 else (raw, "")
            cell.value = value
            if form:
                cell.number_format = form
                shown.setdefault(c, form)
            if isinstance(raw, str) and raw.startswith("=") and not is_safe_formula(raw):
                cell.data_type = "s"  # it stays visible as text and never runs
            if isinstance(value, str) and cell.data_type == "s":
                texts[c] = max(texts.get(c, 0), len(value))
    last = len(rows) + 1
    for c in range(1, len(headers) + 1):
        # A sum of money is money too.
        for r in range(2, last + 1):
            cell = ws.cell(row=r, column=c)
            if c not in shown and cell.data_type == "f":
                used = [
                    column_index_from_string(x)
                    for x in re.findall(r"\$?([A-Z]{1,2})\$?\d", str(cell.value).upper())
                ]
                forms = {shown[u] for u in used if u in shown and u != c}
                if len(forms) == 1 and "/" not in str(cell.value):
                    shown[c] = forms.pop()
    for c in range(1, len(headers) + 1):
        letter = get_column_letter(c)
        cells = [ws.cell(row=r, column=c) for r in range(2, last + 1)]
        figures = [x for x in cells if isinstance(x.value, int | float) and not isinstance(x.value, bool)]
        plain = bool(figures) and c not in shown
        year = plain and all(isinstance(x.value, int) and 1800 <= x.value <= 2100 for x in figures)
        big = plain and not year and any(abs(float(x.value)) >= 1000 for x in figures)
        numeric = bool(figures) or any(x.data_type == "f" for x in cells)
        for x in cells:
            if x.data_type == "f" and c in shown:
                x.number_format = shown[c]
            elif big and (x.data_type == "f" or x in figures):
                x.number_format = "#,##0" if all(float(y.value).is_integer() for y in figures) else "#,##0.00"
            long = isinstance(x.value, str) and x.data_type == "s" and len(x.value) > 52
            x.alignment = Alignment(
                horizontal="right" if numeric and x.data_type != "s" else "left",
                vertical="top" if long else "center",
                wrap_text=long,
                indent=1,
            )
            x.font = Font(name="Segoe UI", size=10.5, color=ink, bold=c == 1 and not numeric)
            x.border = Border(bottom=line)
        head = ws.cell(row=1, column=c)
        head.font = Font(
            name="Segoe UI",
            size=10.5,
            bold=True,
            color="FFFFFF"
            if contrast("#ffffff", accent) >= contrast(look.ink, accent) or look.dark
            else _hex(look.ink),
        )
        head.fill = PatternFill("solid", fgColor=_hex(accent))
        head.alignment = Alignment(
            horizontal="right" if numeric else "left", vertical="center", wrap_text=True, indent=1
        )
        widest = max(
            [
                len(str(x.value if x.value is not None else "")) + (4 if x.number_format != "General" else 0)
                for x in cells
                if x.data_type != "f"
            ]
            or [8]
        )
        ws.column_dimensions[letter].width = min(
            58, max(11, widest + 5, min(26, len(str(headers[c - 1])) + 5))
        )
    ws.row_dimensions[1].height = 30
    if len(rows) <= 400:
        for r in range(2, last + 1):
            room = [
                len(
                    wrap(
                        str(x.value),
                        "Segoe UI",
                        10.5,
                        (ws.column_dimensions[x.column_letter].width or 20) * 5.6,
                    )
                )
                for x in ws[r]
                if isinstance(x.value, str) and x.data_type == "s"
            ]
            ws.row_dimensions[r].height = 14.5 * max([1, *room]) + 8
    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = False
    names = [str(h) for h in headers]
    if (
        rows
        and all(names)
        and len({n.lower() for n in names}) == len(names)
        and all(isinstance(h, str) for h in headers)
    ):
        key = re.sub(r"\W+", "_", name).strip("_") or "Data"
        made = Table(displayName=f"T_{key}"[:60], ref=f"A1:{get_column_letter(len(headers))}{last}")
        made.tableStyleInfo = TableStyleInfo(name=None, showRowStripes=False)
        ws.add_table(made)
    ws.print_title_rows = "1:1"
    _print(ws, len(headers) > 5)


def _chart(ws: Worksheet, look: Look, chart: Chart, headers: list[str], rows: int, title: str) -> None:
    """A chart beside the table that follows the cells, also when they are changed later."""
    from openpyxl.chart import BarChart, DoughnutChart, LineChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.chart.series import DataPoint
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties

    names = [bare(h) for h in headers]
    columns = [names.index(s.name) + 1 for s in chart.series if s.name in names]
    if not columns:
        return
    made: Any
    long = False
    if chart.kind == "line":
        made = LineChart()
    elif chart.kind == "donut":
        made = DoughnutChart(holeSize=62)
    else:
        made = BarChart()
        long = len(chart.labels) > 7 or max(len(x) for x in chart.labels) > 13
        made.type, made.gapWidth, made.overlap = "bar" if long else "col", 70, -6
        if long:
            made.x_axis.scaling.orientation = "maxMin"
    for c in columns:
        made.add_data(Reference(ws, min_col=c, min_row=1, max_row=rows + 1), titles_from_data=True)
    made.set_categories(Reference(ws, min_col=1, min_row=2, max_row=rows + 1))
    from openpyxl.chart.title import title_maker

    made.title, made.style, made.roundedCorners = title_maker(title), 2, False
    made.title.overlay = False
    made.height, made.width = min(16.0, max(8.5, 1.0 * rows + 3 if chart.kind == "bar" else 9.0)), 17.5
    made.legend = made.legend if len(columns) > 1 or chart.kind == "donut" else None
    if made.legend is not None:
        made.legend.position, made.legend.overlay = ("t" if chart.kind != "donut" else "r"), False
    if chart.kind == "donut":
        for i in range(rows):
            made.series[0].dPt.append(
                DataPoint(idx=i, spPr=GraphicalProperties(solidFill=_hex(look.marks[i % 3])))
            )
    else:
        made.x_axis.delete = made.y_axis.delete = False
        made.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E3E6EA", w=6350))
        made.y_axis.spPr = GraphicalProperties(ln=LineProperties(noFill=True))
        for i, s in enumerate(made.series):
            hue = _hex(look.marks[i])
            if chart.kind == "line":
                s.graphicalProperties.line.solidFill, s.graphicalProperties.line.width = hue, 28575
                s.smooth = False
                s.marker.symbol, s.marker.size = "circle", 6
                s.marker.graphicalProperties = GraphicalProperties(solidFill=hue)
                s.marker.graphicalProperties.line.solidFill = "FFFFFF"
            else:
                s.graphicalProperties.solidFill = hue
                s.graphicalProperties.line.noFill = True
        if chart.kind == "bar" and (len(columns) == 1 or long):
            made.dataLabels = DataLabelList(
                showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False
            )
        if chart.kind == "bar" and long:
            made.y_axis.delete, made.y_axis.majorGridlines = True, None
    ws.add_chart(made, f"{get_column_letter(len(headers) + 2)}2")


def _title(name: str, taken: list[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", "", name).strip(" '")[:31] or "Sheet1"
    said, n = base, 2
    while said.lower() in [t.lower() for t in taken]:
        said = f"{base[:27]} ({n})"
        n += 1
    return said


def table(name: str, headers: list[str], rows: list[list[Cell]], *, look: str = "") -> bytes:
    """A workbook with one table, and its chart when the figures can be compared."""
    book = Workbook()
    ws = book.active
    ws.title = _title(name, [])
    k = choose(name, look)
    fill(ws, k, headers, rows, ws.title)
    _maybe_chart(ws, k, headers, rows, name)
    return _bytes(book, name)


def _maybe_chart(ws: Worksheet, k: Look, headers: list[str], rows: list[list[Cell]], title: str) -> None:
    said = tuple(tuple("" if v is None else f"{v}" for v in r) for r in rows)
    total = bool(rows) and re.search(
        r"\btotals?\b|\bsum\b|\baverage\b", str(rows[-1][0] if rows[-1] else ""), re.I
    )
    body = said[:-1] if total else said
    if chart := chart_of(tuple(str(h) for h in headers), body, title):
        _chart(ws, k, chart, [str(h) for h in headers], len(body), chart.title)


def _bytes(book: Workbook, title: str) -> bytes:
    book.properties.title, book.properties.creator = title, "VOID"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def build(story: Story, *, today: date | None = None) -> bytes:
    """Every table of a report on a sheet of its own, behind an overview that says what is where."""
    today = today or date.today()
    k = choose(story.subject or story.title, story.look)
    accent = k.accent if contrast("#ffffff", k.accent) >= 3.4 else mix(k.accent, "#000000", 0.5)
    book = Workbook()
    front = book.active
    front.title = "Overview"
    front.sheet_view.showGridLines = False
    (
        front.column_dimensions["A"].width,
        front.column_dimensions["B"].width,
        front.column_dimensions["C"].width,
    ) = 3, 34, 86
    for c in range(1, 4):
        for r in range(1, 4):
            front.cell(row=r, column=c).fill = PatternFill("solid", fgColor=_hex(accent))
    front["B2"].value = story.title
    front["B2"].font = Font(name=k.display, size=22, color="FFFFFF", bold=k.display != "Georgia")
    front["B2"].alignment = Alignment(vertical="center")
    front.row_dimensions[2].height = 40
    r = 5
    if story.subtitle:
        _say(front, r, story.subtitle, 12)
        r += 2
    for i in story.stats:
        front.cell(row=r, column=2, value=i.title).font = Font(
            name=k.display, size=18, color=_hex(accent), bold=True
        )
        front.cell(row=r, column=3, value=bare(i.text)).font = Font(name="Segoe UI", size=11, color="5B6478")
        front.cell(row=r, column=3).alignment = Alignment(vertical="center", wrap_text=True)
        front.row_dimensions[r].height = 32
        r += 1
    r += 1 if story.stats else 0
    listed: list[Item] = []
    for section in story.sections:
        for b in section.blocks:
            if b.kind != "table":
                continue
            ws = book.create_sheet(_title(bare(b.title) or section.title, book.sheetnames))
            rows: list[list[Cell]] = [[bare(v) for v in row] for row in b.rows]
            headers = [bare(h) or "Item" for h in b.head]
            fill(ws, k, headers, rows, ws.title)
            _maybe_chart(ws, k, headers, rows, bare(b.title))
            listed.append(Item(ws.title, section.title))
    if listed:
        front.cell(row=r, column=2, value="In this workbook").font = Font(name="Segoe UI", size=11, bold=True)
        r += 1
        for i in listed:
            cell = front.cell(row=r, column=2, value=i.title)
            cell.hyperlink = f"#'{i.title}'!A1"
            cell.font = Font(name="Segoe UI", size=11, color=_hex(accent), underline="single")
            front.cell(row=r, column=3, value=i.text if i.text != i.title else "").font = Font(
                name="Segoe UI", size=11, color="5B6478"
            )
            r += 1
        r += 1
    for section in story.sections:
        words = [section.lead, *(b.text for b in section.blocks if b.kind == "text")]
        points = [
            f"\u2022 {i.title}: {i.text}" if i.title else f"\u2022 {i.text}"
            for b in section.blocks
            for i in b.items
        ]
        if not any(words) and not points:
            continue
        front.cell(row=r, column=2, value=section.title).font = Font(name=k.display, size=13, bold=True)
        front.cell(row=r, column=2).alignment = Alignment(vertical="top", wrap_text=True)
        for said in [w for w in words if w] + points:
            _say(front, r, said, 11)
            r += 1
        r += 1
    if story.sources:
        front.cell(row=r, column=2, value="Sources").font = Font(name=k.display, size=13, bold=True)
        for s in story.sources:
            cell = front.cell(row=r, column=3, value=s.title)
            cell.hyperlink = s.text
            cell.font = Font(name="Segoe UI", size=11, color=_hex(accent), underline="single")
            r += 1
    _print(front, False)
    return _bytes(book, story.title)


def _say(ws: Worksheet, r: int, text: str, size: float) -> None:
    said = bare(text)
    cell = ws.cell(row=r, column=3, value=said)
    if said.startswith("="):
        cell.data_type = "s"
    cell.font = Font(name="Segoe UI", size=size, color="1D232B")
    cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[r].height = max(18.0, len(wrap(said, "Segoe UI", size, 470)) * size * 1.42 + 5)


# Reading formulas back, for showing a workbook without Excel


class _Sums:
    """Works out the plain formulas VOID writes. Anything else stays blank rather than wrong."""

    def __init__(self, ws: Worksheet) -> None:
        self.ws = ws
        self.busy: set[str] = set()
        self.known: dict[str, Any] = {}

    def cell(self, name: str) -> Any:
        name = name.replace("$", "").upper()
        if name in self.known:
            return self.known[name]
        if name in self.busy:
            raise ValueError("circular")
        self.busy.add(name)
        value = self.ws[name].value
        if isinstance(value, str) and value.startswith("=") and self.ws[name].data_type == "f":
            value = self.work(value[1:])
        self.busy.discard(name)
        self.known[name] = value
        return value

    def work(self, text: str) -> Any:
        self_tokens: list[str] = re.findall(
            r'"[^"]*"|\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?|\d+(?:\.\d+)?|[A-Za-z]+|<>|<=|>=|[-+*/^&%=<>(),]',
            text,
        )
        if re.sub(r"\s", "", "".join(self_tokens)) != re.sub(r"\s", "", text):
            raise ValueError("unknown formula")
        tokens = self_tokens
        at = 0

        def peek() -> str:
            return tokens[at] if at < len(tokens) else ""

        def take() -> str:
            nonlocal at
            at += 1
            return tokens[at - 1]

        def num(v: Any) -> float:
            if v is None or v == "":
                return 0.0
            if isinstance(v, bool | int | float):
                return float(v)
            raise ValueError("not a number")

        def compare() -> Any:
            left = join()
            while peek() in ("=", "<>", "<", ">", "<=", ">="):
                op, right = take(), join()
                a, b = (
                    (left, right)
                    if isinstance(left, str) or isinstance(right, str)
                    else (num(left), num(right))
                )
                left = (
                    {"=": a == b, "<>": a != b}[op]
                    if op in ("=", "<>")
                    else {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
                )
            return left

        def join() -> Any:
            left = add()
            while peek() == "&":
                take()
                left = f"{'' if left is None else left}{add()}"
            return left

        def add() -> Any:
            left = times()
            while peek() in ("+", "-"):
                op, right = take(), times()
                left = num(left) + num(right) if op == "+" else num(left) - num(right)
            return left

        def times() -> Any:
            left = power()
            while peek() in ("*", "/"):
                op, right = take(), power()
                left = num(left) * num(right) if op == "*" else num(left) / num(right)
            return left

        def power() -> Any:
            left = unary()
            while peek() == "^":
                take()
                left = num(left) ** num(unary())
            return left

        def unary() -> Any:
            if peek() in ("-", "+"):
                return (-1 if take() == "-" else 1) * num(unary())
            value = atom()
            while peek() == "%":
                take()
                value = num(value) / 100
            return value

        def atom() -> Any:
            token = take()
            if token == "(":  # noqa: S105 - a bracket
                value = compare()
                take()
                return value
            if token.startswith('"'):
                return token[1:-1]
            if re.fullmatch(r"\d+(\.\d+)?", token):
                return float(token)
            if ":" in token:
                return [self.cell(c.coordinate) for row in self.ws[token.replace("$", "")] for c in row]
            if peek() == "(":
                take()
                given = []
                while peek() != ")":
                    given.append(compare())
                    if peek() == ",":
                        take()
                take()
                return self.call(token.upper(), given)
            return self.cell(token)

        value = compare()
        if at != len(tokens):
            raise ValueError("unread formula")
        return value

    def call(self, name: str, given: list[Any]) -> Any:
        flat = [v for g in given for v in (g if isinstance(g, list) else [g])]
        figures = [float(v) for v in flat if isinstance(v, int | float) and not isinstance(v, bool)]
        if name == "IF":
            return given[1] if given[0] else given[2] if len(given) > 2 else False
        if name in ("SUMIF", "COUNTIF"):
            kept = [i for i, v in enumerate(given[0]) if self._meets(v, given[1])]
            if name == "COUNTIF":
                return len(kept)
            from_row = given[2] if len(given) > 2 else given[0]
            return sum(float(from_row[i]) for i in kept if isinstance(from_row[i], int | float))
        if name == "COUNT":
            return len(figures)
        if name == "COUNTA":
            return sum(v is not None for v in flat)
        if name == "ABS":
            return abs(figures[0])
        if name == "ROUND":
            shift = 10 ** int(given[1])
            return float(int(abs(figures[0]) * shift + 0.5) / shift) * (1 if figures[0] >= 0 else -1)
        if name == "MEDIAN":
            in_order, middle = sorted(figures), len(figures) // 2
            return in_order[middle] if len(figures) % 2 else (in_order[middle - 1] + in_order[middle]) / 2
        if name == "SUM":
            return sum(figures)
        if name == "AVERAGE":
            return sum(figures) / len(figures)
        if name in ("MIN", "MAX"):
            return min(figures) if name == "MIN" else max(figures)
        raise ValueError(name)

    @staticmethod
    def _meets(value: Any, rule: Any) -> bool:
        m = re.fullmatch(r"(<>|<=|>=|<|>|=)?(.*)", str(rule))
        op, want = (m[1] or "=", m[2]) if m else ("=", str(rule))
        try:
            a: Any = float(value)
            b: Any = float(want)
        except (TypeError, ValueError):
            a, b = str(value or "").lower(), want.lower()
        return bool({"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op])


def worked_out(ws: Worksheet) -> dict[str, Any]:
    """What every formula of the sheet comes to, where VOID can tell."""
    sums = _Sums(ws)
    out: dict[str, Any] = {}
    for row in ws.iter_rows():
        for c in row:
            if c.data_type == "f":
                try:
                    out[c.coordinate] = sums.cell(c.coordinate)
                except (
                    ValueError,
                    TypeError,
                    ZeroDivisionError,
                    IndexError,
                    KeyError,
                    RecursionError,
                    StopIteration,
                    AttributeError,
                ):
                    out[c.coordinate] = None
                    sums.busy.clear()
    return out


def shown(value: Any, form: str) -> str:
    """A cell as it reads in Excel, for the common formats."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime | date):
        clock = isinstance(value, datetime) and (value.hour or value.minute)
        return f"{value.day} {value:%b %Y}" + (f" {value:%H:%M}" if clock else "")
    if not isinstance(value, int | float):
        return str(value)
    if "%" in form:
        places = len(m[1]) if (m := re.search(r"\.(0+)%", form)) else 0
        return f"{value * 100:.{places}f}%"
    sign = m[1] if (m := re.search(r'"?([$\u20ac\u00a3\u20b9\u00a5])"?', form)) else ""
    if "0.0" in form or "#,##0" in form or sign:
        places = len(m[1]) if (m := re.search(r"\.(0+)", form)) else 0
        said = f"{abs(value):,.{places}f}"
        return ("-" if value < 0 else "") + sign + said
    return (
        f"{value:g}"
        if isinstance(value, float) and abs(value) < 1e9 and not float(value).is_integer()
        else f"{value:.0f}"
        if isinstance(value, float)
        else str(value)
    )
