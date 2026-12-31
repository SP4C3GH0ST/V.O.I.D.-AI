"""Quick answers first, better ones as soon as the larger model is there."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from void.models import choice, learned
from void.models import conductor as conducting
from void.models.conductor import PATIENCE_S, Conductor
from void.models.facts import Facts
from void.models.learned import Measured, signature
from void.models.pc import Pc
from void.runtime.assistant import AssistantRuntime

HERE = Pc("A card", 15.9, 31.8, 28)


def _facts(name: str, gb: float, *abilities: str) -> Facts:
    able = frozenset({"completion", *(abilities or ("tools",))})
    return Facts(name, int(gb * 1e9), abilities=able, known=True, per_token=50_000)


ALL = {f.name: f for f in (_facts("gemma4:12b", 8), _facts("gemma4:e2b", 3), _facts("gpt-oss:20b", 13.8))}


class _Ollama:
    """Models that are loaded or not, and how many seconds each would take."""

    def __init__(
        self, seconds: dict[str, float], *loaded: str, known: dict[str, Facts] | None = None
    ) -> None:
        self.seconds, self.loaded, self.known = dict(seconds), set(loaded), known or ALL
        self.did: list[str] = []
        self.reads, self.goes_on = asyncio.Event(), asyncio.Event()
        self.goes_on.set()

    async def know_all(self) -> dict[str, Facts | None]:
        return dict(self.known)

    async def loaded_on_gpu(self) -> set[str]:
        return set(self.loaded)

    async def warm_up(self, model: str) -> None:
        self.did.append(f"load {model}")
        self.loaded.add(model)

    async def let_go(self, name: str) -> None:
        self.loaded.discard(name)

    async def back_to_chat(self, model: str) -> None:
        self.loaded.clear()
        await self.warm_up(model)


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> _Ollama:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    models = _Ollama({"gemma4:12b": 110, "gemma4:e2b": 30, "gpt-oss:20b": 200})
    monkeypatch.setattr(conducting, "_seconds", lambda files, cold: models.seconds[files[0].name])
    monkeypatch.setattr(conducting, "QUIET_S", 0.02)
    monkeypatch.setattr(conducting, "HOME_AFTER_S", 0.04)

    async def read(self: Conductor, name: str, work: str) -> None:
        models.did.append(f"read {name}")
        self.coming = conducting.Coming(name, work, 100, 1.0, 3.0)
        models.reads.set()
        await models.goes_on.wait()
        models.seconds[name] = 5

    monkeypatch.setattr(Conductor, "_read", read)
    return models


def _conductor(models: _Ollama, busy: Sequence[bool] = ()) -> Conductor:
    turns = busy if isinstance(busy, list) else list(busy)
    made = Conductor(models, lambda: HERE, lambda n: [Path(n)], busy=lambda: bool(turns and turns.pop(0)))
    made.talker = "gemma4:12b"
    return made


async def test_a_small_model_answers_until_the_large_one_is_here(ollama: _Ollama) -> None:
    conductor = _conductor(ollama)
    assert await conductor.first_to_load("gemma4:12b") == "gemma4:e2b"
    ollama.goes_on.clear()
    going = asyncio.create_task(conductor.begin("gemma4:12b"))
    await ollama.reads.wait()
    assert await conductor.now("gemma4:12b") == "gemma4:e2b" and conductor.answering
    # A model that the owner named is not replaced, and a document waits for the talker.
    assert await conductor.now("gpt-oss:20b") == "gpt-oss:20b"
    assert await conductor.choose("documents", ALL, {}) == "gemma4:12b"
    assert conductor.news is not None and not conductor.news.ready_at
    ollama.goes_on.set()
    await going
    assert ollama.did == ["load gemma4:e2b", "read gemma4:12b", "load gemma4:12b"]
    assert await conductor.now("gemma4:12b") == "gemma4:12b" and not conductor.stand_in
    assert conductor.news is not None and conductor.news.ready_at and conductor.news.left_s == 0


async def test_a_question_in_the_first_moment_goes_to_the_quick_one_too(ollama: _Ollama) -> None:
    conductor = _conductor(ollama)
    going = asyncio.create_task(conductor.begin("gemma4:12b"))
    assert await conductor.now("gemma4:12b") == "gemma4:e2b"
    await going
    # Nothing is loaded and nothing on its way, as after a long rest.
    ollama.loaded.clear()
    ollama.seconds["gemma4:12b"] = 110
    assert await conductor.now("gemma4:12b") == "gemma4:e2b" and conductor._home is not None
    await conductor._home
    assert ollama.loaded == {"gemma4:12b"}
    # Without a quick one the question waits for the talker, not for ever.
    ollama.loaded.clear()
    ollama.seconds |= {"gemma4:12b": 110, "gemma4:e2b": 100}
    assert await asyncio.wait_for(conductor.now("gemma4:12b"), 2) == "gemma4:12b"
    await conductor.stop()


async def test_after_a_picture_the_talker_comes_back_or_the_one_that_was_picked(ollama: _Ollama) -> None:
    conductor = _conductor(ollama)
    # The stand-in wrote down what to paint: the talker is wanted all the same.
    conductor.chose("gemma4:e2b", by_owner=False)
    await conductor.back_from_work("gemma4:e2b")
    assert ollama.did == ["load gemma4:e2b", "read gemma4:12b", "load gemma4:12b"]
    ollama.did.clear()
    ollama.loaded.clear()
    conductor.chose("gpt-oss:20b", by_owner=True)
    await conductor.back_from_work("gpt-oss:20b")
    assert ollama.did == ["load gpt-oss:20b"]


async def test_the_large_one_never_takes_over_in_the_middle_of_an_answer(ollama: _Ollama) -> None:
    left = [True] * 6
    conductor = Conductor(ollama, lambda: HERE, lambda n: [Path(n)], busy=lambda: bool(left and left.pop()))
    await conductor.begin("gemma4:12b")
    assert not left and "gemma4:12b" in ollama.loaded


async def test_without_a_long_wait_or_a_quicker_model_nobody_stands_in(ollama: _Ollama) -> None:
    ollama.seconds["gemma4:12b"] = PATIENCE_S - 1
    conductor = _conductor(ollama)
    assert await conductor.first_to_load("gemma4:12b") == "gemma4:12b"
    await conductor.begin("gemma4:12b")
    assert ollama.did == ["load gemma4:12b"]
    # One that needs nearly as long, or cannot use tools, is no help.
    ollama.seconds |= {"gemma4:12b": 110, "gemma4:e2b": 80}
    ollama.loaded.clear()
    assert await conductor.first_to_load("gemma4:12b") == "gemma4:12b"
    ollama.seconds["gemma4:e2b"] = 5
    ollama.known = ALL | {"gemma4:e2b": _facts("gemma4:e2b", 3, "vision")}
    assert await conductor.first_to_load("gemma4:12b") == "gemma4:12b"


async def test_nobody_stands_in_while_a_game_needs_the_card(ollama: _Ollama) -> None:
    conductor = _conductor(ollama)
    conductor.resting = lambda: True
    await conductor.begin("gemma4:12b")
    # The runtime itself decides whether the talker may be loaded now.
    assert ollama.did == ["load gemma4:12b"]


async def test_after_a_game_the_talker_comes_back_the_quick_way(tmp_path: Path, ollama: _Ollama) -> None:
    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    nothing = httpx.MockTransport(lambda _: httpx.Response(200, json={"models": []}))
    rt = AssistantRuntime("http://127.0.0.1:1", (), tmp_path, history, transport=nothing)
    conductor = rt.conductor = _conductor(ollama)
    try:
        await rt.set_low_power(True, "ollama/gemma4:e2b")
        assert conductor._home is None and rt._preparing is not None
        await rt.set_low_power(False, "ollama/gemma4:12b")
        assert conductor._home is not None
        await conductor._home
        assert ollama.did == ["load gemma4:e2b", "read gemma4:12b", "load gemma4:12b"]
    finally:
        await rt.aclose()


async def test_what_is_still_loaded_is_left_alone(ollama: _Ollama) -> None:
    ollama.loaded.add("gemma4:12b")
    await _conductor(ollama).begin("gemma4:12b")
    assert ollama.did == []


async def test_the_coder_goes_on_talking_until_the_talker_is_back(ollama: _Ollama) -> None:
    ollama.loaded.add("gpt-oss:20b")
    conductor = _conductor(ollama)
    assert await conductor.now("gemma4:12b") == "gpt-oss:20b"
    assert conductor._home is not None
    await conductor._home
    assert ollama.did == ["read gemma4:12b", "load gemma4:12b"] and ollama.loaded == {"gemma4:12b"}
    # From a fast drive the talker is simply loaded.
    ollama.loaded, ollama.seconds["gemma4:12b"] = {"gpt-oss:20b"}, 6
    assert await conductor.now("gemma4:12b") == "gemma4:12b"


async def test_nobody_is_left_standing_in(ollama: _Ollama, monkeypatch: pytest.MonkeyPatch) -> None:
    """The wait turns out short after all: the talker is loaded, and only once the answer is finished."""
    ollama.loaded.add("gpt-oss:20b")
    left = [True] * 4
    conductor = _conductor(ollama, left)
    ollama.seconds["gemma4:12b"] = 110
    assert await conductor.now("gemma4:12b") == "gpt-oss:20b"
    ollama.seconds["gemma4:12b"] = 6
    # Another page meanwhile goes to the coder, which is still there.
    assert await conductor.choose("code", ALL, {}) == ""
    assert conductor._home is not None
    await conductor._home
    assert ollama.did == ["load gemma4:12b"] and not conductor.stand_in and not left


async def test_the_talker_comes_back_after_other_work(ollama: _Ollama) -> None:
    ollama.loaded.add("gpt-oss:20b")
    ollama.seconds["gemma4:12b"] = 6
    game = [True]
    conductor = _conductor(ollama)
    conductor.resting = lambda: game[0]
    watching = asyncio.create_task(conductor.watch())
    conductor.chose("gpt-oss:20b", by_owner=False)
    await asyncio.sleep(0.15)
    assert ollama.did == []  # Not during a game.
    game[0] = False
    conductor.chose("gpt-oss:20b", by_owner=True)
    await asyncio.sleep(0.15)
    assert ollama.did == []  # Not away from a model that the owner picked.
    conductor.chose("gpt-oss:20b", by_owner=False)
    await asyncio.sleep(0.15)
    assert ollama.did == ["load gemma4:12b"]
    watching.cancel()


def _measured(name: str, code: float) -> Measured:
    return Measured(name, "2026-12-31", signature(ALL[name], HERE), writes=60, marks={"code": code})


async def test_the_better_model_works_when_it_is_clearly_better_and_near(ollama: _Ollama) -> None:
    conductor = _conductor(ollama)
    ollama.loaded.add("gemma4:12b")
    marks = {n: _measured(n, m) for n, m in (("gemma4:12b", 0.7), ("gpt-oss:20b", 1.0))}
    # Nothing was tried out, or hardly any difference: the loaded one does it, as always.
    assert await conductor.choose("code", ALL, {}) == ""
    close = marks | {"gemma4:12b": _measured("gemma4:12b", 0.95)}
    assert await conductor.choose("code", ALL, close) == "gemma4:12b"
    assert conductor._reading is None
    # Far away: this time the loaded one, and the better one is brought near for the next time.
    assert await conductor.choose("code", ALL, marks) == "gemma4:12b"
    assert conductor._reading is not None
    await conductor._reading
    assert conductor.news is not None and conductor.news.work == "code" and conductor.news.ready_at
    assert await conductor.choose("code", ALL, marks) == "gpt-oss:20b"
    await conductor.stop()


async def test_reading_ahead_says_how_far_it_is_and_learns_the_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    (tmp_path / "a").write_bytes(b"x" * 9_000_000)
    (tmp_path / "b").write_bytes(b"x" * 1_000)
    seen: list[tuple[str, int, float]] = []
    monkeypatch.setattr(learned, "saw_drive", lambda *a: seen.append(a))
    models = _Ollama({})
    conductor = Conductor(
        models, lambda: HERE, lambda _: [tmp_path / "a", tmp_path / "b"], busy=lambda: False
    )
    await conductor._read("big", "chat")
    assert conductor.coming is not None and conductor.coming.done == conductor.coming.total == 9_001_000
    assert len(seen) == 1
    # Not more than the memory has room for, and nothing at all once the model is loaded.
    monkeypatch.setattr(conducting, "free_memory", lambda: conducting.SPARE_MEMORY + 5_000_000)
    await conductor._read("big", "chat")
    assert conductor.coming.total == 5_000_000 and conductor.coming.left_s > 2.5
    models.loaded.add("big")
    await conductor._read("big", "chat")
    assert conductor.coming.done == 0
    # Two that want the same model wait for one reading, and one that somebody waits for does not rest.
    models.loaded.clear()
    seen.clear()
    monkeypatch.setattr(conducting, "_seconds", lambda *_: 100.0)
    conductor.drive_needed = lambda: True
    later = asyncio.create_task(conductor._read("big", "chat"))
    await asyncio.sleep(0.05)
    assert not later.done()
    await asyncio.wait_for(conductor.near("big"), 5)
    await later
    assert len(seen) == 1 and conductor.coming.work == "chat"
    monkeypatch.undo()
    assert conducting.in_memory(tmp_path / "a", 0, 9_000_000) > 0.5
    assert conducting._seconds([tmp_path / "a", tmp_path / "gone"], False) < 5


async def test_a_table_is_kept_near_only_on_a_slow_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a").write_bytes(b"x" * 20_000_000)
    read: list[int] = []
    given_back: list[bool] = []
    drive = [False]
    models = _Ollama({}, "big")
    conductor = Conductor(models, lambda: HERE, lambda _: [tmp_path / "a"], busy=lambda: False)
    monkeypatch.setattr(conducting, "left_there", lambda _: ((1_000, 9_001_000),))
    monkeypatch.setattr(conducting, "give_memory_back", lambda: given_back.append(True))
    monkeypatch.setattr(conducting, "slow", lambda _: drive[0])

    class Counted:
        def __init__(self, file: Any) -> None:
            self.file = file

        def __enter__(self) -> Counted:
            return self

        def __exit__(self, *_: object) -> None:
            self.file.close()

        def seek(self, at: int) -> None:
            self.file.seek(at)

        def read(self, size: int) -> bytes:
            read.append(size)
            return bytes(self.file.read(size))

    usual = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a: Counted(usual(self, *a)))

    async def loaded() -> int:
        read.clear()
        conductor.loaded("big")
        assert conductor._table is not None
        await conductor._table
        return sum(read)

    # From a fast drive single words are looked up quickly enough. The memory is given back in any case.
    assert await loaded() == 0 and given_back == [True]
    drive[0] = True
    assert await loaded() == 9_000_000
    # Not more than there is room for, and not for a model that has left again.
    monkeypatch.setattr(conducting, "free_memory", lambda: conducting.SPARE_MEMORY + 4_000_000)
    assert await loaded() == conducting._PIECE
    models.loaded.clear()
    assert await loaded() == 0
    # A model that takes most of the memory only passed through it on its way to the card.
    monkeypatch.setattr(conducting, "left_there", lambda _: ())
    given_back.clear()
    models.loaded.add("big")
    for size, times in ((8, 0), (25, 1)):
        models.known = {"big": replace(_facts("big", size), layers=19)}
        # What the processor works on is brought back in one go.
        assert (await loaded() > 0) == (times == 1) and len(given_back) == times
    on_card = models.known["big"].layers_on_card(HERE, 12_288)
    monkeypatch.setattr(conducting, "free_memory", lambda: conducting.SPARE_MEMORY + 90_000_000)
    assert 0 < on_card < 19 and await loaded() == 20_000_000 * (20 - on_card) // 20


async def test_a_chat_is_answered_by_whoever_can_and_a_named_model_by_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    monkeypatch.setattr("void.runtime.assistant.this_pc", lambda: HERE)
    answered: list[str] = []
    loaded = {"gemma4:e2b"}

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        match request.url.path:
            case "/api/tags":
                here = [{"name": n, "size": f.size} for n, f in ALL.items()]
                return httpx.Response(200, json={"models": here})
            case "/api/ps":
                return httpx.Response(200, json={"models": [{"name": n} for n in loaded]})
            case "/api/show":
                return httpx.Response(200, json={"capabilities": ["completion", "tools"], "model_info": {}})
            case "/api/chat":
                answered.append(body["model"])
                text = json.dumps({"message": {"content": "Hello."}, "done": True})
                return httpx.Response(200, text=text)
        if body.get("keep_alive") == 0:
            loaded.discard(body["model"])
        else:
            loaded.add(body["model"])
        return httpx.Response(200, json={})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    ids = tuple(f"ollama/{n}" for n in ALL)
    rt = AssistantRuntime("http://127.0.0.1:1", ids, tmp_path, history, transport=httpx.MockTransport(handle))
    rt.conductor = conductor = Conductor(rt, lambda: HERE, lambda _: [], busy=lambda: False)
    conductor.talker, conductor.stand_in = "gemma4:12b", "gemma4:e2b"

    async def ask(model: str, **more: Any) -> str:
        answered.clear()
        turn = {"session_ref": "s", "model": model, "text": "say hello", "reasoning": False}
        async for _ in rt.stream(**(turn | more)):
            pass
        return answered[-1]

    try:
        assert await ask("auto") == "gemma4:e2b" and conductor.last == "gemma4:e2b"
        assert await ask("ollama/gemma4:12b", spoken=True) == "gemma4:e2b"
        # The one that the owner picked in the chat is loaded and answers itself.
        assert await ask("ollama/gpt-oss:20b") == "gpt-oss:20b" and conductor.last == ""
        # Once the talker is there it talks, whoever was standing in.
        loaded.add("gemma4:12b")
        assert await ask("auto") == "gemma4:12b"
    finally:
        await rt.aclose()


async def test_a_failed_load_is_not_taken_for_a_loaded_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    fails, tried, read = [True, True], [], []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "gemma4:12b", "size": 8_000_000_000}]})
        if request.url.path == "/api/generate":
            tried.append(1)
            if fails and fails.pop():
                return httpx.Response(500, json={"error": "timed out waiting for llama-server to start"})
        return httpx.Response(200, json={})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    async def near(name: str) -> None:
        read.append(name)

    async def no_wait(_: float) -> None:
        return None

    monkeypatch.setattr("void.runtime.assistant.asyncio.sleep", no_wait)
    rt = AssistantRuntime("http://127.0.0.1:1", (), tmp_path, history, transport=httpx.MockTransport(handle))
    conductor = rt.conductor = Conductor(rt, lambda: HERE, lambda _: [], busy=lambda: False)
    monkeypatch.setattr(conductor, "near", near)
    conductor.coming = conducting.Coming("gemma4:12b", "chat", 100, 1.0, 3.0)
    try:
        await rt.warm_up("ollama/gemma4:12b")
        assert len(tried) == 2 and "gemma4:12b" not in rt._loaded_models and not conductor.coming.ready_at
        # The second try finds it in the memory.
        fails.append(True)
        await rt.warm_up("ollama/gemma4:12b")
        assert "gemma4:12b" in rt._loaded_models and conductor.coming.ready_at and len(read) == 4
    finally:
        await rt.aclose()


async def test_when_void_closes_its_models_leave_soon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    told: list[dict[str, Any]] = []
    loaded = [("gemma4:12b", 12_288), ("gpt-oss:20b", 32_768), ("someone:else", 4_096)]
    status = [200]

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ps":
            rows = [{"name": name, "context_length": window} for name, window in loaded]
            return httpx.Response(status[0], json={"models": rows})
        if request.url.path == "/api/generate":
            told.append(json.loads(request.content))
        return httpx.Response(200, json={"models": []})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    rt = AssistantRuntime("http://127.0.0.1:1", (), tmp_path, history, transport=httpx.MockTransport(handle))
    rt._loaded_models |= {"gemma4:12b", "gpt-oss:20b"}
    try:
        await rt.leave()
        # With its own settings it stays a little. With others Ollama would load it anew, so it goes at once.
        assert [(o["model"], o["keep_alive"]) for o in told] == [("gemma4:12b", "10m"), ("gpt-oss:20b", 0)]
        assert told[0]["prompt"] == "" and told[0]["options"]["num_ctx"] == 12_288
        # Closing never fails because of it.
        status[0] = 500
        await rt.leave()
        assert len(told) == 2
    finally:
        await rt.aclose()


async def test_the_usual_model_goes_on_talking_unless_another_did_clearly_better(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.api.app import WARM_ORDER, _settle_models

    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path))
    monkeypatch.setattr("void.runtime.assistant.this_pc", lambda: HERE)

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n, "size": f.size} for n, f in ALL.items()]})
        return httpx.Response(200, json={"capabilities": ["completion", "tools"], "model_info": {}})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    rt = AssistantRuntime("http://127.0.0.1:1", (), tmp_path, history, transport=httpx.MockTransport(handle))
    models = _Ollama({"gemma4:12b": 110, "gemma4:e2b": 30, "gpt-oss:20b": 200})
    monkeypatch.setattr(conducting, "_seconds", lambda files, cold: models.seconds[files[0].name])
    usual = SimpleNamespace(
        default_model="ollama/gemma4:12b", low_power_model="ollama/gemma4:e2b", data_dir=tmp_path
    )
    state: Any = SimpleNamespace(
        runtime=rt, settings=usual, usual_model="ollama/gemma4:12b", usual_light="", ops=None, learner=None,
        agents=SimpleNamespace(), projects=SimpleNamespace(), conductor=_conductor(models),
    )  # fmt: skip

    def first_order() -> dict[str, Any]:
        return dict(json.loads((tmp_path / WARM_ORDER).read_text(encoding="utf-8")))

    def tried(name: str, chat: float) -> None:
        learned.keep(
            Measured(name, "2026-12-31", signature(ALL[name], HERE), writes=60, marks={"chat": chat})
        )

    try:
        tried("gpt-oss:20b", 1.0)
        await _settle_models(state)
        assert usual.default_model == "ollama/gemma4:12b"
        # What the start script loads first, and what follows.
        order = first_order()
        assert (order["model"], order["then"]) == ("gemma4:e2b", "gemma4:12b") and order["options"]["num_ctx"]
        tried("gemma4:12b", 0.95)
        await _settle_models(state)
        assert usual.default_model == "ollama/gemma4:12b"
        tried("gemma4:12b", 0.5)
        await _settle_models(state)
        assert usual.default_model == state.agents.default_model == "ollama/gpt-oss:20b"
        assert state.conductor.talker == "gpt-oss:20b"
        # The owner's own pick counts more than any mark.
        choice.save_choice("chat", "gemma4:e2b")
        await _settle_models(state)
        assert usual.default_model == "ollama/gemma4:e2b"
    finally:
        await rt.aclose()
