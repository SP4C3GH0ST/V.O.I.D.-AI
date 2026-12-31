"""Code mode: what the model is told about the open folder, and what comes back."""

import json
from pathlib import Path
from typing import Any

import httpx

from tests.test_assistant_runtime import MODEL, _reply, _run
from void.runtime import coding
from void.runtime.assistant import AssistantRuntime
from void.runtime.base import Completed, ToolStarted
from void.runtime.coding import CodeContext

PAGE = CodeContext(
    folder="clock", files=["index.html", "style.css"], path="style.css", text="h1 {\n  color: red;\n}\n"
)


def _made(folder: Path) -> list[Path]:
    return list(folder.rglob("*"))


async def test_a_question_beside_the_editor_is_answered_from_the_open_file(tmp_path: Path) -> None:
    said = "Here:\n```css title=style.css\nh1 {\n  color: blue;\n}\n```"
    chunks, bodies = await _run(
        tmp_path, lambda _n, _b: _reply(said), text="make the page heading blue", code=PAGE
    )
    # One answer in the chat, and nothing written or opened.
    assert isinstance(chunks[-1], Completed) and chunks[-1].text == said
    assert not any(isinstance(c, ToolStarted) for c in chunks)
    assert not _made(tmp_path)
    assert len(bodies) == 1 and not bodies[0]["tools"]
    system = bodies[0]["messages"][0]["content"]
    assert "color: red;" in system and "index.html" in system and "title=" in system
    assert bodies[0]["messages"][-1]["content"] == "make the page heading blue"


async def test_thinking_that_used_up_the_answer_is_not_the_end(tmp_path: Path) -> None:
    empty = httpx.Response(200, text=json.dumps({"message": {"content": "", "thinking": "hm"}, "done": True}))
    chunks, bodies = await _run(
        tmp_path, lambda n, _b: empty if n == 1 else _reply("Done."), text="explain this file", code=PAGE
    )
    assert isinstance(chunks[-1], Completed) and chunks[-1].text == "Done."
    assert [b["think"] for b in bodies] == [True, False]


def test_a_long_file_is_shown_around_the_selection_and_changed_in_pieces() -> None:
    text = "\n".join(f"line {i} of a rather long file" for i in range(1_600))
    shown = coding.around(text, "line 1400 of")
    assert "line 1400 of" in shown and "lines before this" in shown and len(shown) < 19_000
    told = coding.instructions(CodeContext(folder="f", files=["a.py"], path="a.py", text=text))
    assert "<<<<<<< SEARCH" in told
    assert "<<<<<<< SEARCH" not in coding.instructions(PAGE)


def test_only_the_code_is_kept_of_an_inline_edit() -> None:
    assert coding.bare_code("```python\n    return 2\n```") == "    return 2"
    assert coding.bare_code("<change>\n    return 2\n</change>") == "    return 2"
    assert coding.bare_code("    return 2\n") == "    return 2"


async def test_an_inline_edit_names_the_lines_and_writes_nothing(tmp_path: Path) -> None:
    bodies: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        if request.url.path == "/api/show":
            return httpx.Response(404)
        bodies.append(json.loads(request.content))
        return _reply("```js\nconst a = 2;\n```")

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    rt = AssistantRuntime(
        "http://127.0.0.1:1", (MODEL,), tmp_path, history, transport=httpx.MockTransport(handle)
    )
    try:
        text = "// top\nconst a = 1;\nconsole.log(a);\n"
        assert await rt.edit_code(MODEL, "a.js", text, 2, 2, "make it two") == "const a = 2;"
    finally:
        await rt.aclose()
    asked = bodies[0]["messages"][-1]["content"]
    assert "<change>\nconst a = 1;\n</change>" in asked and "make it two" in asked
    assert not _made(tmp_path)
