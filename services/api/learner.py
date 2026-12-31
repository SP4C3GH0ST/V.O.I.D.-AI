"""V.O.I.D. learns from its conversations by itself.

While nothing else is going on it goes through what the owner said since it last looked, and keeps what will still
matter later: preferences, people, routines, corrections. Everything stays in the owner's own memory on this PC, is
shown on the Memory page as "learned", and can be changed or deleted there. A switch in Settings turns it off.

It never loads a model for this and gives way the moment the owner wants something.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from void.domain.models import utcnow
from void.persistence import memory_repo, repo
from void.runtime import learning
from void.runtime.ops import LEARNED, PRINCIPAL, fitting

log = logging.getLogger("void.learner")

EVERY_S = 12.0
QUIET_S = 40.0
"""How long nothing was said before it looks: a conversation is understood better once it has come to rest."""
AT_A_TIME = 40
MAX_CHARS = 6_000
KNOWN_CHARS = 3_000
MOST_A_DAY = 20
"""More than this in a day is not learning but noise."""


class Fills(Protocol):
    async def fill(self, model: str, prompt: str, form: dict[str, Any], most: int = 400) -> str: ...

    async def loaded_on_gpu(self) -> set[str]: ...


class Keeps(Protocol):
    def remember(
        self,
        content: str,
        *,
        kind: str = "fact",
        folder: str = "",
        source: str = "chat",
        replaces: Any = None,
    ) -> str: ...


class Learner:
    def __init__(
        self,
        sm: async_sessionmaker[AsyncSession],
        runtime: Fills,
        ops: Keeps,
        *,
        model: str,
        data_dir: Path,
        allowed: Callable[[], bool],
        busy: Callable[[], bool],
    ) -> None:
        self._sm = sm
        self._runtime = runtime
        self._ops = ops
        self._model = model
        self._path = data_dir / "learned.json"
        self._allowed = allowed
        self._busy = busy
        self._task: asyncio.Task[None] | None = None
        self._day: list[float] = []
        self.quiet_s = QUIET_S

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="learner")

    async def shutdown(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(EVERY_S)
            try:
                await self.look()
            except Exception:
                log.exception("could not learn from the conversation")

    def _seen(self) -> int | None:
        try:
            return int(json.loads(self._path.read_text(encoding="utf-8"))["seq"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _mark(self, seq: int) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps({"seq": seq}), encoding="utf-8")

    async def look(self) -> list[str]:
        """Go through what is new, if this is a good moment. Returns what was kept."""
        since = await asyncio.to_thread(self._seen)
        if since is None or not self._allowed():
            # What was said before it was allowed to learn stays out of it.
            async with self._sm() as s:
                latest = await repo.latest_seq(s)
            if latest != since:
                await asyncio.to_thread(self._mark, latest)
            return []
        if self._busy():
            return []
        async with self._sm() as s:
            new = await repo.said_since(s, since, limit=AT_A_TIME)
        if not new or (utcnow() - new[-1].at).total_seconds() < self.quiet_s:
            return []
        talk: list[learning.Turn] = []
        used, at = 0, since
        for line in new:
            if talk and used + len(line.text) > MAX_CHARS:
                break
            at = line.seq
            if line.guest or (len(line.text) > learning.MAX_MESSAGE and not line.mine):
                continue
            talk.append(learning.Turn(line.text, mine=line.mine))
            used += len(line.text)
        messages = [t.said for t in talk if not t.mine and len(t.said.split()) >= 4]
        now = time.monotonic()
        self._day = [t for t in self._day if now - t < 86_400]
        if not messages or len(self._day) >= MOST_A_DAY:
            await asyncio.to_thread(self._mark, at)
            return []
        if self._model.removeprefix("ollama/") not in await self._runtime.loaded_on_gpu():
            return []
        async with self._sm() as s:
            items = await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=500)
        known = fitting(items, " ".join(messages), KNOWN_CHARS)
        raw = await self._unless_busy(
            self._runtime.fill(
                self._model,
                learning.learn_prompt(talk, [m.content for m in known]),
                learning.LESSON_FORM,
                500,
            )
        )
        if raw is None:
            # The owner wants something. The same messages come up again at the next quiet moment.
            return []
        kept: list[str] = []
        for lesson in learning.read_lessons(raw, messages):
            old = known[lesson.replaces - 1] if 0 < lesson.replaces <= len(known) else None
            # What the owner had saved themselves is theirs to change.
            replaces = old.id if old is not None and old.source == LEARNED else None
            said = await asyncio.to_thread(
                self._ops.remember,
                lesson.text,
                kind=lesson.kind,
                folder=lesson.folder,
                source=LEARNED,
                replaces=replaces,
            )
            if said.startswith("Remembered"):
                kept.append(lesson.text)
                self._day.append(now)
        await asyncio.to_thread(self._mark, at)
        if kept:
            log.info("learned %d thing(s) from the conversation", len(kept))
        return kept

    async def _unless_busy(self, work: Awaitable[str]) -> str | None:
        """The model's answer, or None when the owner needs the model first."""
        task = asyncio.ensure_future(work)
        try:
            while not task.done():
                if self._busy() or not self._allowed():
                    return None
                await asyncio.wait({task}, timeout=0.1)
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
