"""Executes chat runs as background tasks and records every state change as an event."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.domain.models import (
    AuditRecord,
    Conversation,
    Event,
    EventType,
    PolicyDecisionKind,
    Run,
    RunStatus,
)
from void.persistence import repo
from void.runtime.base import (
    AgentRuntime,
    Completed,
    Delta,
    RuntimeError_,
    RuntimeUnavailable,
    ToolFinished,
    ToolStarted,
)
from void.runtime.prompting import compose, title_from

log = logging.getLogger("void.runs")

FLUSH_INTERVAL_S = 0.1
FLUSH_CHARS = 400
ACTOR_RUNTIME = "runtime"
ACTOR_VOID = "void"
SPOKEN_NOTE = (
    "\n\n(This was said aloud and your reply will be read out. Do the task fully, then reply in one to three "
    "short, natural sentences: no lists, links, headings or symbols.)"
)


class RunConflict(Exception):
    pass


class RunCapacity(Exception):
    pass


class ConversationGone(Exception):
    pass


class RunManager:
    def __init__(
        self, writer: EventWriter, runtime: AgentRuntime, *, max_concurrent: int, timeout_s: float
    ) -> None:
        self._writer = writer
        self._runtime = runtime
        self._max = max_concurrent
        self._timeout = timeout_s
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._finalizers: set[asyncio.Task[None]] = set()

    @property
    def active(self) -> int:
        return len(self._tasks)

    async def submit(
        self,
        conversation: Conversation,
        actor: str,
        text: str,
        model: str,
        *,
        reasoning: bool = True,
        spoken: bool = False,
    ) -> tuple[Run, Conversation]:
        if len(self._tasks) >= self._max:
            raise RunCapacity

        async def tx(s: AsyncSession) -> tuple[tuple[Run, Conversation, str, bool], list[Event]]:
            # The row lock also serialises this against deletion of the conversation.
            conv = await repo.touch_conversation(s, conversation.id, title_from(text))
            if conv is None:
                raise ConversationGone
            if await repo.active_run_for_conversation(s, conversation.id) is not None:
                raise RunConflict
            prompt, repeated = compose(text, await repo.user_messages(s, conversation.id))
            if spoken:
                prompt += SPOKEN_NOTE
            # Without reasoning qwen3 often copies its earlier reply word for word, so a repeat always reasons.
            reasons = reasoning or repeated
            run = await repo.create_run(s, conversation.id, model, self._runtime.name)
            submitted = await repo.append_event(
                s,
                EventType.CONVERSATION_USER_SUBMITTED,
                actor=actor,
                conversation_id=conversation.id,
                run_id=run.id,
                correlation_id=run.id,
                payload={"text": text, "model": model, "reasoning": reasons},
            )
            state = await _state_event(s, run, RunStatus.QUEUED)
            return (run, conv, prompt, reasons), [submitted, state]

        run, conv, prompt, reasons = await self._writer.write(tx)
        task = asyncio.create_task(
            self._execute(run, conv.runtime_session_ref, prompt, reasons), name=f"run-{run.id}"
        )
        self._tasks[run.id] = task
        task.add_done_callback(lambda t: self._on_done(run, t))
        return run, conv

    def _on_done(self, run: Run, task: asyncio.Task[None]) -> None:
        self._tasks.pop(run.id, None)
        if task.cancelled():
            # A task cancelled before its first step never ran its handlers; the guard makes this a no-op otherwise.
            fin = asyncio.create_task(self._transition(run, RunStatus.CANCELLED))
            self._finalizers.add(fin)
            fin.add_done_callback(self._finalizers.discard)

    def cancel(self, run_id: UUID) -> bool:
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def stop_all(self, actor: str) -> list[UUID]:
        """Cancel every executing run, wait for their final events, then record one `system.stopped` event."""
        tasks = dict(self._tasks)
        for t in tasks.values():
            t.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)
        await asyncio.gather(*list(self._finalizers), return_exceptions=True)
        stopped = list(tasks)

        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            e = await repo.append_event(
                s,
                EventType.SYSTEM_STOPPED,
                actor=actor,
                payload={"cancelled_runs": [str(r) for r in stopped]},
            )
            return None, [e]

        await self._writer.write(tx)
        return stopped

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*list(self._finalizers), return_exceptions=True)

    async def _execute(self, run: Run, session_ref: str, prompt: str, reasoning: bool) -> None:
        buffer: list[str] = []
        last_flush = time.monotonic()

        async def flush() -> None:
            nonlocal last_flush
            last_flush = time.monotonic()
            if not buffer:
                return
            chunk = "".join(buffer)
            buffer.clear()

            async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
                e = await repo.append_event(
                    s,
                    EventType.MODEL_STREAM_DELTA,
                    actor=ACTOR_RUNTIME,
                    conversation_id=run.conversation_id,
                    run_id=run.id,
                    correlation_id=run.id,
                    payload={"delta": chunk},
                )
                return None, [e]

            await self._writer.write(tx)

        try:
            await self._transition(run, RunStatus.RUNNING)
            async with asyncio.timeout(self._timeout):
                stream = self._runtime.stream(
                    session_ref=session_ref, model=run.model, text=prompt, reasoning=reasoning
                )
                async for chunk in stream:
                    if isinstance(chunk, Delta):
                        buffer.append(chunk.text)
                        if (
                            time.monotonic() - last_flush >= FLUSH_INTERVAL_S
                            or sum(map(len, buffer)) >= FLUSH_CHARS
                        ):
                            await flush()
                    elif isinstance(chunk, ToolStarted | ToolFinished):
                        await flush()
                        await self._tool_event(run, chunk)
                    elif isinstance(chunk, Completed):
                        await flush()
                        await self._complete(run, chunk)
                        return
            raise RuntimeError_("runtime finished without a completion")
        except asyncio.CancelledError:
            await asyncio.shield(self._finish_after_cancel(run, flush))
            raise
        except TimeoutError:
            await flush()
            await self._transition(run, RunStatus.FAILED, error=f"run exceeded {self._timeout:.0f}s")
        except RuntimeUnavailable as e:
            await flush()
            await self._transition(run, RunStatus.FAILED, error=str(e), degraded=True)
        except RuntimeError_ as e:
            await flush()
            await self._transition(run, RunStatus.FAILED, error=str(e))
        except Exception:
            log.exception("run %s crashed", run.id)
            await self._transition(run, RunStatus.FAILED, error="internal error")

    async def _finish_after_cancel(self, run: Run, flush: Any) -> None:
        try:
            await flush()
        finally:
            await self._transition(run, RunStatus.CANCELLED)

    async def _tool_event(self, run: Run, chunk: ToolStarted | ToolFinished) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            payload: dict[str, Any] = {"call_id": chunk.call_id, "tool": chunk.tool}
            if isinstance(chunk, ToolStarted):
                kind = EventType.TOOL_STARTED
                payload["label"] = chunk.label
            else:
                kind = EventType.TOOL_EXECUTED
                payload |= {"verified": chunk.verified, "summary": chunk.summary, "detail": chunk.detail}
                # The summary can hold file names and search text, so the audit keeps only the outcome.
                await repo.write_audit(
                    s,
                    AuditRecord(
                        actor=ACTOR_RUNTIME,
                        action="tool.execute",
                        scope=f"tool:{chunk.tool}",
                        policy_decision=PolicyDecisionKind.ALLOW,
                        result="ok" if chunk.verified else "error",
                        redacted_summary=f"requested in chat, run {run.id}",
                    ),
                )
            event = await repo.append_event(
                s,
                kind,
                actor=ACTOR_RUNTIME,
                conversation_id=run.conversation_id,
                run_id=run.id,
                correlation_id=run.id,
                payload=payload,
            )
            return None, [event]

        await self._writer.write(tx)

    async def _complete(self, run: Run, done: Completed) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            if not await repo.set_run_status(s, run.id, RunStatus.SUCCEEDED, usage=done.usage):
                return None, []
            completed = await repo.append_event(
                s,
                EventType.MODEL_STREAM_COMPLETED,
                actor=ACTOR_RUNTIME,
                conversation_id=run.conversation_id,
                run_id=run.id,
                correlation_id=run.id,
                payload={"text": done.text, "usage": done.usage},
            )
            return None, [completed, await _state_event(s, run, RunStatus.SUCCEEDED)]

        await self._writer.write(tx)

    async def _transition(
        self, run: Run, status: RunStatus, *, error: str | None = None, degraded: bool = False
    ) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            if not await repo.set_run_status(s, run.id, status, error=error):
                return None, []
            events = [await _state_event(s, run, status, error)]
            if degraded:
                events.append(
                    await repo.append_event(
                        s,
                        EventType.SYSTEM_DEGRADED,
                        actor=ACTOR_VOID,
                        conversation_id=run.conversation_id,
                        run_id=run.id,
                        correlation_id=run.id,
                        payload={"component": "runtime", "detail": error},
                    )
                )
            return None, events

        await self._writer.write(tx)


async def _state_event(s: AsyncSession, run: Run, status: RunStatus, error: str | None = None) -> Event:
    payload: dict[str, Any] = {"status": status.value}
    if error:
        payload["error"] = error
    return await repo.append_event(
        s,
        EventType.RUN_STATE_CHANGED,
        actor=ACTOR_VOID,
        conversation_id=run.conversation_id,
        run_id=run.id,
        correlation_id=run.id,
        payload=payload,
    )
