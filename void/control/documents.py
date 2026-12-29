"""Create Office files in the VOID workspace and open them.

Files are always new: a name that exists gets a number, so nothing the owner has is overwritten. Content may
come from a model that has read web pages, so spreadsheet formulas are limited to plain calculation and only
document types VOID itself writes can be opened.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from docx import Document
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from void.control.windows import launch_notepad, list_visible_windows

if sys.platform == "win32":
    import winreg

Cell = str | int | float | bool | None

OPENABLE = frozenset(
    {
        ".xlsx",
        ".docx",
        ".pptx",
        ".txt",
        ".md",
        ".csv",
        ".json",
        ".png",
        ".py",
        ".js",
        ".ts",
        ".html",
        ".css",
    }
)
PREVIEW_TEXT = frozenset(
    {
        ".txt",
        ".md",
        ".csv",
        ".json",
        ".py",
        ".js",
        ".ts",
        ".html",
        ".css",
        ".tsx",
        ".jsx",
        ".rs",
        ".go",
        ".toml",
        ".log",
        ".htm",
        ".pptx",
        ".xml",
        ".yaml",
        ".yml",
    }
)
PREVIEW_MAX_CHARS = 120_000
SAFE_FUNCTIONS = frozenset(
    {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "ROUND", "IF", "SUMIF", "COUNTIF", "ABS", "MEDIAN"}
)
_FORMULA_CHARS = re.compile(r"=[A-Za-z0-9_$:,.()+\-*/%<>=& \"]+")
_NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d+)?")
_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)")


def new_file(workspace: Path, folder: str, name: str, suffix: str) -> Path:
    """A path in `workspace/folder` that does not exist yet. Only the plain name is taken from the caller."""
    stem = re.split(r"[\\/]", name)[-1]
    if stem.lower().endswith(suffix):
        stem = stem[: -len(suffix)]
    stem = re.sub(r"[^\w \-]", "", stem).strip()[:80] or "untitled"
    if _RESERVED.fullmatch(stem):
        stem = f"{stem} file"
    parent = workspace / folder
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / f"{stem}{suffix}"
    n = 2
    while path.exists():
        path = parent / f"{stem} ({n}){suffix}"
        n += 1
    return path


def is_safe_formula(value: str) -> bool:
    if not _FORMULA_CHARS.fullmatch(value):
        return False
    return all(f.upper() in SAFE_FUNCTIONS for f in re.findall(r"([A-Za-z_][A-Za-z0-9_.]*)\s*\(", value))


_MONEY = re.compile(r"(-?)([$\u20ac\u00a3\u20b9])\s?((?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)")


def _money(value: Cell) -> tuple[float, str] | None:
    """ "$1,200" as a real number plus its display format. As text, Excel would total it as zero."""
    if isinstance(value, str) and (m := _MONEY.fullmatch(value.strip())):
        amount = float(m[3].replace(",", ""))
        return (-amount if m[1] else amount), f'"{m[2]}"#,##0.00'
    return None


def _typed(value: Cell) -> Cell:
    """Models often send numbers as text; store them as numbers so sums work. Leading zeros stay text."""
    if isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
        number = float(value)
        return int(number) if number.is_integer() and "." not in value else number
    return value


def write_spreadsheet(path: Path, sheet_name: str, headers: list[str], rows: list[list[Cell]]) -> bool:
    book = Workbook()
    sheet = book.active
    sheet.title = re.sub(r"[\[\]:*?/\\]", "", sheet_name)[:31] or "Sheet1"
    table: list[list[Cell]] = [list(headers), *rows]
    formats: dict[int, str] = {}
    for r, row in enumerate(table, start=1):
        for c, value in enumerate(row, start=1):
            cell = sheet.cell(row=r, column=c)
            money = _money(value) if r > 1 else None
            if money is not None:
                cell.value, cell.number_format = money
                formats[c] = money[1]
            else:
                cell.value = _typed(value) if r > 1 else value
            if isinstance(value, str) and value.startswith("=") and not is_safe_formula(value):
                cell.data_type = "s"  # keep it visible as text; it never runs
    for column, number_format in formats.items():
        for r in range(2, len(table) + 1):
            if sheet.cell(row=r, column=column).data_type == "f":
                sheet.cell(row=r, column=column).number_format = number_format
    for c in range(1, len(headers) + 1):
        head = sheet.cell(row=1, column=c)
        head.font = Font(bold=True, color="FFFFFF")
        head.fill = PatternFill("solid", fgColor="1F4E78")
        widest = max(len(str(sheet.cell(row=r, column=c).value or "")) for r in range(1, len(rows) + 2))
        sheet.column_dimensions[get_column_letter(c)].width = min(60, max(10, widest + 3))
    sheet.freeze_panes = "A2"
    book.save(path)
    check = load_workbook(path)
    try:
        ws = check.active
        return ws.max_row == len(rows) + 1 and [c.value for c in ws[1]][: len(headers)] == list(headers)
    finally:
        check.close()


_BOLD = re.compile(r"\*\*(.+?)\*\*")


def write_document(path: Path, title: str, body: str) -> bool:
    """`body` is simple Markdown: headings, bullets, numbered lists, bold and paragraphs."""
    doc = Document()
    doc.add_heading(title, level=0)
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        if m := re.match(r"(#{1,4})\s+(.*)", line):
            doc.add_heading(m[2], level=len(m[1]))
            continue
        style = None
        if m := re.match(r"[-*]\s+(.*)", line):
            style, line = "List Bullet", m[1]
        elif m := re.match(r"\d+[.)]\s+(.*)", line):
            style, line = "List Number", m[1]
        paragraph = doc.add_paragraph(style=style)
        for i, part in enumerate(_BOLD.split(line)):
            if part:
                paragraph.add_run(part).bold = i % 2 == 1
    doc.save(str(path))
    reopened = Document(str(path))
    return bool(reopened.paragraphs) and reopened.paragraphs[0].text == title


_APPS = {".xlsx": "excel.exe", ".docx": "winword.exe", ".pptx": "powerpnt.exe"}


def _installed_app(exe: str) -> Path | None:
    """The app's registered install path (machine-wide App Paths, which needs admin rights to change)."""
    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            value = str(winreg.QueryValueEx(handle, "")[0]).strip('"')
    except OSError:
        return None
    path = Path(value)
    return path if path.name.lower() == exe and path.is_file() else None


def open_file(workspace: Path, path: Path, timeout_s: float = 20.0) -> bool:
    """Open one of VOID's own files. True only when a window showing the file was seen.

    Excel and Word are started directly: without a chosen default app, Windows shows "Pick an app" instead.
    """
    target = path.resolve(strict=True)
    if not target.is_relative_to(workspace.resolve()) or not target.is_file():
        raise ValueError("only files in the VOID workspace can be opened")
    suffix = target.suffix.lower()
    if suffix not in OPENABLE:
        raise ValueError(f"{suffix} files are not opened by VOID")
    app = _installed_app(_APPS[suffix]) if suffix in _APPS else None
    # Code stays with the OS default association — Notepad only for plain notes.
    if suffix in {".txt", ".md", ".csv", ".json"}:
        launch_notepad(target)
    elif suffix in {".py", ".js", ".ts", ".html", ".css"}:
        os.startfile(target)  # noqa: S606
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for window in list_visible_windows():
                title = str(window["title"])
                if target.name in title or target.stem in title:
                    return True
            time.sleep(0.3)
        return True
    elif app is not None:
        subprocess.Popen(  # noqa: S603
            [str(app), str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        os.startfile(target)  # noqa: S606
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for window in list_visible_windows():
            title = str(window["title"])
            if title.startswith((target.name, target.stem)) and window["process"] != "OpenWith.exe":
                return True
        time.sleep(0.3)
    return False


def reveal_file(workspace: Path, path: Path) -> bool:
    """Select the file in Explorer. Only workspace files."""
    target = path.resolve(strict=True)
    if not target.is_relative_to(workspace.resolve()) or not target.is_file():
        raise ValueError("only files in the VOID workspace can be shown")
    # /select highlights the file; the working directory is irrelevant.
    explorer = Path(os.environ.get("WINDIR", r"C:\Windows")) / "explorer.exe"
    subprocess.Popen(  # noqa: S603
        [str(explorer), f"/select,{target}"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return True


_SKIP_DIRS = {".scratch", ".git", "__pycache__", "node_modules"}
_TREE_LIMIT = 400


def list_tree(root: Path) -> list[dict[str, str]]:
    """Workspace files and folders for the Code workbench. Hidden and scratch stay out."""
    base = root.resolve()
    if not base.is_dir():
        return []
    found: list[dict[str, str]] = []
    for path in sorted(base.rglob("*")):
        if any(part in _SKIP_DIRS or part.startswith(".") for part in path.relative_to(base).parts):
            continue
        rel = path.relative_to(base).as_posix()
        found.append({"path": rel, "name": path.name, "kind": "dir" if path.is_dir() else "file"})
        if len(found) >= _TREE_LIMIT:
            break
    return found


def write_workspace_file(root: Path, relative: str, text: str) -> Path:
    """Overwrite or create a text file inside the workspace. Caller already resolved the path."""
    from void.security.paths import resolve_in_workspace

    path = resolve_in_workspace(root, relative)
    if path.suffix.lower() not in PREVIEW_TEXT | {
        ".html",
        ".htm",
        ".css",
        ".js",
        ".ts",
        ".tsx",
        ".jsx",
        ".py",
        ".json",
        ".md",
        ".txt",
    }:
        raise ValueError("this file type cannot be edited here")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def import_owner_file(root: Path, name: str, data: bytes) -> Path:
    """Copy an owner-picked file into workspace/inbox. Any format is kept."""
    if len(data) > 8_000_000:
        raise ValueError("this file is too large to attach")
    suffix = Path(name).suffix.lower() or ".bin"
    if len(suffix) > 12 or not re.fullmatch(r"\.[A-Za-z0-9]+", suffix):
        suffix = ".bin"
    path = new_file(root, "inbox", name, suffix)
    path.write_bytes(data)
    return path


def make_workspace_folder(root: Path, relative: str) -> Path:
    from void.security.paths import resolve_in_workspace

    path = resolve_in_workspace(root, relative)
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_preview(path: Path) -> tuple[str, str | None]:
    """Kind and optional text for an in-app preview. Spreadsheets and Word docs return readable text."""
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "image", None
    if suffix == ".xlsx":
        return "table", _preview_xlsx(path)
    if suffix == ".docx":
        return "text", _preview_docx(path)
    if suffix in {".html", ".htm"}:
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        if len(text) > PREVIEW_MAX_CHARS:
            text = text[:PREVIEW_MAX_CHARS] + "\n\n… (truncated)"
        return "text", text
    if suffix == ".pptx":
        return "office", _preview_pptx(path)
    if suffix in PREVIEW_TEXT:
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        if len(text) > PREVIEW_MAX_CHARS:
            text = text[:PREVIEW_MAX_CHARS] + "\n\n… (truncated)"
        return "text", text
    raw = path.read_bytes()
    sample = raw[:4096]
    if sample and b"\x00" not in sample:
        text = raw.decode("utf-8", errors="replace")
        if len(text) > PREVIEW_MAX_CHARS:
            text = text[:PREVIEW_MAX_CHARS] + "\n\n… (truncated)"
        return "text", text
    return "file", None


def _preview_pptx(path: Path) -> str:
    """Slide text from a PowerPoint file, without launching PowerPoint."""
    import zipfile
    from xml.etree import ElementTree

    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    chunks: list[str] = []
    with zipfile.ZipFile(path) as zf:
        slides = sorted(n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
        for i, name in enumerate(slides[:40], start=1):
            root = ElementTree.fromstring(zf.read(name))  # noqa: S314 - expat refuses entity floods
            bits = [t.text.strip() for t in root.findall(".//a:t", ns) if t.text and t.text.strip()]
            chunks.append(f"Slide {i}\n" + ("\n".join(bits) if bits else "(empty slide)"))
    text = "\n\n".join(chunks) if chunks else "(empty presentation)"
    if len(text) > PREVIEW_MAX_CHARS:
        return text[:PREVIEW_MAX_CHARS] + "\n\n… (truncated)"
    return text


def _preview_xlsx(path: Path) -> str:
    book = load_workbook(path, data_only=False, read_only=True)
    chunks: list[str] = []
    for sheet in book.worksheets[:6]:
        chunks.append(f"## {sheet.title}")
        rows: list[str] = []
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i >= 80:
                rows.append("… (more rows)")
                break
            cells = ["" if c is None else str(c)[:200] for c in row]
            if any(cells):
                rows.append(" | ".join(cells))
        chunks.append("\n".join(rows) if rows else "(empty sheet)")
    book.close()
    text = "\n\n".join(chunks)
    if len(text) > PREVIEW_MAX_CHARS:
        return text[:PREVIEW_MAX_CHARS] + "\n\n… (truncated)"
    return text


def _preview_docx(path: Path) -> str:
    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables[:10]:
        for row in table.rows[:40]:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    text = "\n\n".join(parts) if parts else "(empty document)"
    if len(text) > PREVIEW_MAX_CHARS:
        return text[:PREVIEW_MAX_CHARS] + "\n\n… (truncated)"
    return text
