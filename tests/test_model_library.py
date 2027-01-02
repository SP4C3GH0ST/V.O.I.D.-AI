"""Adding a model that is already on the PC, and finding out what suits each one here."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import struct
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from void.models import adding, collection, exam, gguf, learned, optimise, pc
from void.models.adding import Adder, look
from void.models.exam import Reply
from void.models.facts import Facts
from void.models.fetch import FetchError
from void.models.learned import Measured, signature
from void.models.optimise import OptimiseError, Optimiser
from void.models.pc import Pc
from void.models.shelf import best
from void.models.tune import WINDOW, tune
from void.personal import models as personal
from void.pictures import library
from void.pictures.catalog import MODELS
from void.pictures.studio import Studio

HERE = Pc("A card", 15.9, 31.8, 28)
SMALL = Pc("A small card", 8.0, 32.0, 8)
NO_CARD = Pc("", 0.0, 16.0, 8)


@pytest.fixture(autouse=True)
def _own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    (tmp_path / "personal").mkdir()
    monkeypatch.setattr(library, "places", lambda *_: [])


# What a file says


def _text(value: str) -> bytes:
    data = value.encode()
    return struct.pack("<Q", len(data)) + data


def _model(path: Path, tables: dict[str, int] | None = None, **said: str | int) -> Path:
    """A model file with a head and as many bytes of weights as `tables` tell."""
    facts: dict[str, str | int] = {
        "general.architecture": "llama", "general.name": "Little Poet", "general.file_type": 15, **said,
    }  # fmt: skip
    held = b"GGUF" + struct.pack("<IQQ", 3, len(tables or {}), len(facts) + 1)
    for key, value in facts.items():
        held += _text(key.replace("__", "."))
        held += (
            struct.pack("<I", 8) + _text(value) if isinstance(value, str) else struct.pack("<II", 4, value)
        )
    held += _text("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 100) + _text("word") * 100
    at = 0
    for name, size in (tables or {}).items():
        held += _text(name) + struct.pack("<IQQIQ", 2, 4, 4, 0, at)
        at += size
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as file:
        file.write(held)
        file.truncate(len(held) + at)
    return path


def test_a_model_file_is_read_without_its_weights(tmp_path: Path) -> None:
    file = _model(
        tmp_path / "a.gguf", llama__context_length=8_192, general__license="mit", tokenizer__chat_template="x"
    )
    head = gguf.read_head(file)
    assert (head.name, head.arch, head.quantisation, head.licence) == (
        "Little Poet",
        "llama",
        "Q4_K_M",
        "mit",
    )
    assert head.context == 8_192 and head.template and head.kind == "model"


@pytest.mark.parametrize("held", [b"", b"nothing of the kind", b"GGUF", b"GGUF" + b"\xff" * 200])
def test_a_damaged_file_is_told_and_not_believed(tmp_path: Path, held: bytes) -> None:
    (tmp_path / "a.gguf").write_bytes(held)
    with pytest.raises(gguf.NotGguf):
        gguf.read_head(tmp_path / "a.gguf")
    assert not look(tmp_path / "a.gguf").known


def test_a_very_large_table_of_words_needs_no_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Four gigabytes for real would only test the drive: the rule is the same with a smaller step.
    monkeypatch.setattr(gguf, "TABLE_ON_DRIVE", 1_000)
    tables = {"token_embd.weight": 700, "per_layer_token_embd.weight": 5_000, "blk.0.weight": 300}
    assert gguf.resting(_model(tmp_path / "a.gguf", tables)) == 5_000
    size = (tmp_path / "a.gguf").stat().st_size
    ((start, end),) = gguf.tables_on_drive(tmp_path / "a.gguf", size)
    # What is loaded and what is left there make up the whole file.
    assert end - start == 5_000
    assert sum(b - a for a, b in gguf.loaded_parts(tmp_path / "a.gguf", size)) == size - 5_000
    assert gguf.resting(_model(tmp_path / "b.gguf", {**tables, "per_layer_token_embd.weight": 900})) == 0
    assert gguf.beside(tmp_path / "b.gguf") == 900 and gguf.beside(tmp_path / "a.gguf") == 0


def test_the_first_layers_are_found_where_the_file_says(tmp_path: Path) -> None:
    tables = {
        "token_embd.weight": 64,
        "per_layer_token_embd.weight": 512,
        "blk.0.a.weight": 96,
        "blk.0.b.weight": 32,
    }
    file = _model(
        tmp_path / "a.gguf", {**tables, "blk.1.a.weight": 64, "blk.10.a.weight": 32, "output.weight": 64}
    )
    size = file.stat().st_size
    first = -(-(size - 864) // 32) * 32
    # The words, then two layers. The tenth is not among them, although its name begins like the first one's.
    assert gguf.first_layers(file, size, 2) == ((first, first + 64), (first + 576, first + 768))
    assert gguf.first_layers(file, size, 0) == ((first, first + 64),)


# What lies at a place


def test_a_language_model_is_recognised_with_its_eyes_and_its_neighbours(tmp_path: Path) -> None:
    file = _model(tmp_path / "Little-Poet-Q4_K_M.gguf", tokenizer__chat_template="x")
    _model(tmp_path / "mmproj-F16.gguf", general__architecture="clip")
    other = _model(tmp_path / "More-Q8.gguf", tokenizer__chat_template="x")
    found = look(file)
    assert (found.kind, found.title, found.name) == ("language", "Little Poet", "little-poet:q4_k_m")
    assert [p.name for p in found.files] == [file.name, "mmproj-F16.gguf"] and "with eyes" in found.detail
    assert look(tmp_path).others == (other,)
    assert "only the eyes" in look(tmp_path / "mmproj-F16.gguf").title


def test_a_model_in_pieces_needs_all_of_them(tmp_path: Path) -> None:
    first = _model(tmp_path / "big-00001-of-00002.gguf")
    assert "big-00002-of-00002.gguf is missing" in look(first).title
    second = _model(tmp_path / "big-00002-of-00002.gguf")
    assert look(second).files == (first, second)


def test_other_kinds_of_models_are_recognised(tmp_path: Path) -> None:
    def put(name: str) -> None:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")

    for name in ("store/blobs/x", "store/manifests/x", "say/kokoro-v1.0.onnx", "say/voices-v1.0.bin"):
        put(name)
    for name in ("ears/large/model.bin", "ears/large/config.json", "who/campplus.onnx", "old/m.safetensors"):
        put(name)
    kinds = {n: look(tmp_path / n).kind for n in ("store", "say", "ears", "who", "old", "gone")}
    assert kinds == {
        "store": "store", "say": "voice", "ears": "hearing", "who": "voiceprint", "old": "unknown",
        "gone": "unknown",
    }  # fmt: skip
    assert look(tmp_path / "say" / "voices-v1.0.bin").kind == "voice"
    assert look(tmp_path / "ears").folder == tmp_path / "ears"
    assert "GGUF" in look(tmp_path / "old").title


def test_a_picture_model_is_known_by_its_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The same model with files of a few bytes: the real ones would fill the drive.
    model = replace(MODELS[0], parts=tuple(replace(p, size=16) for p in MODELS[0].parts))
    monkeypatch.setattr(adding, "MODELS", (model,))
    for part in model.parts:
        (tmp_path / part.name).write_bytes(b"x" * 16)
    found = look(tmp_path)
    assert found.kind == "pictures" and model.name in found.title and found.detail == "pictures and videos"
    adding.use_folder(found)
    adding.use_folder(found)
    assert personal.more_places() == [tmp_path]
    personal.forget_place(tmp_path)
    assert personal.more_places() == []


# Into Ollama


class _Ollama:
    """The part of Ollama that takes files: a blob is there once it was sent, or once it lies in the store."""

    def __init__(self, store: Path | None = None, refuses: str = "") -> None:
        self.store, self.refuses = store, refuses
        self.sent: dict[str, int] = {}
        self.made: dict[str, Any] = {}

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        at = request.url.path
        if at.startswith("/api/blobs/"):
            digest = at.removeprefix("/api/blobs/")
            if request.method == "POST":
                self.sent[digest] = len(await request.aread())
                return httpx.Response(201)
            linked = self.store is not None and (self.store / "blobs" / digest.replace(":", "-")).is_file()
            return httpx.Response(200 if digest in self.sent or linked else 404)
        self.made = json.loads(request.content)
        if self.refuses:
            return httpx.Response(400, json={"error": self.refuses})
        return httpx.Response(200, json={"status": "success"})


async def _added(place: Path, ollama: _Ollama) -> tuple[adding.Adding, list[bool]]:
    told: list[bool] = []
    adder = Adder(
        "http://ollama", lambda: ollama.store, lambda: told.append(True), httpx.MockTransport(ollama)
    )
    work = adder.start(look(place))
    with pytest.raises(FetchError, match="still being added"):
        adder.start(look(place))
    assert adder._task is not None
    await adder._task
    return work, told


async def test_a_model_on_the_drive_of_the_store_takes_no_second_room(tmp_path: Path) -> None:
    file = _model(tmp_path / "poet.gguf", {"w": 5_000}, tokenizer__chat_template="x")
    store = tmp_path / "store"
    (store / "blobs").mkdir(parents=True)
    ollama = _Ollama(store)
    work, told = await _added(file, ollama)
    assert not work.error and told and "little-poet:q4_k_m" in work.note
    (blob,) = (store / "blobs").iterdir()
    assert blob.stat().st_nlink == 2 and not ollama.sent
    assert ollama.made["files"] == {"poet.gguf": blob.name.replace("-", ":", 1)}


async def test_a_model_on_another_drive_is_copied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = _model(tmp_path / "poet.gguf", {"w": 5_000}, tokenizer__chat_template="x")
    (tmp_path / "store" / "blobs").mkdir(parents=True)
    monkeypatch.setattr(adding, "_linked", lambda *_: False)
    monkeypatch.setattr(adding, "free", lambda _: 10**15)
    ollama = _Ollama(tmp_path / "store")
    work, _ = await _added(file, ollama)
    assert not work.error and list(ollama.sent.values()) == [file.stat().st_size] and file.is_file()
    assert work.done == work.total > 0
    monkeypatch.setattr(adding, "free", lambda _: 10)
    work, told = await _added(file, _Ollama(tmp_path / "store"))
    assert "not enough room" in work.error and not told


async def test_what_ollama_refuses_is_told(tmp_path: Path) -> None:
    file = _model(tmp_path / "poet.gguf", tokenizer__chat_template="x")
    work, told = await _added(file, _Ollama(refuses="unknown architecture"))
    assert "unknown architecture" in work.error and not told
    with pytest.raises(FetchError):
        Adder("http://ollama", lambda: None, lambda: None).start(look(tmp_path / "nothing"))


# The list


def test_the_list_knows_which_files_a_model_has(tmp_path: Path) -> None:
    layers = [
        {"mediaType": f"application/vnd.ollama.image.{what}", "digest": "sha256:" + letter * 64}
        for what, letter in (("model", "a"), ("template", "b"), ("projector", "c"))
    ]
    note = tmp_path / "manifests" / "registry.ollama.ai" / "library" / "poet" / "1b"
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({"layers": layers}), encoding="utf-8")
    assert [p.name[-1] for p in collection.weights_of(tmp_path, "poet:1b")] == ["a", "c"]
    assert collection.weights_of(tmp_path, "poet:2b") == collection.weights_of(tmp_path, "../x:1b") == []
    facts = {"poet:1b": Facts("poet:1b", 9), "hf.co/maker/Some-Model-GGUF:Q4": None}
    other, poet = collection.language(facts, {}, {"chat": "poet:1b"}, HERE, tmp_path)
    assert poet.path.endswith("sha256-" + "a" * 64) and poet.used_for == ("Talking",)
    assert other.name == "Some-Model (Q4)" and not other.optimise


# The tasks


def test_the_right_answers_are_right() -> None:
    """The answers V.O.I.D. judges by, worked out here a second time by running them."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        exec(exam.PUZZLE, {})  # noqa: S102
    assert said.getvalue().strip() == "[-2, -2, 1] 4"
    code = "\n".join(line[3:] for line in exam.BROKEN.splitlines())
    held: dict[str, Any] = {}
    exec(code.replace("middle + 1]", "middle]").replace("[middle] + ", "[middle - 1] + "), held)  # noqa: S102
    assert held["median"]([4, 1, 3, 2]) == 2.5 and held["median"]([3, 1, 2]) == 2


_GOOD: dict[str, str] = {
    "why is the sky blue": "Air scatters blue light far more than red light.",
    "95 minutes": "It ends at 16:05.",
    "breakfast": "I don't know, you have not told me.",
    "Invoice 2047": '{"company": "Brightwater Tools", "net": 292.5, "total": 351.0, "due_date": "2026-03-17"}',
    "houseplants": json.dumps(
        {"sections": [{"title": t, "points": ["a", "b", "c"]} for t in ("Light", "Water", "Soil", "Pots", "Summary")]}
    ),
    "SQLite": "```sql\nSELECT name, COALESCE(SUM(CASE WHEN cancelled = 0 THEN amount END), 0) AS s FROM customers "
    "LEFT JOIN orders ON orders.customer_id = customers.id GROUP BY customers.id ORDER BY s DESC;\n```",
    "Python program print": '{"list": "[-2, -2, 1]", "number": 4}',
    "One line of this function": '{"line": 6, "fixed_line": "return (ordered[middle - 1] + ordered[middle]) / 2"}',
    "From this report": '{"visitors": 7000, "paying": 5000, "income": 60000}',
    "Look at the picture": '{"gate_code": "KX-4827", "boarding": "18:45", "red_circles": 4}',
    "complete HTML page": "```html\n<!doctype html><html><body><b id=count>0</b><button id=more></button>"
    "<button id=less></button><button id=reset></button></body></html>\n```",
}  # fmt: skip


def _good(ask: str) -> str:
    return next((said for part, said in _GOOD.items() if part in ask), "")


def test_every_task_takes_the_right_answer_and_no_other(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("void.studio.tryout.problems", lambda _: [])
    tasks = exam.tasks(sees=True, tools=True, thinks=True)
    assert {t.role for t in tasks} == {"chat", "documents", "code", "deep", "seeing"}
    for task in tasks:
        call = ("set_reminder", {"text": "Call the bank", "time": "09:00", "day": "tomorrow"})
        good = Reply("", (call,)) if task.tools else Reply(_good(task.ask))
        assert task.right(good) == 1.0, task.name
        assert task.right(Reply("Sure! Here is what you asked for. I hope it helps. Yes.")) < 0.6, task.name
        assert task.right(Reply("")) < 0.6, task.name


@pytest.mark.parametrize(
    "query", ["DROP TABLE orders", "SELECT load_extension('x')", "SELECT 1; DROP TABLE orders", "WITH RECURSIVE "
              "c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c) SELECT n, n FROM c WHERE n < 0"],
)  # fmt: skip
def test_a_query_of_a_model_can_only_read(query: str) -> None:
    task = next(t for t in exam.tasks(sees=False, tools=False, thinks=False) if t.name == "Writing a query")
    assert task.right(Reply(query)) == 0.0


# Optimising


class _Card:
    """An Ollama whose speed depends on the settings. Larger pieces to read are quicker here."""

    def __init__(self, knows: bool = True, breaks: str = "") -> None:
        self.knows, self.breaks = knows, breaks
        self.asked: list[dict[str, Any]] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append(body)
        await asyncio.sleep(0)
        if self.breaks:
            return httpx.Response(500, json={"error": self.breaks})
        if request.url.path == "/api/generate":
            quick = 1.5 if body["options"].get("num_batch") == 1_024 else 1.0
            return httpx.Response(
                200,
                json={
                    "prompt_eval_count": 2_000, "prompt_eval_duration": 1e9 / quick,
                    "eval_count": 100, "eval_duration": 2e9 / quick,
                },
            )  # fmt: skip
        ask = body["messages"][0]["content"]
        message: dict[str, Any] = {"content": _good(ask) if self.knows else "No idea."}
        if self.knows and body.get("tools"):
            given = {"text": "Call the bank", "time": "09:00", "day": "tomorrow"}
            message["tool_calls"] = [{"function": {"name": "set_reminder", "arguments": given}}]
        return httpx.Response(200, json={"message": message})


POET = Facts(
    "poet:7b", 5_000_000_000, abilities=frozenset({"completion", "tools"}), known=True, per_token=50_000
)


def _optimiser(card: _Card, busy: str = "", **more: Any) -> Optimiser:
    async def facts() -> dict[str, Facts | None]:
        return {POET.name: POET}

    async def nothing() -> None:
        return None

    async def near(_: str) -> None:
        return None

    async def other(name: str, say: Any) -> Measured:
        say("Making a picture")
        return Measured(name, "2026-12-31", "here", load_s=12.0)

    given: dict[str, Any] = {
        "facts": facts, "pc": lambda: HERE, "room": nothing, "near": near, "settle": near, "busy": lambda: busy,
        "done": nothing, "other": other,
    }  # fmt: skip
    return Optimiser("http://ollama", transport=httpx.MockTransport(card), **{**given, **more})


async def _optimise(optimiser: Optimiser, *names: str) -> optimise.Optimise:
    work = optimiser.start(list(names))
    assert optimiser._task is not None
    await optimiser._task
    return work


async def test_optimising_keeps_what_is_faster_and_says_what_a_model_can(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("void.studio.tryout.problems", lambda _: [])
    work = await _optimise(_optimiser(card := _Card()), POET.name, "krea")
    assert not work.error and work.done == work.total
    kept = learned.valid({POET.name: POET}, HERE)[POET.name]
    assert kept.options == {"num_batch": 1_024} and kept.writes == 75
    assert set(kept.marks) == {"chat", "documents", "code", "deep"} and set(kept.marks.values()) == {1.0}
    assert "100 percent" in work.results[POET.name] and "Faster settings" in work.results[POET.name]
    assert learned.all_measured()["krea"].load_s == 12
    # The tasks themselves already ran with the faster setting.
    assert card.asked[-1]["options"]["num_batch"] == 1_024
    # On another PC, or with another file of the same name, none of it counts.
    assert not learned.valid({POET.name: POET}, Pc("Another card", 8, 16, 8))
    assert not learned.valid({POET.name: replace(POET, size=6_000_000_000)}, HERE)


async def test_a_model_that_needs_the_form_in_words_is_judged_with_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Missing(_Card):
        async def __call__(self, request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            if body.get("format") and "JSON schema" not in body["messages"][0]["content"]:
                return httpx.Response(200, json={"message": {"content": "", "thinking": "Let me see"}})
            return await super().__call__(request)

    monkeypatch.setattr("void.studio.tryout.problems", lambda _: [])
    work = await _optimise(_optimiser(_Missing()), POET.name)
    assert not work.error
    assert set(learned.valid({POET.name: POET}, HERE)[POET.name].marks.values()) == {1.0}


async def test_a_model_that_does_not_run_is_told_and_the_next_one_goes_on() -> None:
    work = await _optimise(_optimiser(_Card(breaks="not enough memory")), POET.name, "krea")
    assert "not enough memory" in work.results[POET.name] and "krea" in learned.all_measured()
    assert POET.name not in learned.all_measured()


async def test_a_load_that_ollama_gave_up_on_is_tried_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("void.studio.tryout.problems", lambda _: [])
    read: list[str] = []

    async def near(name: str) -> None:
        read.append(name)

    class Slow(_Card):
        async def __call__(self, request: httpx.Request) -> httpx.Response:
            if len(self.asked) < fails:
                self.asked.append({})
                return httpx.Response(500, json={"error": "timed out waiting for llama-server to start"})
            return await super().__call__(request)

    fails = 1
    work = await _optimise(_optimiser(Slow(), near=near), POET.name)
    assert "100 percent" in work.results[POET.name] and read == [POET.name] * 2
    fails = 2
    work = await _optimise(_optimiser(Slow(), near=near), POET.name)
    assert "timed out" in work.results[POET.name]


async def test_a_model_that_breaks_off_for_want_of_memory_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = "llama-server process has terminated: exit status 0xc0000409"
    monkeypatch.setattr(pc, "memory_to_give", lambda: 3 * pc.GB)
    work = await _optimise(_optimiser(card := _Card(breaks=broken)), POET.name)
    assert len(card.asked) == 2 and "Close programs" in work.results[POET.name]
    # With enough of it the reason is another one.
    monkeypatch.setattr(pc, "memory_to_give", lambda: 30 * pc.GB)
    work = await _optimise(_optimiser(_Card(breaks=broken)), POET.name)
    assert "0xc0000409" in work.results[POET.name] and pc.too_little_memory(5) == ""
    monkeypatch.setattr(pc, "memory_to_give", lambda: 0)
    assert pc.too_little_memory(5) == ""


async def test_a_model_is_measured_once_everything_it_needs_is_near(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("void.studio.tryout.problems", lambda _: [])
    monkeypatch.setattr(optimise, "START_S", -1.0)
    asked_before: list[int] = []

    async def settle(_: str) -> None:
        asked_before.append(sum(1 for a in card.asked if a.get("prompt")))

    await _optimise(_optimiser(card := _Card(), settle=settle), POET.name)
    # Each time after it was loaded, and before it is timed.
    assert asked_before == list(range(len(asked_before))) and len(asked_before) > 2


async def test_a_model_that_takes_minutes_to_load_is_not_loaded_for_every_trial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("void.studio.tryout.problems", lambda _: [])
    await _optimise(_optimiser(card := _Card()), POET.name)
    # The tasks are done with what turned out best, loaded once before them.
    first = next(n for n, a in enumerate(card.asked) if "messages" in a)
    assert card.asked[first - 1]["prompt"] == "" and card.asked[first - 1]["options"]["num_batch"] == 1_024
    monkeypatch.setattr(optimise, "RELOAD_PATIENCE_S", -1.0)
    monkeypatch.setattr(optimise, "free_memory", lambda: POET.size - 1)
    await _optimise(_optimiser(card := _Card()), POET.name)
    assert len({json.dumps({**a["options"], "num_predict": 0}) for a in card.asked if "prompt" in a}) <= 2
    assert not any("num_batch" in a["options"] for a in card.asked)


async def test_optimising_makes_way_at_once() -> None:
    ended: list[bool] = []

    async def done() -> None:
        ended.append(True)

    class Slow(_Card):
        async def __call__(self, request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(30)
            return httpx.Response(200, json={})

    optimiser = _optimiser(Slow(), done=done)
    work = optimiser.start([POET.name])
    with pytest.raises(OptimiseError, match="Another model"):
        optimiser.start([POET.name])
    await asyncio.sleep(0.05)
    await optimiser.cancel("You asked something.")
    assert work.finished and work.error == "You asked something." and ended and not optimiser.running
    with pytest.raises(OptimiseError, match="still working"):
        _optimiser(_Card(), busy="still working").start([POET.name])
    with pytest.raises(OptimiseError):
        _optimiser(_Card()).start([])


# What it changes


def _measured(facts: Facts, writes: float = 60, **more: Any) -> Measured:
    return Measured(facts.name, "2026-12-31", signature(facts, HERE), writes=writes, **more)


def test_a_measured_model_can_take_over_the_work_it_is_better_at() -> None:
    known = Facts(
        "gpt-oss:20b", 13_800_000_000, abilities=frozenset({"completion"}), known=True, per_token=50_000
    )
    poet = replace(POET, name="new:9b")
    here = {f.name: f for f in (known, poet)}
    assert best("code", here, HERE)[0] == "gpt-oss:20b"
    good = {poet.name: _measured(poet, marks={"code": 1.0})}
    assert best("code", here, HERE, good)[0] == "new:9b"
    # Being right does not help when it crawls, and what was not tried counts for nothing.
    assert (
        best("code", here, HERE, {poet.name: _measured(poet, 1.0, marks={"code": 1.0})})[0] == "gpt-oss:20b"
    )
    assert best("deep", here, HERE, good)[0] == "gpt-oss:20b"


def test_the_fastest_settings_are_used_on_this_pc_only() -> None:
    measured = _measured(POET, options={"num_batch": 2_048}, window=8_192)
    tuned = tune(POET, HERE, measured=measured)
    assert tuned.window == 8_192 and tuned.for_ollama()["num_batch"] == 2_048
    usual = tune(POET, HERE, measured=replace(measured, for_pc="another"))
    assert usual.window == WINDOW and "num_batch" not in usual.for_ollama()


def test_a_model_that_is_too_large_leaves_the_card_room_to_breathe() -> None:
    """Ollama fills a card over the brim, because the driver does not say what other programs have of it."""
    large = replace(POET, name="large", size=14_900_000_000, per_token=20_000, layers=41, sparse=True)
    options = tune(large, HERE).for_ollama()
    assert large.fits(HERE, 12_288) == "shared" and 33 <= options["num_gpu"] <= 37
    # More to remember leaves less room, and a small card takes fewer.
    assert tune(large, HERE, 65_536).for_ollama()["num_gpu"] < options["num_gpu"]
    assert 0 < tune(large, SMALL).for_ollama()["num_gpu"] < 20
    assert tune(replace(large, size=200_000_000_000), SMALL).for_ollama()["num_gpu"] <= 1
    # One that takes most of the memory is used where Windows keeps its file, without a second copy.
    huge = replace(large, size=22_700_000_000)
    assert huge.heavy(HERE, WINDOW) and tune(huge, HERE).for_ollama()["use_mmap"] is True
    assert not huge.heavy(replace(HERE, memory_gb=64.0), WINDOW) and "use_mmap" not in options
    # A processor with small cores beside the full ones lets only the full ones work on the rest.
    mixed = replace(HERE, fast=8)
    assert tune(large, mixed).for_ollama()["num_thread"] == 8 and "num_thread" not in options
    assert "num_thread" not in tune(POET, mixed).for_ollama()
    # What fits, a PC with several cards, one without any, and a model that does not say: as Ollama decides.
    several = replace(HERE, cards=2)
    for facts, here in ((POET, HERE), (large, several), (large, NO_CARD), (replace(large, layers=0), HERE)):
        assert "num_gpu" not in tune(facts, here).for_ollama()


def test_a_large_table_stays_on_the_drive() -> None:
    assert tune(replace(POET, resting=2_000_000_000), HERE).for_ollama()["use_mmap"] is True
    assert "use_mmap" not in tune(POET, HERE).for_ollama()


def test_what_was_measured_survives_a_damaged_file_and_can_be_forgotten() -> None:
    learned.keep(_measured(POET))
    learned.saw_drive("E:", 700_000_000, 10)
    learned.saw_drive("E:", 1_000, 1)
    assert learned.drive_speed("e:") == 70_000_000 and learned.drive_speed("D:") == 0
    # Somebody else read from it too. Once that is over, the drive is as quick as before.
    learned.saw_drive("E:", 700_000_000, 70)
    assert learned.drive_speed("e:") == 58_000_000
    learned.saw_drive("E:", 700_000_000, 10)
    assert learned.drive_speed("e:") > 67_000_000
    learned.forget(POET.name)
    assert not learned.all_measured() and learned.drive_speed("e:") > 0
    (personal.models_path().with_name("measured.json")).write_text("{ not whole", encoding="utf-8")
    assert not learned.all_measured()
    learned.keep(_measured(POET))
    assert POET.name in learned.all_measured()


async def test_a_picture_model_is_tried_smaller_until_the_card_holds_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from void.pictures.engine import EngineError, Painted

    studio = Studio(tmp_path)
    sizes: list[int] = []

    async def paint(job: Any) -> AsyncIterator[Any]:
        sizes.append(job.width * job.height)
        if len(sizes) == 1:
            raise EngineError("The graphics card is too small.")
        yield Painted(b"")

    monkeypatch.setattr(studio, "paint", paint)
    measured = await studio.measure(MODELS[0], lambda _: None)
    assert measured.options == {"share": 0.7} and sizes[1] == pytest.approx(sizes[0] * 0.7, rel=0.05)
