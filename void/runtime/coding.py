"""Code mode: answers about the folder that is open in the editor, and changes to it.

The model never writes a file here. It gives whole files or exact replacements, the editor shows them beside the old
text, and the owner takes them or leaves them.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from void.runtime.persona import SOUL

# Above this many lines a file is changed in pieces: writing it out again would take a local model minutes.
WHOLE_FILE_LINES = 160
_FILE_CHARS = 18_000
_FILES = 80
_FENCE = re.compile(r"^\s*```[^\n]*\n(.*?)\n?```\s*$", re.DOTALL)


class CodeContext(BaseModel):
    """What is open in the editor while the owner writes in the chat."""

    model_config = ConfigDict(extra="forbid")
    folder: str = Field(default="", max_length=120)
    files: list[str] = Field(default_factory=list, max_length=200)
    path: str | None = Field(default=None, max_length=400)
    text: str | None = Field(default=None, max_length=60_000)
    selected: str | None = Field(default=None, max_length=20_000)


_RULES = """\
# Code mode
You are pair-programming in V.O.I.D.'s code editor. The folder and the open file are below. Answer like a senior
engineer: the point first, short, no filler. When something is asked about the code, answer it from the code shown.

When code should change or be made:
- Give every changed or new file in a fenced block. Its opening line holds the language and the file, both on that one
  line, like ```js title=src/app.js
- {how}
- Change only what was asked. Keep names, style and everything else as they are. No placeholders, no "rest of the code".
- Say in one or two sentences what changed. Do not claim that a file is saved: the owner takes the change with one
  click under the block.
- For a command to run, give it in a ```powershell block without a title.
- If you need a file that is not shown, say which one."""
_WHOLE = "Write the whole file, from the first line to the last."
_PARTS = """\
{path} is long, so give only the parts that change, as one or more of these inside its block, each with enough of the
  old lines, copied exactly, to be found once:
<<<<<<< SEARCH
old lines
=======
new lines
>>>>>>> REPLACE
  A new or short file is written whole."""


def around(text: str, selected: str | None, most: int = _FILE_CHARS) -> str:
    """The file, or as much of it as fits, near what is selected."""
    if len(text) <= most:
        return text
    at = max(0, text.find(selected)) if selected else 0
    start = max(0, min(at - most // 3, len(text) - most))
    start = text.rfind("\n", 0, start) + 1
    end = text.find("\n", start + most)
    end = len(text) if end < 0 else end
    before = "" if start == 0 else f"[... {text.count(chr(10), 0, start)} lines before this ...]\n"
    after = "" if end >= len(text) else f"\n[... {text.count(chr(10), end)} lines after this ...]"
    return before + text[start:end] + after


def instructions(code: CodeContext) -> str:
    """The rules and what is open, as a system prompt."""
    long = code.text is not None and code.text.count("\n") > WHOLE_FILE_LINES
    parts = [_RULES.format(how=_PARTS.format(path=code.path) if long else _WHOLE)]
    listed = "\n".join(code.files[:_FILES])
    more = f"\n... and {len(code.files) - _FILES} more" if len(code.files) > _FILES else ""
    parts.append(f"# The open folder: {code.folder or 'none'}\n{listed or 'It is empty.'}{more}")
    if code.path and code.text is not None:
        parts.append(f"# The open file: {code.path}\n<file>\n{around(code.text, code.selected)}\n</file>")
    if code.selected:
        parts.append(f"# Selected by the owner\n<selected>\n{code.selected}\n</selected>")
    return "\n\n".join(parts)


def messages(code: CodeContext, history: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    today = f"Today is {datetime.now():%A, %d %B %Y}."
    return [
        {"role": "system", "content": f"{SOUL}\n\n{today}\n\n{instructions(code)}"},
        *history,
        {"role": "user", "content": text},
    ]


_EDIT = """\
You change code in an editor. You get a file with one part between <change> and </change>, and what to do with it.
Answer with the new text for that part only: no explanation, no Markdown fence, no markers. Keep the indentation and the
style of the file. Everything outside the part stays as it is, so do not repeat it. When the part is empty, write what
belongs there."""


def edit_messages(path: str, text: str, start: int, end: int, ask: str) -> list[dict[str, Any]]:
    """`start` and `end` are the first and last line that change, counted from 1."""
    lines = text.split("\n")
    part = "\n".join(lines[start - 1 : end])
    room = max(4_000, _FILE_CHARS - len(part)) // 2
    before = "\n".join(lines[: start - 1])[-room:]
    after = "\n".join(lines[end:])[:room]
    shown = f"{before}\n<change>\n{part}\n</change>\n{after}"
    return [
        {"role": "system", "content": _EDIT},
        {"role": "user", "content": f"File: {path}\n\n{shown}\n\nWhat to do: {ask}"},
    ]


def bare_code(answer: str) -> str:
    """The code alone. Small models put it in a fence or repeat the markers all the same."""
    text = answer.strip("\n")
    if match := _FENCE.match(text):
        text = match.group(1)
    return re.sub(r"^\s*</?change>[ \t]*\n?|\n?[ \t]*</?change>\s*$", "", text)
