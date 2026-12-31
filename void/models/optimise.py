"""Finding out how a model runs best on this PC, and what it is good at. Only when the owner asks for it.

First the speed: the same piece of work with a few settings that matter, each kept only when it is clearly faster.
Then small tasks with one right answer for every kind of work. Nothing leaves this PC, and nothing about the model
itself is changed: what was found is written down in the owner's personal folder.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
import psutil

from void.awake import awake_for
from void.models import exam, learned
from void.models.facts import Facts
from void.models.forms import may_miss, spelled_out
from void.models.learned import Measured
from void.models.pc import Pc, free_memory, too_little_memory
from void.models.tune import Tune, tune

log = logging.getLogger("void.models")

LONGEST_LOAD_S = 1_500.0
CLEARLY = 0.94
"""Another setting has to save at least this much of the time, so that chance does not decide."""
START_S = 1.0
"""Quicker than this it was loaded already."""
RELOAD_PATIENCE_S = 75.0
"""Settings that need the model loaded anew are tried only while that is quick."""
READ, WRITTEN = 2_500, 350
"""A usual turn: tokens it is given, and tokens it answers with. Speed is judged by the time this takes."""


class OptimiseError(Exception):
    """What went wrong, in words for the owner."""


@dataclass(frozen=True)
class Speed:
    reads: float
    writes: float
    load_s: float = 0.0

    @property
    def turn_s(self) -> float:
        return READ / max(self.reads, 0.1) + WRITTEN / max(self.writes, 0.1)


@dataclass
class Optimise:
    """How far it is, for the Settings page."""

    models: list[str]
    now: str = ""
    step: str = ""
    done: int = 0
    total: int = 0
    error: str = ""
    finished: bool = False
    results: dict[str, str] = field(default_factory=dict)
    """Model to one line about how it went."""


Other = Callable[[str, Callable[[str], None]], Awaitable[Measured]]
"""Measures a model that Ollama does not run, such as one for pictures."""


class Optimiser:
    def __init__(
        self,
        base_url: str,
        *,
        facts: Callable[[], Awaitable[dict[str, Facts | None]]],
        pc: Callable[[], Pc],
        room: Callable[[], Awaitable[None]],
        near: Callable[[str], Awaitable[None]],
        settle: Callable[[str], Awaitable[None]],
        busy: Callable[[], str],
        done: Callable[[], Awaitable[None]],
        other: Other,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url, self._transport = base_url, transport
        self._facts, self._pc, self._room, self._busy = facts, pc, room, busy
        self._near, self._settle = near, settle
        self._done, self._other = done, other
        self.work: Optimise | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, names: list[str]) -> Optimise:
        if self.running:
            raise OptimiseError("Another model is being optimised.")
        if why := self._busy():
            raise OptimiseError(why)
        if not names:
            raise OptimiseError("There is no model to optimise.")
        work = self.work = Optimise(names, step="Starting", total=len(names) * 100)
        self._task = asyncio.create_task(self._run(work), name="optimise")
        awake_for(self._task, "optimising a model")
        return work

    async def cancel(self, why: str = "Stopped. What was finished is kept.") -> None:
        if self.running and self._task is not None:
            if self.work is not None:
                self.work.error = why
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _run(self, work: Optimise) -> None:
        timeout = httpx.Timeout(30.0, read=LONGEST_LOAD_S)
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=timeout, transport=self._transport, trust_env=False
            ) as client:
                for n, name in enumerate(work.models):
                    work.now, work.done = name, n * 100
                    try:
                        measured = await self._one(client, name, work, n * 100)
                        await asyncio.to_thread(learned.keep, measured)
                        work.results[name] = _in_words(measured)
                    except OptimiseError as e:
                        work.results[name] = str(e)
                    except httpx.HTTPError as e:
                        work.results[name] = f"Ollama did not answer ({type(e).__name__})."
            work.done, work.step = work.total, "Done"
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("optimising failed")
            work.error = "That did not work. The log has the details."
        finally:
            work.finished = True
            await asyncio.shield(self._done())

    async def _one(self, client: httpx.AsyncClient, name: str, work: Optimise, base: int) -> Measured:
        def say(step: str, share: int) -> None:
            work.step, work.done = step, base + share

        facts = (await self._facts()).get(name)
        if facts is None:
            return await self._other(name, lambda step: say(step, 40))
        pc = await asyncio.to_thread(self._pc)
        usual = tune(facts, pc)
        await self._room()
        began = time.monotonic()
        say("Reading it from the drive", 1)
        await self._near(name)
        say("Loading it", 8)
        try:
            first = await self._speed(client, name, usual.for_ollama())
        except OptimiseError as e:
            slow, broke = "timed out" in str(e), "terminated" in str(e)
            if not slow and not broke:
                raise
            # Ollama gives up on a slow drive after five minutes. With what was read by then the second try is quicker.
            say("The drive is slow: loading it once more" if slow else "Loading it once more", 9)
            await self._near(name)
            try:
                first = await self._speed(client, name, usual.for_ollama())
            except OptimiseError as again:
                why = "" if slow else too_little_memory(facts.needs_gb(usual.window))
                raise OptimiseError(why or str(again)) from again
        say("Finding the fastest settings", 25)
        found: dict[str, Any] = {}
        speed = first
        # From a slow drive every trial would take minutes, unless Windows keeps the file in memory.
        if time.monotonic() - began <= RELOAD_PATIENCE_S or facts.size <= await asyncio.to_thread(
            free_memory
        ):
            found, speed = await self._faster(client, name, facts, pc, usual, say)
        options = usual.for_ollama() | found
        # The last trial may not have been the best one.
        await self._load(client, name, options)
        tasks = await asyncio.to_thread(
            lambda: exam.tasks(sees=facts.vision, tools=facts.tools, thinks=facts.known and facts.thinking)
        )
        marks: dict[str, list[float]] = {}
        for n, task in enumerate(tasks):
            say(f"Trying it out: {task.name.lower()}", 45 + 55 * n // len(tasks))
            marks.setdefault(task.role, []).append(await self._try(client, name, task, options, facts))
        window = int(found.get("num_ctx") or 0)
        return Measured(
            model=name,
            at=date.today().isoformat(),
            for_pc=learned.signature(facts, pc),
            load_s=round(first.load_s, 1),
            reads=round(speed.reads, 1),
            writes=round(speed.writes, 1),
            window=window,
            options={k: v for k, v in found.items() if k != "num_ctx"},
            marks={role: round(sum(m) / len(m), 3) for role, m in marks.items()},
        )

    # Speed

    async def _load(self, client: httpx.AsyncClient, name: str, options: Mapping[str, Any]) -> float:
        """Loads it with these settings, unless it is already. The time that took, in seconds."""
        order = {"model": name, "prompt": "", "stream": False, "keep_alive": "10m", "options": dict(options)}
        began = time.monotonic()
        loaded = await client.post("/api/generate", json=order)
        if loaded.status_code != 200:
            raise OptimiseError(f"It does not load here: {_error(loaded)}")
        load_s = time.monotonic() - began
        if load_s > START_S:
            await self._settle(name)
        return load_s

    async def _speed(self, client: httpx.AsyncClient, name: str, options: Mapping[str, Any]) -> Speed:
        """One turn of real length. The load is timed apart, and a text it has not seen keeps nothing from before."""
        load_s = await self._load(client, name, options)
        order = {"model": name, "stream": False, "keep_alive": "10m"}
        text = f"[{time.time_ns()}] {exam.report()}\n\nRetell this report in your own words, at length."
        asked = order | {"prompt": text, "options": {**options, "num_predict": 160, "temperature": 0}}
        answer = await client.post("/api/generate", json=asked)
        if answer.status_code != 200:
            raise OptimiseError(f"It gives no answer here: {_error(answer)}")
        said = answer.json()

        def rate(count: str, took: str) -> float:
            seconds = float(said.get(took) or 0) / 1e9
            return float(said.get(count) or 0) / seconds if seconds > 0 else 0.0

        return Speed(
            rate("prompt_eval_count", "prompt_eval_duration"), rate("eval_count", "eval_duration"), load_s
        )

    def _trials(self, facts: Facts, pc: Pc, usual: Tune) -> list[tuple[str, dict[str, Any]]]:
        """Settings worth trying for this model on this PC, the ones that help most first."""
        whole = facts.fits(pc, usual.window) == "card"
        trials: list[tuple[str, dict[str, Any]]] = []
        if not whole and not facts.sparse:
            for window in (8_192, 6_144):
                if window < usual.window and facts.fits(pc, window) == "card":
                    trials.append(("a shorter memory, so that it fits the card", {"num_ctx": window}))
                    break
        trials.append(("larger pieces to read", {"num_batch": 1_024}))
        trials.append(("the largest pieces to read", {"num_batch": 2_048}))
        if "num_gpu" in usual.options:
            trials.insert(0, ("as much on the graphics card as Ollama takes", {"num_gpu": -1}))
        if not whole and "num_thread" not in usual.options:
            cores = psutil.cpu_count(logical=False) or 0
            if cores and cores != pc.processors:
                trials.append(("only the full processor cores", {"num_thread": cores}))
        if whole and "draft_num_predict" in facts.settings:
            trials.append(("no guessing ahead", {"draft_num_predict": 0}))
        return trials

    async def _faster(
        self,
        client: httpx.AsyncClient,
        name: str,
        facts: Facts,
        pc: Pc,
        usual: Tune,
        say: Callable[[str, int], None],
    ) -> tuple[dict[str, Any], Speed]:
        """The settings that made it clearly faster, one after the other, and how fast it is with them."""
        kept: dict[str, Any] = {}
        best = await self._speed(client, name, usual.for_ollama())
        trials = self._trials(facts, pc, usual)
        for n, (words, change) in enumerate(trials):
            say(f"Trying {words}", 27 + 18 * n // len(trials))
            try:
                tried = await self._speed(client, name, usual.for_ollama() | kept | change)
            except OptimiseError as e:
                log.info("%s with %s: %s", name, change, e)
                continue
            if tried.turn_s < best.turn_s * CLEARLY:
                kept, best = kept | change, tried
            if tried.load_s > RELOAD_PATIENCE_S:
                break
        return kept, best

    # What it is good at

    async def _try(
        self,
        client: httpx.AsyncClient,
        name: str,
        task: exam.Task,
        options: Mapping[str, Any],
        facts: Facts,
    ) -> float:
        # Some models think a little even when they are asked not to. That is no reason to cut their answer off.
        spare = 600 if facts.known and facts.thinking else 0
        message: dict[str, Any] = {"role": "user", "content": task.ask}
        if task.pictures:
            message["images"] = list(task.pictures)
        body: dict[str, Any] = {
            "model": name,
            "messages": [message],
            "stream": False,
            "keep_alive": "10m",
            "options": {**options, **task.options, "temperature": 0, "num_predict": task.most + spare},
        }
        if task.form is not None:
            body["format"] = task.form
        if task.tools:
            body["tools"] = list(task.tools)
        if facts.known and facts.thinking:
            body["think"] = task.think
        answer = await client.post("/api/chat", json=body)
        if answer.status_code != 200:
            log.info("%s, %s: %s", name, task.name, _error(answer))
            return 0.0
        said = answer.json().get("message") or {}
        if task.form is not None and may_miss(facts) and said.get("thinking") and not said.get("content"):
            # The way V.O.I.D. asks such a model for a form as well.
            body["messages"] = spelled_out([message], task.form)
            answer = await client.post("/api/chat", json=body)
            if answer.status_code != 200:
                log.info("%s, %s: %s", name, task.name, _error(answer))
                return 0.0
            said = answer.json().get("message") or {}
        calls = []
        for call in said.get("tool_calls") or []:
            asked = call.get("function") or {}
            given = asked.get("arguments")
            calls.append((str(asked.get("name") or ""), given if isinstance(given, dict) else {}))
        reply = exam.Reply(str(said.get("content") or ""), tuple(calls))
        try:
            mark = float(await asyncio.to_thread(task.right, reply))
        except Exception:
            log.exception("%s, %s could not be judged", name, task.name)
            return 0.0
        log.info("%s, %s: %.2f", name, task.name, mark)
        return min(1.0, max(0.0, mark))


def _error(answer: httpx.Response) -> str:
    try:
        return str(answer.json().get("error") or answer.status_code)[:200]
    except (ValueError, json.JSONDecodeError):
        return str(answer.status_code)


def _in_words(m: Measured) -> str:
    """One line for the owner."""
    if not m.marks:
        return f"Works, about {round(m.load_s)} seconds each."
    mean = sum(m.marks.values()) / len(m.marks)
    changed = " Faster settings were found." if m.options or m.window else ""
    return f"{round(m.writes)} tokens a second, {round(mean * 100)} percent of the tasks right.{changed}"
