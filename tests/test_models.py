"""Any model on any PC: what it says about itself, how it is run, and which one does what."""

from __future__ import annotations

import json
import struct
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from void.models import choice, fetch, suite
from void.models.facts import Facts, licence_name, read_facts
from void.models.fetch import Fetcher, FetchError
from void.models.learned import Measured
from void.models.pc import Pc, _fastest, fast_cores, quick_first, this_pc
from void.models.shelf import BEST, ROLES, SHELF, advice, best
from void.models.tune import WINDOW, tune
from void.runtime.assistant import AssistantRuntime
from void.runtime.base import Completed
from void.runtime.model_route import pick_model

HERE = Pc("A card", 15.9, 31.8, 28)
SMALL = Pc("A small card", 8.0, 16.0, 8)
NO_CARD = Pc("", 0.0, 16.0, 8)
GEMMA = {
    "capabilities": ["completion", "vision", "tools", "thinking"],
    "details": {"family": "gemma4", "parameter_size": "11.9B", "quantization_level": "Q4_K_M"},
    "parameters": "draft_num_predict    3\ntemperature                    1\ntop_k                          64",
    "license": "\n                Apache License\n      Version 2.0",
    "model_info": {
        "general.architecture": "gemma4",
        "gemma4.block_count": 12,
        "gemma4.context_length": 262_144,
        "gemma4.attention.head_count": 16,
        "gemma4.attention.head_count_kv": [8, 8, 8, 8, 8, 1] * 2,
        "gemma4.attention.key_length": 512,
        "gemma4.attention.value_length": 512,
        "gemma4.attention.key_length_swa": 256,
        "gemma4.attention.value_length_swa": 256,
        "gemma4.attention.sliding_window": 1_024,
        "gemma4.attention.sliding_window_pattern": [True] * 5 + [False] + [True] * 5 + [False],
    },
}
OLD = {
    "capabilities": ["completion"],
    "details": {"family": "llama", "parameter_size": "7B", "quantization_level": "Q4_0"},
    "model_info": {
        "general.architecture": "llama", "llama.block_count": 32, "llama.context_length": 4_096,
        "llama.attention.head_count": 32, "llama.embedding_length": 4_096,
    },
}  # fmt: skip


def _facts(name: str, gb: float, **more: Any) -> Facts:
    known: dict[str, Any] = {
        "abilities": frozenset({"completion", "tools"}), "known": True, "per_token": 50_000,
    }  # fmt: skip
    return Facts(name, int(gb * 1e9), **{**known, **more})


# Reading


def test_a_model_is_read_from_its_own_words() -> None:
    facts = read_facts("gemma4:12b", GEMMA, 8_000_000_000)
    assert facts.vision and facts.tools and facts.thinking and facts.talks and not facts.sparse
    assert (facts.parameters, facts.context, facts.licence) == (11.9, 262_144, "Apache 2.0")
    assert facts.settings == {"draft_num_predict": "3", "temperature": "1", "top_k": "64"}
    # Two layers keep every token, ten look back 1,024 tokens only.
    assert facts.per_token == 2 * 2 * 1_024 and facts.fixed == 10 * 2 * 8 * 512 * 1_024


def test_what_only_the_file_of_a_model_advises_counts_too() -> None:
    """A file from Hugging Face has the maker's settings inside, and Ollama does not look there."""
    inside = {"general.sampling.temp": 1, "general.sampling.top_k": 20, "general.sampling.top_p": 0.95}
    shown = {**OLD, "model_info": {**OLD["model_info"], **inside}}  # type: ignore[dict-item]
    facts = read_facts("file:1", shown, 3_800_000_000)
    assert tune(facts, HERE).for_ollama() == {
        "num_ctx": 4_096, "temperature": 1, "top_k": 20, "top_p": 0.95,
    }  # fmt: skip
    # What Ollama does know stays its business.
    told = read_facts("file:1", {**shown, "parameters": "temperature 0.6\ntop_k 64"}, 3_800_000_000)
    assert tune(told, HERE).for_ollama() == {"num_ctx": 4_096, "top_p": 0.95}


def test_an_old_model_without_key_sizes_is_read_too() -> None:
    facts = read_facts("old:7b", OLD, 3_800_000_000)
    assert not facts.tools and not facts.thinking and not facts.vision
    assert facts.per_token == 32 * 2 * 32 * 256 and facts.parameters == 7


@pytest.mark.parametrize("shown", [{}, {"model_info": {"general.architecture": "new"}}, {"details": None}])
def test_a_model_that_says_nothing_is_not_ruled_out(shown: dict[str, Any]) -> None:
    facts = read_facts("odd:1", shown, 1)
    assert facts.tools and facts.thinking and facts.talks and facts.per_token == 0


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Apache License\nVersion 2.0", "Apache 2.0"),
        ("MIT License\n\nCopyright", "MIT"),
        ("apache-2.0", "Apache 2.0"),
        ("mit", "MIT"),
        ("LLAMA 3.2 COMMUNITY LICENSE AGREEMENT", "Llama 3.2 Community License"),
        ("Gemma Terms of Use\nLast modified", "Gemma Terms of Use"),
        ("  \n# Somebody's own licence\nmore", "Somebody's own licence"),
        ("", ""),
    ],
)
def test_the_licence_has_a_short_name(text: str, name: str) -> None:
    assert licence_name(text) == name


# Running


def test_the_models_void_was_tuned_with_run_as_before() -> None:
    for name in ("gemma4:12b", "qwen3:8b", "qwen3:14b", "gpt-oss:20b"):
        tuned = tune(_facts(name, 8.0, settings={"temperature": "1"}, context=131_072), HERE)
        assert tuned.for_ollama() == {"num_ctx": WINDOW, "temperature": 0.7}
    assert tune(None, HERE).for_ollama() == {"num_ctx": WINDOW, "temperature": 0.7}


def test_another_model_keeps_what_its_maker_chose() -> None:
    tuned = tune(_facts("new:9b", 6.0, settings={"temperature": "1", "top_k": "20"}), HERE)
    assert tuned.for_ollama() == {"num_ctx": WINDOW}
    assert tuned.for_ollama({"temperature": 0.2, "num_ctx": 32_768}) == {
        "num_ctx": 32_768,
        "temperature": 0.2,
    }


def test_a_model_made_for_short_talks_gets_no_longer_one() -> None:
    tuned = tune(read_facts("old:7b", OLD, 3_800_000_000), HERE)
    assert tuned.window == 4_096 and not tuned.tools and not tuned.thinking
    assert tuned.for_ollama({"num_ctx": 32_768})["num_ctx"] == 4_096


def test_only_what_crowds_the_card_sends_the_listener_away() -> None:
    def large(gb: float, pc: Pc = HERE) -> bool:
        return tune(_facts("m", gb), pc).large

    assert not large(8.0) and not large(9.3) and large(13.8) and large(19.0)
    assert large(8.0, SMALL) and not large(8.0, NO_CARD)


def test_no_words_are_guessed_ahead_without_room_on_the_card() -> None:
    drafts = {"draft_num_predict": "4", "temperature": "1"}
    assert "draft_num_predict" not in tune(_facts("m", 8.0, settings=drafts), HERE).options
    assert tune(_facts("m", 19.0, settings=drafts, sparse=True), HERE).options["draft_num_predict"] == 0


def test_a_table_in_the_memory_leaves_the_card_to_the_rest() -> None:
    """Gemma 4 E4B, measured: 6.6 GB as a file, of which 2.3 GB never go on the card. It needs 4.9 GB there."""
    whole = _facts("m", 6.6, per_token=28_672, layers=42)
    split = replace(whole, beside=2_312_000_000)
    assert whole.fits(SMALL, WINDOW) == "shared" and tune(whole, SMALL).options["num_gpu"] < 42
    assert split.fits(SMALL, WINDOW) == "card" and "num_gpu" not in tune(split, SMALL).options
    assert 4.7 < split.card_needs_gb(WINDOW) < 5.2 and split.needs_gb(WINDOW) == whole.needs_gb(WINDOW)


def test_a_small_pc_needs_one_model_for_talking_and_while_a_game_runs() -> None:
    said = advice(SMALL)
    assert said["chat"] == said["light"] == said["seeing"] == "gemma4:e4b"
    assert advice(HERE)["light"] == "qwen3:8b" and advice(HERE)["chat"] == "gemma4:12b"


# Choosing


def test_a_large_model_is_chosen_only_where_the_card_holds_all_of_it() -> None:
    strong = Pc("A large card", 24.0, 64.0, 16)
    for pc, talks in (
        (strong, "gemma4:26b"),
        (Pc("20 GB", 20.0, 32.0, 8), "gemma4:26b"),
        (HERE, "gemma4:12b"),
    ):
        installed = {
            "gemma4:12b": _facts("gemma4:12b", 8.0),
            "gemma4:26b": _facts("gemma4:26b", 16.0, sparse=True),
        }
        assert advice(pc)["chat"] == advice(pc)["documents"] == talks
        assert best("chat", installed, pc)[0] == talks
    assert advice(strong)["code"] == "gpt-oss:20b"
    measured = {
        name: Measured(name, "2027-01-02", "here", marks={"chat": mark}, writes=90.0)
        for name, mark in (("gemma4:12b", 1.0), ("gemma4:26b", 0.5))
    }
    assert best("chat", installed, strong, measured)[0] == "gemma4:12b", "what was measured here counts more"


def test_the_best_one_that_runs_here_is_picked() -> None:
    installed = {
        "gemma4:12b": _facts("gemma4:12b", 8.0),
        "gemma4:e2b": _facts("gemma4:e2b", 4.6),
        "gpt-oss:20b": _facts("gpt-oss:20b", 13.8, sparse=True),
        "search:1b": _facts("search:1b", 0.5, abilities=frozenset({"embedding"})),
    }
    assert (
        best("chat", installed, HERE)[0] == "gemma4:12b" and best("code", installed, HERE)[0] == "gpt-oss:20b"
    )
    assert best("chat", installed, SMALL)[0] == "gemma4:e2b"
    assert all("search:1b" not in best(role, installed, HERE) for role in ROLES)


def test_models_nobody_listed_are_judged_by_what_they_say() -> None:
    installed = {
        "small:3b": _facts("small:3b", 2.0, parameters=3),
        "large:14b": _facts("large:14b", 9.0, parameters=14),
        "huge:70b": _facts("huge:70b", 40.0, parameters=70),
        "sees:9b": _facts("sees:9b", 6.0, parameters=9, abilities=frozenset({"completion", "vision"})),
    }
    assert best("chat", installed, HERE) == ["large:14b", "sees:9b", "small:3b", "huge:70b"]
    assert best("seeing", installed, HERE) == ["sees:9b"]
    assert pick_model("hello", installed, facts=installed, pc=HERE) == "ollama/large:14b"


def test_what_the_owner_picked_wins_while_it_is_there() -> None:
    have = ["ollama/gemma4:12b", "ollama/qwen3:8b", "ollama/gpt-oss:20b"]
    picked = {"chat": "qwen3:8b", "code": "gpt-oss:20b"}
    assert pick_model("hi", have, pc=HERE, picked=picked) == "ollama/qwen3:8b"
    assert pick_model("a page", have, code=True, loaded=["gemma4:12b"], pc=HERE, picked=picked) == have[2]
    assert pick_model("a page", have, code=True, loaded=["gemma4:12b"], pc=HERE) == have[0]
    assert pick_model("hi", have[:1], pc=HERE, picked=picked) == have[0]


@pytest.mark.parametrize("pc", [HERE, SMALL, NO_CARD, Pc("Big", 24, 64, 16), Pc("", 0, 8, 4)])
def test_every_pc_gets_advice_it_can_carry(pc: Pc) -> None:
    said = advice(pc)
    assert set(said) == set(BEST) == set(ROLES)
    for name in said.values():
        listed = next(b for b in SHELF if b.id == name)
        assert listed.fits(pc) == "card" or listed.sparse or listed.gb <= 7


def test_only_a_pc_without_a_card_for_models_starts_in_quick() -> None:
    assert quick_first(Pc("", 0, 16, 8)) and quick_first(Pc("Graphics part of a processor", 2, 32, 16))
    assert not quick_first(HERE) and not quick_first(SMALL)


def test_this_pc_is_read_without_a_fault() -> None:
    assert this_pc().processors >= 1 and this_pc().memory_gb >= 0


def test_picks_stay_in_the_personal_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    assert choice.load_choices() == {}
    choice.save_choice("code", "gpt-oss:20b")
    assert choice.save_choice("picture", "krea2-turbo") == {"code": "gpt-oss:20b", "picture": "krea2-turbo"}
    assert choice.save_choice("code", "") == {"picture": "krea2-turbo"} == choice.load_choices()
    assert [p.name for p in (tmp_path / "personal").iterdir()] == ["choices.json"]
    with pytest.raises(ValueError, match="no work called"):
        choice.save_choice("cooking", "x")
    (tmp_path / "personal" / "choices.json").write_text("{broken", encoding="utf-8")
    assert choice.load_choices() == {}


def test_a_name_any_library_uses_is_taken() -> None:
    for name in (
        "qwen3:14b",
        "maker/model:tag",
        "hf.co/unsloth/Some-Model-GGUF:Q4_K_M",
        " ollama run gemma4:12b ",
    ):
        assert fetch.named(name) == name.strip().removeprefix("ollama run ")
    for wrong in ("", "not a name", "../../etc", "a;b", "http://x.test/a", "-x", "a" * 200, "x/y/z/w"):
        with pytest.raises(FetchError):
            fetch.named(wrong)


async def _fetched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lines: list[dict[str, Any]], room: int = 10**12
) -> tuple[fetch.Fetch, list[bool]]:
    done: list[bool] = []
    monkeypatch.setattr(fetch, "store", lambda: tmp_path)
    monkeypatch.setattr(fetch, "free", lambda _folder: room)

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/pull" and json.loads(request.content)["model"] == "some:7b"
        return httpx.Response(200, text="\n".join(json.dumps(line) for line in lines))

    fetcher = Fetcher("http://127.0.0.1:1", lambda: done.append(True), httpx.MockTransport(answer))
    work = fetcher.start("some:7b")
    assert fetcher._task is not None
    with pytest.raises(FetchError, match="still being"):
        fetcher.start("other:7b")
    await fetcher._task
    return work, done


async def test_fetching_a_model_says_how_far_it_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    lines: list[dict[str, Any]] = [
        {"status": "pulling manifest"},
        {"status": "pulling a", "digest": "a", "total": 100, "completed": 60},
        {"status": "pulling a", "digest": "a", "total": 100, "completed": 100},
        {"status": "pulling b", "digest": "b", "total": 20},
        {"status": "success"},
    ]
    work, done = await _fetched(monkeypatch, tmp_path, lines)
    assert (work.done, work.total, work.error, work.finished) == (120, 120, "", True) and done == [True]


@pytest.mark.parametrize(
    ("lines", "room", "said"),
    [
        ([{"error": "pull model manifest: file does not exist"}], 10**12, "There is no model called some:7b"),
        ([{"error": "requires a newer version of Ollama"}], 10**12, "needs a newer Ollama"),
        ([{"digest": "a", "total": 9 * 10**9}], 10**9, "not enough room"),
        ([{"status": "pulling manifest"}], 10**12, "broke off"),
    ],
)
async def test_a_model_that_cannot_be_fetched_is_told(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lines: list[dict[str, Any]], room: int, said: str
) -> None:
    work, done = await _fetched(monkeypatch, tmp_path, lines, room)
    assert said in work.error and work.finished and not done


def test_the_owner_sees_who_does_what(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(suite, "this_pc", lambda: HERE)
    monkeypatch.setattr(fetch, "store", lambda: None)
    monkeypatch.setattr(
        suite, "load_choices", lambda: {"code": "gpt-oss:20b", "chat": "gone:1b", "video": "film"}
    )
    seeing = frozenset({"completion", "tools", "vision"})
    facts = {
        "gemma4:12b": _facts("gemma4:12b", 8, abilities=seeing),
        "gpt-oss:20b": _facts("gpt-oss:20b", 13.8),
    }
    film = {
        "id": "film", "name": "Film", "kind": "video", "ready": True, "allowed": True, "used": True, "size": 9,
        "folder": "D:/films", "fits": True, "slow": False, "licence": "MIT",
    }  # fmt: skip
    seen = suite.overview(facts, [film, film | {"id": "x", "kind": "picture", "ready": False}])
    roles = {r["id"]: r for r in seen["roles"]}
    assert set(roles) == {*ROLES, "picture", "video"}
    assert (roles["code"]["choice"], roles["code"]["now"]) == ("gpt-oss:20b", "gpt-oss:20b")
    # A pick that is no longer here does not count.
    assert (roles["chat"]["choice"], roles["chat"]["now"]) == ("", "gemma4:12b")
    assert [o["id"] for o in roles["seeing"]["options"]] == ["gemma4:12b"]
    assert roles["video"]["now"] == "film" and roles["picture"]["options"] == []
    shelf = {b["id"]: b for b in seen["shelf"]}
    assert shelf["gemma4:12b"]["installed"] and "Talking" in shelf["gemma4:12b"]["advised"]
    assert not shelf["qwen3:14b"]["installed"] and shelf["qwen3:14b"]["fits"] == "card"
    assert not shelf["qwen3.5:4b"]["advised"]
    monkeypatch.setattr(suite, "slow", lambda _: True)
    monkeypatch.setattr(fetch, "store", lambda: Path("E:/models"))

    def quick(facts: dict[str, Facts | None]) -> list[str]:
        shown = suite.overview(facts, [])["shelf"]
        return next(list(b["advised"]) for b in shown if b["id"] == "qwen3.5:4b")

    # On a slow drive a small model is worth having, unless one is here.
    assert quick(dict(facts)) == ["Quick answers after the start"]
    assert quick({**facts, "small:3b": _facts("small:3b", 2)}) == []
    monkeypatch.setattr(fetch, "store", lambda: None)
    # One list with everything that is here, whatever it does.
    items = {i["id"]: i for i in seen["items"]}
    assert items["film"]["group"] == "Videos" and items["film"]["path"] == "D:/films"
    assert items["film"]["used_for"] == ("Making videos",)
    assert "Talking" in items["gemma4:12b"]["used_for"] and items["gemma4:12b"]["can"] == (
        "uses tools", "sees pictures",
    )  # fmt: skip
    assert items["gpt-oss:20b"]["used_for"] == ("Pages and code", "Deep research")
    assert items["gpt-oss:20b"]["optimise"]


# In the assistant


async def _asked(
    tmp_path: Path, shown: dict[str, dict[str, Any]], answer: Callable[[dict[str, Any]], str], **turn: Any
) -> tuple[str, list[dict[str, Any]]]:
    bodies: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        match request.url.path:
            case "/api/tags":
                return httpx.Response(200, json={"models": [{"name": n, "size": 5 * 10**9} for n in shown]})
            case "/api/ps":
                return httpx.Response(200, json={"models": [{"name": next(iter(shown))}]})
            case "/api/show":
                return httpx.Response(200, json=shown[body["model"]])
            case "/api/chat":
                bodies.append(body)
                said = json.dumps({"length": "short"}) if "format" in body else answer(body)
                return httpx.Response(200, text=json.dumps({"message": {"content": said}, "done": True}))
        return httpx.Response(200, json={})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    first = f"ollama/{next(iter(shown))}"
    rt = AssistantRuntime(
        "http://127.0.0.1:1", (first,), tmp_path, history, transport=httpx.MockTransport(handle)
    )
    try:
        chunks = [
            c async for c in rt.stream(**({"session_ref": "s", "model": first, "text": "say hello"} | turn))
        ]
        done = chunks[-1]
        assert isinstance(done, Completed)
        return done.text, bodies
    finally:
        await rt.aclose()


async def test_an_old_model_without_tools_or_thinking_still_answers(tmp_path: Path) -> None:
    said, bodies = await _asked(tmp_path, {"old:7b": OLD}, lambda _b: "Hello.", reasoning=True)
    assert said == "Hello."
    assert all(not b["tools"] and "think" not in b and b["options"]["num_ctx"] == 4_096 for b in bodies)


async def test_a_model_that_cannot_see_is_told_what_a_picture_shows(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        match request.url.path:
            case "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "old:7b"}, {"name": "gemma4:12b"}]})
            case "/api/show":
                return httpx.Response(200, json=GEMMA if body["model"] == "gemma4:12b" else OLD)
            case "/api/chat":
                bodies.append(body)
                said = "A blue button at 40, 20." if body["model"] == "gemma4:12b" else "Press it."
                return httpx.Response(200, text=json.dumps({"message": {"content": said}, "done": True}))
        return httpx.Response(200, json={"models": []})

    async def history(_ref: str) -> list[dict[str, Any]]:
        return []

    bodies: list[dict[str, Any]] = []
    rt = AssistantRuntime("http://127.0.0.1:1", (), tmp_path, history, transport=httpx.MockTransport(handle))
    ask = [{"role": "user", "content": "What now?", "images": ["AAAA"]}]
    try:
        for _ in range(2):
            async for _part in rt._chat("ollama/old:7b", ask, [], False):
                pass
    finally:
        await rt.aclose()
    # The picture is looked at once, and the answering model reads it as words.
    assert [b["model"] for b in bodies] == ["gemma4:12b", "old:7b", "old:7b"]
    assert "images" not in bodies[1]["messages"][0]
    assert "A blue button at 40, 20." in bodies[2]["messages"][0]["content"]


def test_the_full_cores_of_a_mixed_processor_are_counted() -> None:
    def core(speed: int, more: int = 0) -> bytes:
        return struct.pack("<IIBB", 0, 48 + more, 0, speed) + bytes(38 + more)

    assert _fastest(core(1) * 8 + core(0) * 12) == 8
    assert _fastest(core(0) * 6) == 0 and _fastest(b"") == 0
    # Entries of other lengths and kinds are stepped over, and a damaged list ends the count.
    assert _fastest(core(0, 16) + struct.pack("<II", 3, 32) + bytes(24) + core(2)) == 1
    assert _fastest(core(1) + bytes(48)) == 0
    assert fast_cores() >= 0
