"""Quick answers first, better ones as soon as the larger model is there, and the right model for each kind of work.

A large model takes minutes to come from a slow drive. Until then a small one that is here answers. Meanwhile the
large one is read into Windows' file cache, which needs neither the graphics card nor the processor, and it takes over
between two answers. Only one model works at a time: the smallest that does this kind of work as well as the others.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from void.models import gguf, learned
from void.models.facts import Facts
from void.models.pc import Pc, free_memory, give_memory_back, slow, volume
from void.models.shelf import BEST, best, worth
from void.models.tune import WINDOW

log = logging.getLogger("void.models")

PATIENCE_S = 25.0
"""A wait that is worth it for a better answer. For a longer one the quick model answers first."""
CLEARLY_BETTER = 0.08
"""How much better another model has to be at some work before the graphics card is cleared for it."""
START_S = 2.5
FROM_MEMORY = 1.4e9
"""Bytes a second onto the graphics card from a file that Windows still has in memory."""
SLOW_DRIVE, FAST_DRIVE = 60e6, 700e6
"""Bytes a second of a drive nobody has measured yet."""
SPARE_MEMORY = 3 * 1024**3
"""What the other programs of this PC keep while a model is read ahead."""
LEFT_FREE = 1024**3
"""The same for what a loaded model needs from its file. Other programs still get that memory when they want it."""
QUIET_S = 2.0
"""So long nothing is asked or said before the larger model takes over."""
HOME_AFTER_S = 120.0
"""After work with another model the talking one comes back this much later. A second wish is then still quick."""
NEWS_S = 45.0
"""So long the owner is told that a model is ready now."""
_PIECE = 4 * 1024 * 1024
_LOOK_EVERY = 256 * 1024 * 1024
_PROBE = 64 * 1024
_PROBES = 24
_AT_ONCE_S = 0.002


@dataclass
class Coming:
    """A model on its way from the drive."""

    model: str
    work: str
    """What it is wanted for: `chat`, `code`, `documents`."""
    total: int
    speed: float
    """Bytes a second, corrected while it is read."""
    load_s: float
    """What follows the reading: from the memory onto the card, and what did not fit into the memory."""
    done: int = 0
    loads_at: float = 0.0
    """When Ollama began to load it."""
    ready_at: float = 0.0

    @property
    def left_s(self) -> float:
        load_s = self.load_s
        if self.loads_at and not self.ready_at:
            load_s = max(min(load_s, START_S), load_s - (time.monotonic() - self.loads_at))
        return max(0.0, (self.total - self.done) / max(self.speed, 1.0)) + load_s


class Models(Protocol):
    """What the conductor needs of the runtime that talks to Ollama."""

    async def know_all(self) -> dict[str, Facts | None]: ...
    async def loaded_on_gpu(self) -> set[str]: ...
    async def warm_up(self, model: str) -> None: ...
    async def let_go(self, name: str) -> None: ...
    async def back_to_chat(self, model: str) -> None: ...


@dataclass
class Conductor:
    models: Models
    pc: Callable[[], Pc]
    files: Callable[[str], Sequence[Path]]
    """The files of a model on the drive."""
    busy: Callable[[], bool]
    """Something is being answered, said or worked on right now."""
    resting: Callable[[], bool] = lambda: False
    """A game or another program needs the PC. Then nothing is read ahead, and no model comes back."""
    drive_needed: Callable[[], bool] = lambda: False
    """Something that is wanted right now comes from the drive: speech recognition, or a model for pictures. Nothing is
    read ahead then, because it would hold that up for minutes."""
    talker: str = ""
    """Who talks when everything is there."""
    wish: str = ""
    """The model that the owner picked in the chat. It talks in place of `talker` until they pick another."""
    already: set[str] = field(default_factory=set)
    """Models that the start script told Ollama to load. Reading them a second time would only hold that up."""
    stand_in: str = ""
    """Who talks until then. Empty when nobody has to."""
    coming: Coming | None = None
    answering: bool = False
    """The stand-in is loaded."""
    last: str = ""
    """The model V.O.I.D. last chose by itself. Empty when the owner chose."""
    _still: float = field(default_factory=time.monotonic)
    _reading: asyncio.Task[None] | None = None
    _reads: dict[str, asyncio.Task[None]] = field(default_factory=dict)
    _first: list[str] = field(default_factory=list)
    """Models that somebody waits for. The others pause meanwhile: a drive reads one at a time."""
    _table: asyncio.Task[None] | None = None
    _home: asyncio.Task[None] | None = None
    _ways: set[asyncio.Task[None]] = field(default_factory=set)
    _way_home: asyncio.Lock = field(default_factory=asyncio.Lock)
    _decided: asyncio.Event = field(default_factory=asyncio.Event)
    """It is settled who answers until the talker is here, or that nobody can."""
    _switching: bool = False
    _main: str = ""
    """The one that is to talk next. When the owner picks another, the way of the old one ends here."""
    _bringing: str = ""

    @property
    def home(self) -> str:
        return self.wish or self.talker

    @property
    def switching(self) -> bool:
        """The stand-in has left the graphics card, and the talker is not there yet: nobody can answer."""
        return self._switching

    # How long a model needs

    async def seconds(self, name: str, *, cold: bool = False) -> float:
        """How long it takes until this model can answer. `cold`: as after the PC was started."""
        if not cold and name in await self.models.loaded_on_gpu():
            return 0.0
        return await asyncio.to_thread(_seconds, self.files(name), cold)

    async def _talkers(self, but: str) -> list[str]:
        """Models that could talk instead, best first. A talker that cannot use tools would refuse every wish."""
        pc = await asyncio.to_thread(self.pc)
        loaded = await self.models.loaded_on_gpu()
        able = {
            n: f
            for n, f in (await self.models.know_all()).items()
            if n != but and f and f.known and f.talks and f.tools
            if n in loaded or f.fits(pc, WINDOW) == "card"
        }
        return best("chat", able, pc)

    async def _starter(self, main: str, *, cold: bool = False) -> str:
        """A model that can answer long before `main` can. Empty when there is none, or no need for one."""
        wait = await self.seconds(main, cold=cold)
        if wait <= PATIENCE_S:
            return ""
        times = {n: await self.seconds(n, cold=cold) for n in await self._talkers(main)}
        quick = [n for n, s in times.items() if s < wait / 2]
        # Among the quick ones the best talker that is not much later than the first.
        return next((n for n in quick if times[n] <= min(times[q] for q in quick) + 8), "")

    async def first_to_load(self, main: str) -> str:
        """What the start script loads while V.O.I.D. itself still starts."""
        return await self._starter(main, cold=True) or main

    # Who talks

    async def begin(self, main: str, *, alone: bool = False) -> None:
        """Somebody answers as soon as possible, and `main` as soon as it is here. `alone`: only `main` is wanted."""
        self._main = main
        async with self._way_home:
            if self._main == main:
                await self._begin(main, alone)

    def pick(self, name: str) -> None:
        """The owner picked a model in the chat; "" leaves it to V.O.I.D. It is brought while another one answers."""
        wish = "" if name == self.talker else name
        if wish == self.wish:
            return
        self.wish = wish
        self._main = self.home
        if self.resting():
            return
        self._set_out("bring-picked")

    async def back_from_work(self, model: str) -> None:
        """A picture or a video had the graphics card. `model` is the one that wrote down what to paint."""
        if self.last:
            await self.begin(self.home or model)
        else:
            # The owner picked this one: nobody else would be asked, and loading another first only takes longer.
            await self.begin(model, alone=True)

    async def _begin(self, main: str, alone: bool = False) -> None:
        self._decided.clear()
        try:
            if main in await self.models.loaded_on_gpu():
                return
            # While a game needs the card nobody is loaded only to bridge the wait.
            small = "" if alone or self.resting() else await self._starter(main)
            self.stand_in = small or self.stand_in
            self._decided.set()
            if small:
                log.info("%s answers until %s is here", small, main)
                if small not in await self.models.loaded_on_gpu() and main not in self._first:
                    await self.models.warm_up(small)
                self.answering = True
                try:
                    await self._read(main, "chat")
                except OSError as e:
                    log.info("%s was not read ahead: %s", main, type(e).__name__)
            if self.stand_in:
                # What did not fit into the memory comes from the drive while nobody can answer: then not so soon,
                # unless the owner asked for this very model.
                soon = main == self.wish or await self.seconds(main) <= PATIENCE_S
                await self.quiet(QUIET_S if soon else HOME_AFTER_S / 2, lambda: self._main != main)
            if self._main != main:
                return
            self._switching = True
            await self.models.back_to_chat(main)
        finally:
            self.stand_in, self.answering, self._switching = "", False, False
            self._decided.set()
        if main in await self.models.loaded_on_gpu():
            self._here(main)

    async def now(self, model: str) -> str:
        """Who answers now for `model`, which may still be on its way."""
        loaded = await self.models.loaded_on_gpu()
        if model == self.talker != self.home and model not in loaded and self.home in loaded:
            # Said aloud, while a picked model has the graphics card: that one answers this too.
            return self.home
        if model not in (self.talker, self.home) or self._switching or model in loaded:
            return model
        if model == self.wish and await self.seconds(model) <= PATIENCE_S:
            return model
        if self.stand_in:
            return self.stand_in
        here = next((n for n in await self._talkers(model) if n in loaded), "")
        if await self.seconds(model) <= PATIENCE_S:
            return model
        if not here:
            # Asked in the very first moment: whoever is about to stand in answers this too.
            if not self._way_home.locked():
                self.go_home()
            await self._decided.wait()
            return self.stand_in or model
        # The one that did the last piece of work goes on talking until the usual one is back.
        self.go_home()
        self.stand_in, self.answering = here, True
        return here

    def go_home(self) -> None:
        """Bring the talking model back in the background."""
        if self._home is None or self._home.done():
            self._set_out("bring-talker")

    def _set_out(self, name: str) -> None:
        self._decided.clear()
        self._home = asyncio.create_task(self._bring_home(self.home), name=name)
        self._ways.add(self._home)
        self._home.add_done_callback(self._ways.discard)

    async def _bring_home(self, main: str) -> None:
        try:
            await self.begin(main)
        except Exception:
            log.exception("%s was not brought", main)

    # The right one for the work

    async def choose(
        self,
        role: str,
        facts: Mapping[str, Facts | None],
        measured: Mapping[str, learned.Measured],
    ) -> str:
        """The model for this work: the best one, unless it is hardly better or far away. Empty: decide as usual.

        Only with what "Optimise" found out. A guess is no reason to let anybody wait.
        """
        marks = {n: w for n, m in measured.items() if (w := worth(role, m)) is not None}
        if self.stand_in and not self._as_good(role, marks):
            # It stands in for talking. A page or a document is worth the wait for the talker.
            return self.talker
        ranked = [n for n in best(role, facts, await asyncio.to_thread(self.pc), measured) if n in marks]
        loaded = await self.models.loaded_on_gpu()
        here = next((n for n in ranked if n in loaded), "")
        if not ranked or not here:
            return ranked[0] if ranked and await self.seconds(ranked[0]) <= PATIENCE_S else ""
        if marks[ranked[0]] - marks[here] < CLEARLY_BETTER:
            return here
        if await self.seconds(ranked[0]) <= PATIENCE_S:
            return ranked[0]
        self.bring(ranked[0], role)
        return here

    def _as_good(self, role: str, marks: Mapping[str, float]) -> bool:
        """The stand-in does this work as well as the talker: by what was measured, or by the list."""
        now, talker, order = self.stand_in, self.talker, BEST.get(role, ())
        if now in marks and talker in marks:
            return marks[now] > marks[talker] - CLEARLY_BETTER
        return now in order and (talker not in order or order.index(now) < order.index(talker))

    def bring(self, name: str, work: str) -> None:
        """Read it ahead in the background, so that the next wish of this kind finds it near."""
        if self._reading is not None and not self._reading.done():
            return
        self._bringing = name
        self._reading = asyncio.create_task(self._bring(name, work), name=f"bring-{name}")

    @contextmanager
    def first(self, name: str) -> Iterator[None]:
        """While this one is read or loaded the drive belongs to it. Two at once take many times longer."""
        self._first.append(name)
        try:
            yield
        finally:
            self._first.remove(name)

    async def near(self, name: str) -> None:
        """Before Ollama loads a model from a slow drive: bring it into the memory first.

        That takes no longer, tells how far it is, and Ollama gives up on a model that takes minutes to load.
        """
        if name in self.already:
            self.already.discard(name)
            return
        if await self.seconds(name) <= PATIENCE_S:
            return
        with self.first(name):
            try:
                await self._read(name, self.coming.work if self.coming and self.coming.model == name else "")
            except OSError as e:
                log.info("%s was not read ahead: %s", name, type(e).__name__)

    async def _from_the_file(
        self, name: str
    ) -> tuple[list[tuple[Path, int, int]], list[tuple[Path, int, int]]]:
        """What a loaded model looks into at every word and does not hold itself: the layers that are not on the
        graphics card (see `tune`), and its tables.
        """
        tables = await asyncio.to_thread(
            lambda: [(p, *part) for p in self.files(name) for part in left_there(p)]
        )
        facts, pc = (await self.models.know_all()).get(name), await asyncio.to_thread(self.pc)
        if facts is None or not (facts.resting or facts.heavy(pc, WINDOW)):
            return [], tables
        return await asyncio.to_thread(_beside_the_card, self.files(name), facts, pc), tables

    async def _bring(self, name: str, work: str) -> None:
        try:
            await self._read(name, work)
            if await self.seconds(name) <= PATIENCE_S:
                self._arrived()
            else:
                self.coming = None
        except OSError as e:
            log.info("%s was not read ahead: %s", name, type(e).__name__)
            self.coming = None

    async def _read(self, name: str, work: str) -> None:
        """Bring a model into the memory. Whoever wants the same one waits for the same reading."""
        going = self._reads.get(name)
        if going is None or going.done():
            going = self._reads[name] = asyncio.create_task(self._read_files(name, work), name=f"read-{name}")
        elif work and self.coming is not None and self.coming.model == name:
            self.coming.work = work
        await asyncio.shield(going)

    def _gives_way(self, name: str) -> bool:
        """Something else comes first, unless somebody waits for this model."""
        if name in self._first:
            return name != self._first[0]
        return bool(self._first) or self.resting() or self.drive_needed()

    def _wanted(self, name: str) -> bool:
        """False once the owner picked another model: then the rest of this one is not read any more."""
        return not self._main or name in (self._main, self._bringing, *self._first)

    async def _read_files(self, name: str, work: str) -> None:
        """Bring the files into Windows' file cache, as far as the memory has room for them."""
        parts = await asyncio.to_thread(_to_read, self.files(name))
        if not parts:
            return
        size = sum(end - start for _, start, end in parts)
        most = min(size, max(0, await asyncio.to_thread(free_memory) - SPARE_MEMORY))
        speed = await asyncio.to_thread(_speed_of, parts[0][0])
        rest = START_S + most / FROM_MEMORY + (size - most) / speed
        facts, pc = (await self.models.know_all()).get(name), await asyncio.to_thread(self.pc)
        if most < size and facts is not None and facts.heavy(pc, WINDOW):
            # What did not fit pushes out as much of the processor's part, which is then read again.
            rest += (size - most) / speed
        coming = self.coming = Coming(name, work, most, speed, rest)
        began, fresh, fresh_s, looked = time.monotonic(), 0, 0.0, -_LOOK_EVERY
        for path, start, end in parts:
            with await asyncio.to_thread(path.open, "rb", 0) as file:
                file.seek(start)
                while start < end and coming.done < most:
                    if coming.done - looked >= _LOOK_EVERY:
                        looked = coming.done
                        if name in await self.models.loaded_on_gpu():
                            return
                    while self._gives_way(name) and self._wanted(name):  # noqa: ASYNC110
                        await asyncio.sleep(0.5)
                    if not self._wanted(name):
                        log.info("%s is not wanted any more", name)
                        if self.coming is coming:
                            self.coming = None
                        return
                    at = time.monotonic()
                    got = len(await asyncio.to_thread(file.read, min(_PIECE, end - start)))
                    took = time.monotonic() - at
                    if not got:
                        break
                    start, coming.done = start + got, coming.done + got
                    if got / max(took, 1e-6) < FROM_MEMORY / 2:
                        fresh, fresh_s = fresh + got, fresh_s + took
                    if fresh_s > 2:
                        coming.speed = fresh / fresh_s
        log.info("%s read ahead: %.1f GB in %.0f s", name, coming.done / 1e9, time.monotonic() - began)
        self.coming, coming.loads_at = coming, time.monotonic() if name in self._first else 0.0
        await asyncio.to_thread(learned.saw_drive, volume(parts[0][0]), fresh, fresh_s)

    async def loaded(self, name: str) -> None:
        """Ollama has it on the graphics card. A model that looks into its file at every word is here when that part is
        in the memory as well: an answer that reads it from a turning disc, word by word, takes minutes.
        """
        table = self._table
        if table is not None and not table.done() and table.get_name() != f"table-{name}":
            table.cancel()
            table = None
        if table is None or table.done():
            table = self._table = asyncio.create_task(self.settle(name), name=f"table-{name}")
        parts = [part for some in await self._from_the_file(name) for part in some]
        from_slow = bool(parts) and await asyncio.to_thread(slow, parts[0][0])
        if from_slow:
            with self.first(name):
                await asyncio.wait({table})
        self._here(name)

    def _here(self, name: str) -> None:
        if self.coming is not None and self.coming.model == name and not self.coming.ready_at:
            self._arrived()

    async def settle(self, name: str) -> None:
        """A model with a table that stays on the drive looks into it at every word. From a turning disc that takes a
        hundred times longer than the word itself, so the table is kept in free memory as far as it goes in there.

        The same for the layers of a large model that did not go on the graphics card: they are used from the file.
        """
        try:
            layers, tables = await self._from_the_file(name)
            if not layers and not tables:
                return
            await asyncio.to_thread(give_memory_back)
            if not await asyncio.to_thread(slow, (layers or tables)[0][0]):
                return
            room, began = await asyncio.to_thread(free_memory) - LEFT_FREE, time.monotonic()
            rest = room - sum(end - start for _, start, end in layers)
            # The layers once more at the end: the table may have thrown out some of them. Mostly that is only a look.
            for parts, most in ((_last_first(layers), room), (tables, rest), (_last_first(layers), room)):
                if not await self._read_back(name, parts, most):
                    return
                if not tables:
                    break
            log.info("the table of %s is in memory after %.0f s", name, time.monotonic() - began)
        except OSError as e:
            log.info("the table of %s was not read: %s", name, type(e).__name__)

    async def _read_back(self, name: str, parts: Iterable[tuple[Path, int, int]], most: int) -> bool:
        """Read parts of a file, as far as there is room. False when nobody waits for this model any more."""
        for path, start, end in parts:
            with await asyncio.to_thread(path.open, "rb", 0) as file:
                file.seek(start)
                while start < end and most > 0:
                    if (start // _PIECE) % 64 == 0 and name not in await self.models.loaded_on_gpu():
                        return False
                    if not self._wanted(name):
                        return False
                    got = len(await asyncio.to_thread(file.read, min(_PIECE, end - start)))
                    if not got:
                        break
                    start, most = start + got, most - got
        return True

    def _arrived(self) -> None:
        if self.coming is not None:
            self.coming.done, self.coming.load_s = self.coming.total, 0.0
            self.coming.ready_at = time.monotonic()

    # Afterwards

    @property
    def news(self) -> Coming | None:
        """The model on its way, or the one that has just come."""
        now = self.coming
        return now if now and (not now.ready_at or time.monotonic() - now.ready_at < NEWS_S) else None

    def chose(self, model: str, by_owner: bool) -> None:
        self.last = "" if by_owner else model

    async def quiet(self, seconds: float, over: Callable[[], bool] = lambda: False) -> None:
        """Wait until nothing has been asked or said for a while. `over`: there is no reason to wait any more."""
        self._still = time.monotonic()
        while time.monotonic() - self._still < seconds and not over():
            await asyncio.sleep(min(0.5, seconds))
            if self.busy():
                self._still = time.monotonic()

    async def watch(self) -> None:
        """Bring the talking model back some time after other work."""
        while True:
            await self.quiet(HOME_AFTER_S)
            if self.last in ("", self.home) or self.stand_in or self.resting():
                continue
            loaded = await self.models.loaded_on_gpu()
            if not loaded or self.home in loaded or self.last not in loaded:
                continue
            log.info("back to %s", self.home)
            self.last = self.home
            await self.begin(self.home)

    async def stop(self) -> None:
        going = [t for t in (self._reading, self._table, *self._ways, *self._reads.values()) if t is not None]
        for task in going:
            task.cancel()
        await asyncio.gather(*going, return_exceptions=True)
        self.coming, self.stand_in, self.answering = None, "", False


# The drive


def _last_first(parts: Iterable[tuple[Path, int, int]]) -> Iterator[tuple[Path, int, int]]:
    """The same parts in blocks, the last one first. Windows throws out what was read first. Read from the front, each
    block that comes from the drive would throw out the next one that is still there, and all of it had to come again.
    """
    for path, start, end in parts:
        while end > start:
            block = max(start, end - _LOOK_EVERY)
            yield path, block, end
            end = block


def _beside_the_card(files: Iterable[Path], facts: Facts, pc: Pc) -> list[tuple[Path, int, int]]:
    """The part of a model that the processor works on: the words that it knows, and its first layers. The last layers
    go on the graphics card, and what makes words of their result counts as one of them.
    """
    on_card, sizes = facts.layers_on_card(pc, WINDOW), {p: p.stat().st_size for p in files if p.is_file()}
    if on_card < 0 or not sizes:
        return []
    file = max(sizes, key=lambda p: sizes[p])
    try:
        return [(file, *part) for part in gguf.first_layers(file, sizes[file], facts.layers + 1 - on_card)]
    except (OSError, gguf.NotGguf):
        # It does not say where they are. They mostly lie in their order.
        return [(file, 0, sizes[file] * (facts.layers + 1 - on_card) // (facts.layers + 1))]


def needed(path: Path) -> tuple[tuple[int, int], ...]:
    """The parts of a file that a model is loaded from: all of it, but not a table that stays on the drive."""
    size = path.stat().st_size
    try:
        return gguf.loaded_parts(path, size)
    except (OSError, gguf.NotGguf):
        return ((0, size),)


def left_there(path: Path) -> tuple[tuple[int, int], ...]:
    """The tables of a file that the engine leaves on the drive."""
    try:
        return gguf.tables_on_drive(path, path.stat().st_size)
    except (OSError, gguf.NotGguf):
        return ()


def _to_read(files: Iterable[Path]) -> list[tuple[Path, int, int]]:
    """What comes from the drive before a model can answer: what it is loaded from, then its table from a slow drive."""
    files = list(files)
    tables = [(p, *part) for p in files if slow(p) for part in left_there(p)]
    return [(p, *part) for p in files for part in needed(p)] + tables


def _seconds(files: Iterable[Path], cold: bool) -> float:
    total = 0.0
    for path in files:
        try:
            for _, start, end in _to_read([path]):
                near = 0.0 if cold else in_memory(path, start, end)
                total += (end - start) * (near / FROM_MEMORY + (1 - near) / _speed_of(path))
        except OSError:
            continue
    return total + START_S


def _speed_of(path: Path) -> float:
    return learned.drive_speed(volume(path)) or (SLOW_DRIVE if slow(path) else FAST_DRIVE)


def in_memory(path: Path, start: int, end: int) -> float:
    """How much of a part of a file Windows still has in memory, 0 to 1. A few small pieces of it are read: those that
    have to come from a slow drive take many times longer. A fast drive answers as quickly, and then it is no matter.
    """
    quick = 0
    with path.open("rb", 0) as file:
        for n in range(_PROBES):
            # Somewhere else each time: the pieces of the last look are in memory because of it.
            file.seek(start + int((end - start) * (n + random.random()) / _PROBES))  # noqa: S311
            began = time.perf_counter()
            file.read(_PROBE)
            quick += time.perf_counter() - began < _AT_ONCE_S
    return quick / _PROBES
