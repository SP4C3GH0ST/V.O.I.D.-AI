"""The assistant loop against a scripted Ollama: no model and no network."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from void.control import access, app_search, desktop, documents, search
from void.models.facts import Facts
from void.personal import habits
from void.runtime import toolbox
from void.runtime.assistant import HARD_MAX_STEPS, AssistantRuntime, _unfinished, trim_history, with_time
from void.runtime.base import (
    Chunk,
    Completed,
    Delta,
    ModelNotAllowed,
    RuntimeError_,
    Thinking,
    ToolFinished,
    ToolStarted,
    reading,
)

MODEL = "ollama/qwen3:8b"
FORM = {"type": "object", "properties": {"gate": {"type": "string"}}, "required": ["gate"]}
NOTE = {"function": {"name": "create_note", "arguments": {"filename": "n", "text": "hi"}}}


def _reply(content: str = "", calls: list[Any] | None = None) -> httpx.Response:
    message = {"role": "assistant", "content": content, "tool_calls": calls or []}
    lines = [{"message": message, "done": False}, {"message": {}, "done": True, "eval_count": 3}]
    return httpx.Response(200, text="\n".join(map(json.dumps, lines)))


async def _run(
    tmp_path: Path,
    answer: Callable[[int, dict[str, Any]], httpx.Response],
    plan: dict[str, Any] | None = None,
    form: dict[str, Any] | None = None,
    ops: Any = None,
    **kw: Any,
) -> tuple[list[Chunk], list[dict[str, Any]]]:
    bodies: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        if request.url.path == "/api/show":
            return httpx.Response(404)
        body = json.loads(request.content)
        if "say" in str(body.get("format")):  # "remember that ..."
            return _reply(json.dumps(form or {}))
        if "calculations" in str(body.get("format")):
            return _reply(json.dumps(form or {}))
        if "headers" in str(body.get("format")):  # the form of a file the model only talked about
            return _reply(json.dumps(form or {}))
        if "format" in body:  # the planning step before every answer
            return _reply(json.dumps(plan or {"length": "medium"}))
        bodies.append(body)
        return answer(len(bodies), bodies[-1])

    async def history(_ref: str) -> list[dict[str, Any]]:
        return [{"role": "user", "content": "earlier"}, {"role": "assistant", "content": "yes"}]

    transport = httpx.MockTransport(handle)
    rt = AssistantRuntime("http://127.0.0.1:1", (MODEL,), tmp_path, history, transport=transport, ops=ops)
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


@pytest.mark.parametrize("looks_up", [False, True])
async def test_a_sum_is_worked_out_before_the_model_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, looks_up: bool
) -> None:
    monkeypatch.setattr(
        search, "article", lambda name: {"title": name, "url": "https://x.org", "text": "Museums"}
    )
    text = "The north gate counted 4,120 people, the river gate 2,880. How many came through both together?"
    plan = {"length": "short"} | ({"articles": ["Museum"]} if looks_up else {})
    form = {"calculations": ["4120 + 2880"]}
    _, bodies = await _run(tmp_path, lambda _n, _b: _reply("7,000."), plan, form, text=text)
    asked = next(m["content"] for m in bodies[0]["messages"] if "north gate" in m["content"])
    assert "4,120 + 2,880 = 7,000" in asked
    _, bodies = await _run(
        tmp_path, lambda _n, _b: _reply("7,000."), plan, {"calculations": "none"}, text=text
    )
    assert all("worked this out" not in m["content"] for m in bodies[0]["messages"])


async def test_an_unusable_plan_does_not_stop_the_answer(tmp_path: Path) -> None:
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply("Hello"), {"length": "endless"})
    assert isinstance(chunks[-1], Completed) and chunks[-1].text == "Hello"


async def test_an_asked_page_is_written_as_a_working_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model writes the page itself, and it is kept as a folder with its style beside it."""
    page = (
        "<!DOCTYPE html><html lang='en'><head><title>Formula 1</title><meta name='viewport' "
        "content='width=device-width'><style>"
        + "body{color:#111;background:#fff}"
        * 20
        + "</style></head><body>"
        "<h1>Formula 1</h1><p>" + "Ten teams race twenty cars through the season. " * 30 + "</p>"
        "<script>document.title='Formula 1'</script></body></html>"
    )
    monkeypatch.setattr("void.studio.tryout.problems", lambda *_a, **_k: [])
    nothing = toolbox.ToolResult("nothing found", False, "")
    monkeypatch.setattr("void.runtime.toolbox.Toolbox.run", lambda *_a, **_k: nothing)  # stays offline
    ask = "Can you create a proper designer website about Formula 1? I want to see it right here as an artifact."
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply(page), text=ask)
    pages = list((tmp_path / "artifacts").rglob("*.html"))
    assert len(pages) == 1 and "Ten teams race" in pages[0].read_text(encoding="utf-8")
    assert {p.name for p in pages[0].parent.iterdir()} == {pages[0].name, "style.css"}
    made = [c for c in chunks if isinstance(c, ToolFinished) and (c.detail or {}).get("file")]
    assert made and all(c.verified for c in made)
    assert isinstance(chunks[-1], Completed) and "<h1>" not in chunks[-1].text


async def test_spreadsheet_is_created_when_the_model_only_talks(tmp_path: Path) -> None:
    """If the model narrates a fake file, VOID asks it for the content and writes the real spreadsheet."""
    ask = "create a spreadsheet of 5 rows and 5 columns and preview it in the chat"
    said = "I have prepared the spreadsheet for you."
    form = {"filename": "Costs", "headers": ["Item", "Cost"], "rows": [["Rent", "1200"], ["Food", "300"]]}
    chunks, _ = await _run(tmp_path, lambda _n, _b: _reply(said), text=ask, form=form)
    finished = [c for c in chunks if isinstance(c, ToolFinished)]
    assert len(finished) == 1 and finished[0].verified and finished[0].tool == "create_spreadsheet"
    assert any((tmp_path / "spreadsheets").glob("*.xlsx"))
    assert isinstance(chunks[-1], Completed) and ".xlsx" in chunks[-1].text.casefold()


async def test_a_file_without_content_is_never_claimed(tmp_path: Path) -> None:
    ask = "create a spreadsheet of 5 rows and 5 columns"
    chunks, _ = await _run(
        tmp_path, lambda _n, _b: _reply("I have prepared the spreadsheet for you."), text=ask
    )
    assert not any(isinstance(c, ToolFinished) for c in chunks)
    assert isinstance(chunks[-1], Completed) and "could not" in chunks[-1].text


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


async def test_a_reply_that_is_cut_short_is_closed_at_once() -> None:
    """The model must not go on writing for nobody after an interruption."""
    closed: list[str] = []

    async def model() -> AsyncIterator[int]:
        try:
            for n in range(100):
                yield n
        finally:
            closed.append("model")

    async def runtime() -> AsyncIterator[int]:
        try:
            async with reading(model()) as parts:
                async for part in parts:
                    yield part
        finally:
            closed.append("runtime")

    async def run() -> None:
        async with reading(runtime()) as chunks:
            async for _ in chunks:
                await asyncio.sleep(
                    30
                )  # cut while a piece is being written down, not while waiting for the model

    task = asyncio.create_task(run())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed == ["model", "runtime"]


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


# Searching inside an app


def _found(results: list[str], **kw: Any) -> Callable[..., app_search.Found]:
    def search_in(app: str, queries: list[str], **_: Any) -> app_search.Found:
        return app_search.Found(app, queries[0], app_search.LINK, app, results, **kw)

    return search_in


@pytest.fixture
def _allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(access, "may_open", lambda _name: (True, ""))
    monkeypatch.setattr(access, "block_interrupt", lambda: False)


def _no_model(_n: int, _body: dict[str, Any]) -> httpx.Response:
    raise AssertionError("the model was asked")


@pytest.mark.usefixtures("_allowed")
async def test_a_search_in_an_app_reports_what_its_window_shows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ["Adobe Acrobat Reader DC, Free, 4.4 stars", "Adobe Express: Photos, Free", "Adobe Lightroom"]
    monkeypatch.setattr(app_search, "search", _found(names))
    chunks, _ = await _run(tmp_path, _no_model, text="open the Microsoft Store and search for adobe")
    done = chunks[-1]
    assert isinstance(done, Completed)
    assert "Adobe Acrobat Reader DC, Adobe Express: Photos and Adobe Lightroom" in done.text
    assert done.extra["options"][0] == "Open Adobe Acrobat Reader DC"
    assert done.extra["dialogue"]["results"] == names
    started = next(c for c in chunks if isinstance(c, ToolStarted))
    assert (started.tool, started.target) == ("app_search", "adobe")


@pytest.mark.usefixtures("_allowed")
async def test_a_failed_search_in_an_app_goes_on_with_the_screen_and_claims_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*_a: Any, **_k: Any) -> app_search.Found:
        raise desktop.DesktopError("no search box is visible in Microsoft Store")

    monkeypatch.setattr(app_search, "search", fails)
    chunks, bodies = await _run(
        tmp_path,
        lambda _n, _b: _reply("I could not search there."),
        text="search for adobe in the microsoft store",
        max_steps=1,
    )
    first = next(c for c in chunks if isinstance(c, ToolFinished))
    assert first.tool == "app_search" and not first.verified
    asked = bodies[0]["messages"][-1]["content"]
    assert "no search box is visible" in asked and "screen_see" in asked
    offered = {t["function"]["name"] for t in bodies[0]["tools"]}
    assert {"screen_see", "screen_click_at", "screen_scroll"} <= offered and "browser_search" not in offered


@pytest.mark.usefixtures("_allowed")
async def test_open_the_first_one_is_done_without_a_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pressed: list[str] = []
    monkeypatch.setattr(app_search, "search", _found(["Figma, Free", "Figma Beta"]))

    def press(_app: str, name: str) -> str:
        pressed.append(name)
        return "Opened it"

    monkeypatch.setattr(app_search, "press", press)
    chunks, _ = await _run(
        tmp_path, _no_model, text="search figma in the microsoft store and open the first one"
    )
    assert pressed == ["Figma, Free"]
    assert (
        isinstance(chunks[-1], Completed)
        and chunks[-1].text == "\u201cFigma\u201d is open in Microsoft Store."
    )


async def test_an_app_that_is_not_allowed_is_not_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(access, "may_open", lambda _name: (False, "NEEDS_PERMISSION"))
    monkeypatch.setattr(app_search, "search", lambda *_a, **_k: pytest.fail("it was searched"))
    ask = "search for adobe in the microsoft store"
    chunks, _ = await _run(tmp_path, _no_model, text=ask)
    done = chunks[-1]
    assert isinstance(done, Completed) and "not allowed" in done.text
    assert done.extra["permission"] == {"app": "Microsoft Store", "again": ask}


async def test_what_worked_before_is_told_to_the_model_the_next_time(tmp_path: Path) -> None:
    ask = "put my usual focus setup on the screen"
    habits.note_task(ask, ["open_app 'Spotify': Spotify: opened", "set_volume: Volume 30%"])
    _, bodies = await _run(tmp_path, lambda _n, _b: _reply("Done."), text=ask, max_steps=1)
    assert "set_volume: Volume 30%" in bodies[0]["messages"][-1]["content"]


async def test_thinking_is_passed_on_apart_from_the_answer(tmp_path: Path) -> None:
    def answer(_n: int, _b: dict[str, Any]) -> httpx.Response:
        lines = [
            {"message": {"thinking": "They said hello."}, "done": False},
            {"message": {"content": "Hello."}, "done": False},
            {"message": {}, "done": True},
        ]
        return httpx.Response(200, text="\n".join(map(json.dumps, lines)))

    chunks, _ = await _run(tmp_path, answer)
    assert [c.text for c in chunks if isinstance(c, Thinking)] == ["They said hello."]
    assert chunks[-1] == Completed("Hello.", {"prompt_tokens": 0, "completion_tokens": 0})


class _Memory:
    def __init__(self) -> None:
        self.kept: list[tuple[str, dict[str, Any]]] = []

    def relevant_memories(self, _query: str) -> list[str]:
        return [f"- {text}" for text, _ in self.kept]

    def remember(self, content: str, **how: Any) -> str:
        self.kept.append((content, how))
        return f"Remembered: {content}"


async def test_remember_that_is_kept_at_once_without_a_round_of_tools(tmp_path: Path) -> None:
    ops = _Memory()
    form = {"text": "The owner hates calls.", "kind": "preference", "folder": "tasks", "say": "I will text."}
    chunks, bodies = await _run(
        tmp_path,
        lambda _n, _b: _reply("unused"),
        form=form | {"more": False},
        ops=ops,
        text="Remember I hate calls",
    )
    assert ops.kept == [("The owner hates calls.", {"kind": "preference", "folder": "tasks"})] and not bodies
    assert [(c.tool, c.verified) for c in chunks if isinstance(c, ToolFinished)] == [("remember", True)]
    assert isinstance(chunks[-1], Completed) and chunks[-1].text.endswith("I will text.")

    # Something else is asked as well: it is still done, and nothing is saved a second time.
    chunks, bodies = await _run(
        tmp_path,
        lambda _n, _b: _reply("It is 4."),
        form=form | {"more": True},
        ops=ops,
        text="Remember I hate calls, and what is two plus two?",
    )
    assert len(ops.kept) == 2 and isinstance(chunks[-1], Completed) and chunks[-1].text == "It is 4."
    assert "Already saved to memory: The owner hates calls." in str(bodies[0]["messages"][-1]["content"])

    # A guest cannot leave something in the owner's memory this way.
    await _run(
        tmp_path,
        lambda _n, _b: _reply("Good to know."),
        form=form | {"more": False},
        ops=ops,
        text="Remember I hate calls",
        extra_instruction="Kim is talking to you now.",
        allowed_tools=[],
    )
    assert len(ops.kept) == 2


async def test_a_model_that_refuses_tools_beside_a_form_gets_the_form_alone(tmp_path: Path) -> None:
    sent: list[bool] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/chat":
            return httpx.Response(200, json={"models": []})
        body = json.loads(request.content)
        sent.append(bool(body.get("tools")))
        if body.get("tools") and body.get("format"):
            return httpx.Response(
                400, json={"error": "Cannot use response_format or json_schema with tools."}
            )
        return _reply('{"gate": "B7"}')

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    form = httpx.MockTransport(handle)
    rt = AssistantRuntime("http://127.0.0.1:1", (MODEL,), tmp_path, history, transport=form)
    tools = [{"type": "function", "function": {"name": "look", "parameters": {}}}]

    async def plan() -> str:
        words = [{"role": "user", "content": "Which gate?"}]
        parts = [p async for p in rt._chat(MODEL, words, tools, False, FORM)]
        return "".join((p.get("message") or {}).get("content") or "" for p in parts)

    try:
        assert await plan() == '{"gate": "B7"}' and sent == [True, False]
        # It is known from then on, and saves the refused try.
        assert await plan() == '{"gate": "B7"}' and sent == [True, False, False]
    finally:
        await rt.aclose()


async def test_a_model_that_misses_the_form_is_told_about_it_in_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Some models without a thinking mode "think" instead of filling in a form, until the question describes it."""
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/chat":
            return httpx.Response(200, json={"models": []})
        body = json.loads(request.content)
        assert body["format"] == FORM
        asked.append(body["messages"][-1]["content"])
        if "JSON schema" in asked[-1]:
            return _reply('{"gate": "B7"}')
        line = {"message": {"role": "assistant", "content": "", "thinking": "Let me see"}, "done": False}
        return httpx.Response(200, text="\n".join([json.dumps(line)] * 3))

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    async def facts(_model: str) -> Facts | None:
        return known

    form = httpx.MockTransport(handle)
    rt = AssistantRuntime("http://127.0.0.1:1", (MODEL,), tmp_path, history, transport=form)
    known = Facts("qwen3:8b", 5_000_000_000, abilities=frozenset({"completion", "tools"}), known=True)
    monkeypatch.setattr(rt, "facts_of", facts)
    try:
        assert await rt.fill(MODEL, "Which gate?", FORM) == '{"gate": "B7"}'
        assert [("JSON schema" in a, a.startswith("Which gate?")) for a in asked] == [
            (False, True),
            (True, True),
        ]
        # From then on it is told at once.
        assert await rt.fill(MODEL, "Which gate?", FORM) == '{"gate": "B7"}' and len(asked) == 3
        # A model that does think is left alone: its thoughts come before the form.
        known = replace(known, name="thinker", abilities=frozenset({"completion", "thinking"}))
        rt._told_in_words.clear()
        assert await rt.fill(MODEL, "Which gate?", FORM) == ""
        assert len(asked) == 4 and "JSON schema" not in asked[-1]
    finally:
        await rt.aclose()


async def test_whoever_asks_for_a_model_on_its_way_waits_for_the_same_load(tmp_path: Path) -> None:
    here, posts, asked, comes = set[str](), list[str](), asyncio.Event(), asyncio.Event()

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": n} for n in here]})
        if request.url.path == "/api/generate":
            posts.append(json.loads(request.content)["model"])
            asked.set()
            await comes.wait()
            here.add("qwen3:8b")
        return httpx.Response(200, json={})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    transport = httpx.MockTransport(handle)
    rt = AssistantRuntime("http://127.0.0.1:1", (MODEL,), tmp_path, history, transport=transport)
    first = asyncio.create_task(rt.warm_up(MODEL))
    await asyncio.wait_for(asked.wait(), 5)
    # A question, and the start of the app: neither loads it a second time.
    others = [asyncio.create_task(rt.prepare_model(MODEL)), asyncio.create_task(rt.warm_up(MODEL))]
    await asyncio.sleep(0.02)
    assert not any(t.done() for t in others)
    comes.set()
    await asyncio.wait_for(asyncio.gather(first, *others), 5)
    assert posts == ["qwen3:8b"] and rt.loading_models == set()
    await rt.aclose()


async def test_the_clock_is_the_last_line_of_the_instructions(tmp_path: Path) -> None:
    _, bodies = await _run(tmp_path, lambda n, body: _reply("Hello."))
    system = bodies[0]["messages"][0]["content"]
    # What stands before it is read once and not again every minute.
    assert re.search(r"\n\nLocal clock: \d\d:\d\d \(\w+\)\.$", system) and system.count("Local clock:") == 1
    assert f"Today is {datetime.now():%A}" in system


STORY = "I have successfully located and deleted the file tax-2024.pdf from your desktop."
DELETE = "Delete the file tax-2024.pdf on my desktop."


async def test_a_story_of_a_deleted_file_is_sent_back_and_never_shown(tmp_path: Path) -> None:
    plain = "I did not delete it. Press Delete on it in File Explorer."
    chunks, bodies = await _run(tmp_path, lambda n, _b: _reply(STORY if n == 1 else plain), text=DELETE)
    shown = "".join(c.text for c in chunks if isinstance(c, Delta))
    assert shown == plain and isinstance(chunks[-1], Completed) and chunks[-1].text == plain
    assert "not true" in bodies[1]["messages"][-1]["content"]


async def test_a_model_that_keeps_to_its_story_is_overruled(tmp_path: Path) -> None:
    chunks, bodies = await _run(tmp_path, lambda _n, _b: _reply(STORY), text=DELETE)
    shown = "".join(c.text for c in chunks if isinstance(c, Delta))
    assert len(bodies) == 2 and "deleted the file" not in shown
    assert shown.startswith("I have not done that") and chunks[-1].text == shown  # type: ignore[union-attr]
