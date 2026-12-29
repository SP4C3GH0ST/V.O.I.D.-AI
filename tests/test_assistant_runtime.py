"""The assistant loop against a scripted Ollama: no model and no network."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from void.control import documents, search
from void.runtime.assistant import HARD_MAX_STEPS, AssistantRuntime, _unfinished, trim_history, with_time
from void.runtime.base import Chunk, Completed, ModelNotAllowed, RuntimeError_, ToolFinished, ToolStarted

MODEL = "ollama/qwen3:8b"
NOTE = {"function": {"name": "create_note", "arguments": {"filename": "n", "text": "hi"}}}


def _reply(content: str = "", calls: list[Any] | None = None) -> httpx.Response:
    message = {"role": "assistant", "content": content, "tool_calls": calls or []}
    lines = [{"message": message, "done": False}, {"message": {}, "done": True, "eval_count": 3}]
    return httpx.Response(200, text="\n".join(map(json.dumps, lines)))


async def _run(
    tmp_path: Path,
    answer: Callable[[int, dict[str, Any]], httpx.Response],
    plan: dict[str, Any] | None = None,
    **kw: Any,
) -> tuple[list[Chunk], list[dict[str, Any]]]:
    bodies: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        body = json.loads(request.content)
        if "format" in body:  # the planning step before every answer
            return _reply(json.dumps(plan or {"length": "medium"}))
        bodies.append(body)
        return answer(len(bodies), bodies[-1])

    async def history(_ref: str) -> list[dict[str, Any]]:
        return [{"role": "user", "content": "earlier"}, {"role": "assistant", "content": "yes"}]

    transport = httpx.MockTransport(handle)
    rt = AssistantRuntime("http://127.0.0.1:1", (MODEL,), tmp_path, history, transport=transport)
    try:
        args = {"session_ref": "s", "model": MODEL, "text": "say hello", **kw}
        return [c async for c in rt.stream(**args)], bodies
    finally:
        await rt.aclose()


@pytest.fixture(autouse=True)
def _no_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, "open_file", lambda *_a, **_k: True)


async def test_tool_call_runs_and_its_result_reaches_the_model(tmp_path: Path) -> None:
    chunks, bodies = await _run(
        tmp_path,
        lambda n, _b: _reply(calls=[NOTE]) if n == 1 else _reply("Made it."),
        text="make a note",
    )
    started = next(c for c in chunks if isinstance(c, ToolStarted))
    finished = next(c for c in chunks if isinstance(c, ToolFinished))
    assert started.call_id == finished.call_id and finished.verified
    assert (tmp_path / "notes" / "n.txt").read_text(encoding="utf-8") == "hi"
    assert bodies[1]["messages"][-1]["role"] == "tool" and "n.txt" in bodies[1]["messages"][-1]["content"]
    sent = [m["content"] for m in bodies[0]["messages"][1:]]
    assert sent[:2] == ["earlier", "yes"] and sent[2].startswith("make a note")
    assert isinstance(chunks[-1], Completed) and chunks[-1].text == "Made it."


async def test_facts_are_looked_up_before_the_model_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def article(name: str) -> dict[str, str]:
        return {"title": name, "url": "https://en.wikipedia.org/wiki/X", "text": f"Plot of {name}"}

    monkeypatch.setattr(search, "article", article)
    plan = {"request": "the story", "articles": ["One", "Two", "One"], "length": "long"}
    chunks, bodies = await _run(tmp_path, lambda _n, _b: _reply("Once..."), plan, text="tell it", spoken=True)
    assert [c.tool for c in chunks if isinstance(c, ToolFinished)] == ["read_article"] * 2
    sent = bodies[0]["messages"]
    assert [m["content"].split("\n")[-1] for m in sent if m["role"] == "tool"] == [
        "Plot of One",
        "Plot of Two",
    ]
    asked = next(m["content"] for m in sent if m["content"].startswith("tell it"))
    assert "the story" in asked and ("900" in asked or "briefing" in asked)


async def test_an_unusable_plan_does_not_stop_the_answer(tmp_path: Path) -> None:
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply("Hello"), {"length": "endless"})
    assert isinstance(chunks[-1], Completed) and chunks[-1].text == "Hello"


async def test_a_weak_webpage_is_rewritten_into_a_designed_page(tmp_path: Path) -> None:
    from void.runtime.page_design import designed_page, page_needs_rewrite

    weak = "<!DOCTYPE html><html><body><h1>Formula 1</h1></body></html>"
    strong = designed_page("Formula 1").replace("</body>", "<!-- UNIQUE-PAGE -->\n</body>")
    ask = "Can you create a proper designer website about Formula 1? I want to see the artifact right here."

    def answer(n: int, body: dict[str, Any]) -> httpx.Response:
        if body.get("tools"):
            if n == 1:
                return _reply(
                    calls=[
                        {
                            "function": {
                                "name": "create_note",
                                "arguments": {"filename": "index.html", "text": weak},
                            }
                        }
                    ]
                )
            return _reply("The page is ready.")
        return _reply(strong)

    chunks, bodies = await _run(tmp_path, answer, text=ask)
    assert bodies[0]["model"] == "qwen3:8b"
    assert bodies[0]["tools"] and [t["function"]["name"] for t in bodies[0]["tools"]] == ["create_note"]
    pages = list((tmp_path / "notes").glob("*.html"))
    assert len(pages) == 1
    html = pages[0].read_text(encoding="utf-8")
    assert not page_needs_rewrite(html)
    assert "UNIQUE-PAGE" in html
    assert isinstance(chunks[-1], Completed)


async def test_spreadsheet_is_created_when_the_model_only_talks(tmp_path: Path) -> None:
    """If the model narrates a fake file, VOID still writes a real spreadsheet artifact."""
    chunks, _ = await _run(
        tmp_path,
        lambda _n, _b: _reply("I have prepared the spreadsheet for you."),
        text="create a spreadsheet of 5 rows and 5 columns and preview it in the chat",
    )
    finished = [c for c in chunks if isinstance(c, ToolFinished)]
    assert len(finished) == 1 and finished[0].verified and finished[0].tool == "create_spreadsheet"
    assert (tmp_path / "spreadsheets").exists()
    assert any((tmp_path / "spreadsheets").glob("*.xlsx"))
    assert isinstance(chunks[-1], Completed)
    assert "preview" in chunks[-1].text.casefold() or ".xlsx" in chunks[-1].text.casefold()


async def test_an_agent_cannot_use_a_tool_outside_its_allowlist(tmp_path: Path) -> None:
    chunks, bodies = await _run(
        tmp_path,
        lambda n, _b: _reply(calls=[NOTE]) if n == 1 else _reply("No."),
        {"articles": ["One"]},
        allowed_tools={"web_search"},
        text="make a note",
    )
    assert [t["function"]["name"] for t in bodies[0]["tools"]] == ["web_search"]
    refused = [c for c in chunks if isinstance(c, ToolFinished)]
    assert len(refused) == 1 and not refused[0].verified
    assert not (tmp_path / "notes").exists()


async def test_empty_reply_is_retried_once_with_thinking(tmp_path: Path) -> None:
    chunks, bodies = await _run(tmp_path, lambda n, _b: _reply("" if n == 1 else "Hello"), reasoning=False)
    assert [b["think"] for b in bodies] == [False, True]
    assert isinstance(chunks[-1], Completed) and chunks[-1].text == "Hello"
    with pytest.raises(RuntimeError_):
        await _run(tmp_path, lambda _n, _b: _reply(""))


async def test_a_site_task_is_not_claimed_until_the_browser_really_searched(tmp_path: Path) -> None:
    from void.runtime.base import Delta

    def answer(n: int, body: dict[str, Any]) -> httpx.Response:
        return _reply(
            "I have searched Hotstar for you."
            if n <= 3
            else "The search could not run: Chrome is unavailable."
        )

    chunks, bodies = await _run(tmp_path, answer, text="Search for Harry Potter on Jio Hotstar")
    names = [c.tool for c in chunks if isinstance(c, ToolStarted)]
    assert "browser_search" in names
    spoken = "".join(c.text for c in chunks if isinstance(c, Delta))
    assert "I have searched" not in spoken
    assert any(t["function"]["name"] == "browser_search" for t in bodies[0]["tools"])
    assert "Harry Potter" in bodies[0]["messages"][-1]["content"]


async def test_a_model_that_keeps_calling_tools_is_stopped(tmp_path: Path) -> None:
    chunks, bodies = await _run(
        tmp_path,
        lambda _n, b: _reply(calls=[NOTE]) if b["tools"] else _reply("Done."),
        text="make a note",
    )
    # A note was asked for, so the turn gets the hard cap; it still ends with a tool-free answer.
    assert len(bodies) == HARD_MAX_STEPS + 1 and bodies[-1]["tools"] == []
    assert isinstance(chunks[-1], Completed)


async def test_other_models_and_server_errors_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ModelNotAllowed):
        await _run(tmp_path, lambda _n, _b: _reply("x"), model="openai/gpt")
    with pytest.raises(RuntimeError_):
        await _run(tmp_path, lambda _n, _b: httpx.Response(500))


def test_history_keeps_the_newest_turns_and_starts_with_the_owner() -> None:
    turns = [{"role": r, "content": c * 10} for r, c in [("user", "a"), ("assistant", "b"), ("user", "c")]]
    assert [m["content"][0] for m in trim_history(turns, 20)] == ["c"]
    assert len(trim_history(turns, 1_000)) == 3


def test_the_time_is_given_only_when_it_matters() -> None:
    now = datetime(2026, 7, 4, 9, 6)
    for text in ("How are you?", "Write a poem about spring", "What are the news today?"):
        assert with_time(text, now) == text
    for text in ("What time is it?", "Remind me what I can do tonight"):
        assert "09:06" in with_time(text, now)


def test_a_chatgpt_tile_ask_is_not_a_lighting_job() -> None:
    ask = (
        "Open tile board and create a tile for opening ChatGPT on it and design the tile to look "
        "exactly like ChatGPT logo without any text. Match the theme of ChatGPT and create a new tile. "
        "Do not touch any existing other tiles."
    )
    miss = _unfinished(ask, [])
    assert "LUMENBOX" not in (miss or "")
    assert "set_lighting" not in (miss or "")


def test_a_click_is_not_enough_to_claim_the_theme_changed() -> None:
    lights = "change the lighting to winter"
    assert _unfinished(lights, ['screen_click_at({"x": 1, "y": 2}) → OK: Clicked']) is not None
    assert (
        _unfinished(
            lights,
            [
                "screen_see({}) → OK: Screenshot of LUMENBOX. LUMENBOX reports theme summer.",
                'screen_click_at({"x": 1, "y": 2}) → OK: Clicked',
                "screen_see({}) → OK: Screenshot of LUMENBOX. LUMENBOX reports theme winter.",
            ],
        )
        is None
    )
