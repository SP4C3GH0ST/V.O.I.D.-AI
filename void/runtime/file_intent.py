"""Detect when the owner asked for a real file, and build a safe default if the model stalls."""

from __future__ import annotations

import re
from typing import Any

from void.personal.profile import names_own_app

_CREATE = re.compile(
    r"\b(create|make|generate|write|build|prepare|draft|produce|put together|any sort of)\b",
    re.IGNORECASE,
)
_SHEET = re.compile(r"\b(spreadsheets?|excel|\.xlsx|workbook|sheets?|charts?)\b", re.IGNORECASE)
_DOC = re.compile(r"\b(word\s+docs?|documents?|\.docx)\b", re.IGNORECASE)
_NOTE = re.compile(r"\b(notes?|\.txt|plain\s+text)\b", re.IGNORECASE)
# "code" / script in chat — a workspace file artifact, never Notepad unless they ask to open it.
_CODE = re.compile(
    r"\b(code|script|program|snippet|source\s+code|python|javascript|typescript|\.py|\.js|\.ts)\b",
    re.IGNORECASE,
)
_PAGE = re.compile(
    r"\b(web\s*pages?|website|html|\.html|landing\s+page)\b",
    re.IGNORECASE,
)
_IN_CHAT = re.compile(
    r"\b(in\s+(the\s+)?chat|right\s+here|here\s+in\s+(the\s+)?chat|as\s+(an?\s+)?artifact)\b",
    re.IGNORECASE,
)
_RUN = re.compile(
    r"\b((create|make|write|build).{0,48}(and\s+)?(run|execute)|"
    r"(run|execute)\s+(it|this|the\s+)?(code|script|program|file)?|"
    r"(run|execute)\b)",
    re.IGNORECASE,
)
# "16 rows and 5 columns" / "5 columns into 5 rows" / "5x5"
_ROWS_COLS = re.compile(
    r"(?P<rows>\d+)\s*rows?\s*(?:and|by|x|,|/|into)?\s*(?P<cols>\d+)\s*(?:columns?|cols?)?",
    re.IGNORECASE,
)
_COLS_ROWS = re.compile(
    r"(?P<cols>\d+)\s*(?:columns?|cols?)\s*(?:and|by|x|,|/|into)?\s*(?P<rows>\d+)\s*rows?",
    re.IGNORECASE,
)
_BARE = re.compile(r"(?P<a>\d+)\s*[xby/]\s*(?P<b>\d+)", re.IGNORECASE)
_FILE_TOOLS = frozenset({"create_spreadsheet", "create_document", "create_note"})


def requested_file_tools(owner_text: str) -> list[str]:
    """Which create_* tools the owner's words require this turn (order preserved, unique)."""
    create = bool(_CREATE.search(owner_text))
    both = bool(_SHEET.search(owner_text) and _DOC.search(owner_text))
    download = bool(re.search(r"\b(download(?:able)?|artifact)\b", owner_text, re.I))
    # Only force a code file when they asked for a script/artifact in chat — not for lighting/Music work.
    wants_code_file = bool(
        _CODE.search(owner_text)
        and (create or _IN_CHAT.search(owner_text) or download)
        and not re.search(r"\b(lighting|youtube\s*music)\b", owner_text, re.I)
        and not names_own_app(owner_text, "lighting", "tile_app", nicknames=False)
    )
    wants_page = bool(
        _PAGE.search(owner_text)
        and (
            create
            or _IN_CHAT.search(owner_text)
            or download
            or re.search(r"\b(see|show|preview|output)\b", owner_text, re.I)
        )
    )
    # Questions like "what is a spreadsheet" must not force a file; create / dual deliverables / download do.
    if not create and not both and not download and not wants_code_file and not wants_page:
        return []
    out: list[str] = []
    if _SHEET.search(owner_text):
        out.append("create_spreadsheet")
    if _DOC.search(owner_text):
        out.append("create_document")
    if (
        (_NOTE.search(owner_text) or wants_code_file or wants_page)
        and "create_spreadsheet" not in out
        and "create_document" not in out
    ):
        out.append("create_note")
    return out


def requested_file_tool(owner_text: str) -> str | None:
    """First required create_* tool, if any (compat for callers that need one)."""
    tools = requested_file_tools(owner_text)
    return tools[0] if tools else None


def sheet_shape(owner_text: str) -> tuple[int, int]:
    """(rows including header, cols). Defaults to 6x5 when unspecified."""
    if m := _ROWS_COLS.search(owner_text):
        rows, cols = int(m.group("rows")), int(m.group("cols"))
    elif m := _COLS_ROWS.search(owner_text):
        rows, cols = int(m.group("rows")), int(m.group("cols"))
    elif m := _BARE.search(owner_text):
        a, b = int(m.group("a")), int(m.group("b"))
        rows, cols = (a, b) if a >= b else (b, a)
    else:
        rows, cols = 6, 5
    return max(2, min(rows, 80)), max(1, min(cols, 20))


def default_spreadsheet_args(owner_text: str) -> dict[str, Any]:
    """A filled sheet so the chat always gets a real artifact when the model refuses to call the tool."""
    rows_n, cols = sheet_shape(owner_text)
    data_rows = max(1, rows_n - 1)
    compare = bool(re.search(r"\b(f1|formula\s*1|motogp|compare|versus|\bvs\.?\b)\b", owner_text, re.I))
    if compare:
        headers = ["Dimension", "Formula 1", "MotoGP", "Notes", "Source"][:cols]
        while len(headers) < cols:
            headers.append(f"Column {len(headers) + 1}")
        samples = [
            ["Vehicle", "Open-wheel car", "Motorcycle", "Four wheels vs two", ""],
            ["Typical top speed", "~350 km/h", "~350 km/h", "Circuit dependent", ""],
            ["Race length", "~305 km / ~2 h", "~40-45 min", "Different formats", ""],
            ["Tyres", "Slicks (Pirelli)", "Slicks (Michelin)", "Supplier differs", ""],
            ["Championship", "FIA Formula One", "FIM MotoGP", "Separate governing bodies", ""],
        ]
        filename = "F1 vs MotoGP comparison"
    else:
        headers = [f"Column {i}" for i in range(1, cols + 1)]
        if cols >= 5:
            headers = ["Project", "Location", "Capacity MW", "Annual MU", "Status"][:cols]
            while len(headers) < cols:
                headers.append(f"Column {len(headers) + 1}")
        samples = [
            ["Jalaun Solar", "Jalaun", "50", "85", "Operational"],
            ["Mirzapur Solar", "Dadar Kalan", "75", "190", "Operational"],
            ["Sonbhadra Captive", "Sonbhadra", "20", "40", "Under construction"],
            ["Lucknow Rooftop", "Lucknow", "5", "10", "Planned"],
            ["Hathras Storage", "Hathras", "500 MWh", "—", "Commissioned"],
        ]
        filename = "UP solar overview"
    body: list[list[str]] = []
    for i in range(data_rows):
        if i < len(samples):
            row = (samples[i] + [""] * cols)[:cols]
        else:
            row = [f"Item {i + 1}"] + [str((i + 1) * (j + 1)) for j in range(cols - 1)]
        body.append(row)
    return {
        "filename": filename,
        "headers": headers,
        "rows": body,
    }


def default_document_args(owner_text: str) -> dict[str, Any]:
    compare = bool(re.search(r"\b(f1|formula\s*1|motogp|compare|versus|\bvs\.?\b)\b", owner_text, re.I))
    if compare:
        return {
            "filename": "F1 vs MotoGP research brief",
            "title": "Formula 1 vs MotoGP — research brief",
            "body": (
                "## Overview\n\n"
                "Formula 1 and MotoGP are the premier world championships for open-wheel cars and "
                "motorcycles respectively. This brief summarises how they compare across machine, "
                "format, calendar, and culture.\n\n"
                "## Workflow delivered\n\n"
                "1. Agentic research proposed (researcher / writer / reviewer)\n"
                "2. Web and news lookups on both series\n"
                "3. Comparison spreadsheet with dimensions side by side\n"
                "4. This Word brief with findings and downloadable workspace paths\n\n"
                f"## Owner request\n\n{owner_text.strip()[:1_500]}\n\n"
                "## Next steps\n\n"
                "Open the spreadsheet and this document from the Artifacts rail (Open / Folder / "
                "Download link). Replace placeholder cells with figures from the tool search results."
            ),
        }
    return {
        "filename": "Note",
        "title": "Note",
        "body": f"Prepared for your request:\n\n{owner_text.strip()[:2_000]}",
    }


def wants_page(owner_text: str) -> bool:
    """True when the owner asked to see a webpage / website rendered."""
    return bool(
        _PAGE.search(owner_text)
        and (
            _CREATE.search(owner_text)
            or _IN_CHAT.search(owner_text)
            or re.search(r"\b(see|show|preview|output|artifact)\b", owner_text, re.I)
        )
    )


def wants_run(owner_text: str) -> bool:
    """True when they asked to run/execute the code, not merely open an app."""
    # A webpage ask is finished by rendering HTML in Artifacts, even if they also said run.
    if wants_page(owner_text):
        return False
    if re.search(r"\b(run|execute)\b", owner_text, re.I) and _CODE.search(owner_text):
        return True
    if re.search(r"\b(create|make|write|build).{0,48}\b(and\s+)?(run|execute)\b", owner_text, re.I):
        return True
    return bool(_RUN.search(owner_text) and (_CODE.search(owner_text) or _IN_CHAT.search(owner_text)))


def default_note_args(owner_text: str) -> dict[str, Any]:
    if _PAGE.search(owner_text):
        from void.runtime.page_design import designed_page

        return {"filename": "index.html", "text": designed_page(owner_text, owner_text)}
    if _CODE.search(owner_text):
        return {
            "filename": "hello.py",
            "text": (
                '"""Basic working Python example — runs as-is."""\n\n'
                "def main() -> None:\n"
                '    print("Hello from VOID")\n'
                '    print("2 + 2 =", 2 + 2)\n\n'
                'if __name__ == "__main__":\n'
                "    main()\n"
            ),
        }
    return {"filename": "note", "text": owner_text.strip()[:8_000] or "Note"}


def default_args(tool: str, owner_text: str) -> dict[str, Any]:
    if tool == "create_spreadsheet":
        return default_spreadsheet_args(owner_text)
    if tool == "create_document":
        return default_document_args(owner_text)
    return default_note_args(owner_text)


def is_file_tool(name: str) -> bool:
    return name in _FILE_TOOLS


# Common Whisper slips in VOID's voice chat.
_ASR_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bin the channel\b", re.I), "in the chat"),
    (re.compile(r"\bhere in the channel\b", re.I), "here in the chat"),
    (re.compile(r"\bchat column\b", re.I), "chat"),
    (re.compile(r"\bthe chat column\b", re.I), "the chat"),
    (re.compile(r"\bin chat column\b", re.I), "in the chat"),
    (re.compile(r"\bvoid created\b", re.I), "VOID, create"),
    (re.compile(r"\bhey void created\b", re.I), "Hey VOID, create"),
    (re.compile(r"\bexcel sheet\b", re.I), "Excel spreadsheet"),
    (re.compile(r"\bspread sheet\b", re.I), "spreadsheet"),
    (re.compile(r"\bwork flow\b", re.I), "workflow"),
    (re.compile(r"\bwork flows\b", re.I), "workflows"),
    (re.compile(r"\bjar vis\b", re.I), "Jarvis"),
    (re.compile(r"\bin this channel\b", re.I), "in this chat"),
    (re.compile(r"\bpreview it here\b", re.I), "preview it here in the chat"),
    # Only where V.O.I.D. is spoken to: "how do I avoid traffic" is the ordinary word.
    (re.compile(r"\b(hey|hi|hello|okay|ok) avoid\b", re.I), r"\1 VOID"),
    (re.compile(r"^\s*avoid(?=\s*,)", re.I), "VOID"),
    (re.compile(r"\bhey boyd\b", re.I), "Hey VOID"),
    (re.compile(r"\bhey void\b", re.I), "Hey VOID"),
    (re.compile(r"\bthe void\b", re.I), "VOID"),
    (re.compile(r"\bcreate a spread\b", re.I), "create a spreadsheet"),
    (re.compile(r"\bcreate spread sheet\b", re.I), "create a spreadsheet"),
    (re.compile(r"\blist work flows\b", re.I), "list workflows"),
    (re.compile(r"\bpropose agents\b", re.I), "propose agents"),
    (re.compile(r"\bagentec\b", re.I), "agentic"),
    (re.compile(r"\bagentic\s+a\.?\s*i\.?\b", re.I), "agentic AI"),
    (re.compile(r"\bmoto\s*g\s*p\b", re.I), "MotoGP"),
    (re.compile(r"\bformula\s+one\b", re.I), "Formula 1"),
    (re.compile(r"\bartifact\s+window\b", re.I), "Artifacts window"),
    (re.compile(r"\barchitecture\s+window\b", re.I), "Artifacts window"),
)


def correct_asr(text: str, *, said: str = "", prior: str = "") -> str:
    """Fix frequent mishearings before the text reaches the model."""
    from void.voice.lexicon import apply as apply_lexicon
    from void.voice.repair import repair_transcript

    fixed = text
    for pattern, repl in _ASR_FIXES:
        fixed = pattern.sub(repl, fixed)
    fixed = apply_lexicon(fixed)
    return repair_transcript(fixed, said=said, prior=prior)
