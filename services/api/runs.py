"""Executes chat runs as background tasks and records every state change as an event."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.awake import awake_for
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
from void.pictures.wish import Wanted
from void.runtime.base import (
    AgentRuntime,
    Completed,
    Delta,
    RuntimeError_,
    RuntimeUnavailable,
    Stage,
    Thinking,
    ToolFinished,
    ToolStarted,
    move_on,
    reading,
    stood_still,
)
from void.runtime.coding import CodeContext
from void.runtime.prompting import compose, title_from

log = logging.getLogger("void.runs")

FLUSH_INTERVAL_S = 0.1
FLUSH_CHARS = 400
MAX_THOUGHT = 20_000
ACTOR_RUNTIME = "runtime"
ACTOR_VOID = "void"
SPOKEN_NOTE = (
    "\n\n(This was said aloud; your reply will be read in your Jarvis voice. Fix obvious speech slips silently "
    "(e.g. channel→chat). Do exactly what was asked using tools in this same chat — search, memory, projects, "
    "agents, workflows, files, apps — never only describe them or send the owner to a tab. Hold a full conversation: "
    "answer completely in crisp flowing spoken sentences — not a telegram, not one clipped line. Match the depth "
    "of the question (a comparison or research ask gets a proper briefing; a greeting stays brief). No lists, "
    "links, headings, markdown or symbols. Sound like JARVIS: composed British AI, precise, dry wit, address them "
    "as sir naturally, lead with the answer. Begin on the first word with substance. When they change topic, drop "
    "the previous one immediately. Research and lookups stay silent until you have the answer — then speak it.)"
)


_GUEST = (
    "{0} is talking to you now, not your owner: you know the voice. Speak to {0} by that name, politely, and do not "
    "save what {0} says as something about your owner, or tell them your owner's private things."
)


class ReplyVoice(Protocol):
    """Says a reply aloud while it is being written."""

    async def begin_reply(self) -> None: ...

    def feed_reply(self, text: str) -> None: ...

    def expect_answer(self) -> None: ...

    async def end_reply(self, *, completed: bool) -> None: ...

    @property
    def guest(self) -> str | None:
        """Who said the last turn, when it was somebody other than the owner."""
        ...


@dataclass(frozen=True)
class Said:
    """What the conversation layer made of a message before any model sees it."""

    reply: Completed | None = None
    """V.O.I.D.'s own answer. The model is not asked."""
    ask: str | None = None
    """The owner's request with the choice they just made, for the model to carry out."""
    keep: dict[str, Any] = field(default_factory=dict)
    """Stored with the model's answer, so an interrupted question can be taken up again."""
    make: dict[str, Any] | None = None
    """What was set for the picture or video that `ask` is about."""


_ANSWER = re.compile(
    r"^\W*(?:yes|yeah|yep|sure|ok(?:ay)?|go\s+ahead|no|nope|cancel|never\s*mind)"
    r"(?:\W+(?:please|sir|thanks?(?:\s+you)?|do\s+(?:it|that|so)))*\W*$",
    re.IGNORECASE,
)
"""An answer to V.O.I.D.'s question, also while "Picture" is on: nobody wants a picture of the word "yes"."""


class Conversationalist(Protocol):
    """Answers what needs no model: the questions behind a new task, "that will be all", which window to use."""

    async def hear(self, conversation_id: UUID, text: str, *, spoken: bool) -> Said | None: ...


class RunConflict(Exception):
    pass


class RunCapacity(Exception):
    pass


class ConversationGone(Exception):
    pass


class RunManager:
    def __init__(
        self,
        writer: EventWriter,
        runtime: AgentRuntime,
        *,
        max_concurrent: int,
        timeout_s: float,
        voice: ReplyVoice | None = None,
        talk: Conversationalist | None = None,
    ) -> None:
        self._voice = voice
        self.talk = talk
        self._spoken_run: UUID | None = None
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
        research_model: str | None = None,
        deep: bool = False,
        code: CodeContext | None = None,
        wanted: Wanted | None = None,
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
            # Spoken skips the long think pause; Deep still looks things up via research_model.
            is_deep = deep or bool(research_model)
            think = (reasoning or repeated or is_deep) and not spoken
            run = await repo.create_run(s, conversation.id, model, self._runtime.name)
            submitted = await repo.append_event(
                s,
                EventType.CONVERSATION_USER_SUBMITTED,
                actor=actor,
                conversation_id=conversation.id,
                run_id=run.id,
                correlation_id=run.id,
                # Store the owner's mode (not the silent think flag) so the chat label matches Deep/Quick.
                payload={
                    "text": text,
                    "model": model,
                    "reasoning": True if is_deep else reasoning,
                    "spoken": spoken,
                    "deep": is_deep,
                    **({"make": wanted.model_dump()} if wanted is not None else {}),
                    **({"guest": self._voice.guest} if spoken and self._voice and self._voice.guest else {}),
                },
            )
            state = await _state_event(s, run, RunStatus.QUEUED)
            return (run, conv, prompt, think), [submitted, state]

        run, conv, prompt, think = await self._writer.write(tx)
        task = asyncio.create_task(
            self._execute(
                run,
                conv.runtime_session_ref,
                prompt,
                think,
                spoken,
                text,
                research_model=research_model,
                code=code,
                wanted=wanted,
            ),
            name=f"run-{run.id}",
        )
        self._tasks[run.id] = task
        awake_for(task, "answering")
        task.add_done_callback(lambda t: self._on_done(run, t))
        return run, conv

    def _on_done(self, run: Run, task: asyncio.Task[None]) -> None:
        self._tasks.pop(run.id, None)
        if task.cancelled():
            # A task cancelled before its first step never ran its handlers; the guard makes this a no-op otherwise.
            fin = asyncio.create_task(self._transition(run, RunStatus.CANCELLED))
            self._finalizers.add(fin)
            fin.add_done_callback(self._finalizers.discard)

    async def cancel_spoken(self) -> None:
        """The owner interrupted: end the reply being spoken, and wait until the chat is free again."""
        task = self._tasks.get(self._spoken_run) if self._spoken_run else None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await asyncio.gather(*list(self._finalizers), return_exceptions=True)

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

    async def _execute(
        self,
        run: Run,
        session_ref: str,
        prompt: str,
        reasoning: bool,
        spoken: bool,
        said: str,
        research_model: str | None = None,
        code: CodeContext | None = None,
        wanted: Wanted | None = None,
    ) -> None:
        voice = self._voice if spoken else None
        if voice is None:
            await self._generate(
                run, session_ref, prompt, reasoning, None, said, research_model, code, wanted
            )
            return
        self._spoken_run = run.id
        completed = False
        await voice.begin_reply()
        try:
            completed = await self._generate(
                run, session_ref, prompt, reasoning, voice, said, research_model, code, wanted
            )
        finally:
            if self._spoken_run == run.id:
                self._spoken_run = None
            await voice.end_reply(completed=completed)

    async def _generate(
        self,
        run: Run,
        session_ref: str,
        prompt: str,
        reasoning: bool,
        voice: ReplyVoice | None,
        said: str,
        research_model: str | None = None,
        code: CodeContext | None = None,
        wanted: Wanted | None = None,
    ) -> bool:
        """Runs the model to the end. True when the reply completed."""
        buffer: list[str] = []
        buffered = EventType.MODEL_STREAM_DELTA
        thoughts: list[str] = []
        thinking_since = 0.0
        last_flush = time.monotonic()

        async def flush() -> None:
            nonlocal last_flush
            last_flush = time.monotonic()
            if not buffer:
                return
            chunk = "".join(buffer)
            buffer.clear()
            await self._event(run, buffered, {"delta": chunk})

        async def take(kind: EventType, text: str) -> None:
            """Output goes out in small pieces, a piece holding reasoning or answer but never both."""
            nonlocal buffered
            if kind is not buffered:
                await flush()
                buffered = kind
            buffer.append(text)
            if time.monotonic() - last_flush >= FLUSH_INTERVAL_S or sum(map(len, buffer)) >= FLUSH_CHARS:
                await flush()

        async def end_thought() -> None:
            """Keep one finished event for a stretch of reasoning. The pieces are left out of the history."""
            if not thoughts:
                return
            await flush()
            text = "".join(thoughts).strip()
            thoughts.clear()
            if text:
                seconds = round(time.monotonic() - thinking_since, 1)
                await self._event(
                    run, EventType.MODEL_THINKING, {"text": text[:MAX_THOUGHT], "seconds": seconds}
                )

        limit = asyncio.timeout(self._timeout)
        try:
            await self._transition(run, RunStatus.RUNNING)
            async with limit:
                heard = (
                    None
                    if self.talk is None or (wanted is not None and not _ANSWER.match(said))
                    else await self.talk.hear(run.conversation_id, said, spoken=voice is not None)
                )
                if heard is not None and heard.reply is not None:
                    if voice is not None:
                        voice.feed_reply(heard.reply.text)
                        if heard.reply.extra.get("dialogue"):
                            voice.expect_answer()
                    await take(EventType.MODEL_STREAM_DELTA, heard.reply.text)
                    await flush()
                    await self._complete(run, heard.reply)
                    return True
                if heard is not None and heard.ask:
                    prompt, said = prompt.replace(said, heard.ask, 1), heard.ask
                    wanted = Wanted.model_validate(heard.make) if heard.make else None
                keep = heard.keep if heard is not None else {}
                stream = self._runtime.stream(
                    session_ref=session_ref,
                    model=run.model,
                    text=prompt,
                    reasoning=reasoning,
                    owner_text=said,
                    spoken=voice is not None,
                    research_model=research_model,
                    code=code,
                    wanted=wanted,
                    extra_instruction=None
                    if voice is None or voice.guest is None
                    else _GUEST.format(voice.guest),
                )
                async with reading(stream) as chunks:
                    async for chunk in chunks:
                        if isinstance(chunk, Thinking):
                            if not thoughts:
                                thinking_since = time.monotonic()
                            thoughts.append(chunk.text)
                            await take(EventType.MODEL_THINKING_DELTA, chunk.text)
                            continue
                        await end_thought()
                        if isinstance(chunk, Delta):
                            if voice is not None:
                                voice.feed_reply(chunk.text)
                            await take(EventType.MODEL_STREAM_DELTA, chunk.text)
                        elif isinstance(chunk, Stage):
                            move_on(limit, self._timeout)
                            await flush()
                            await self._event(run, EventType.RUN_STAGE, {"label": chunk.label})
                        elif isinstance(chunk, ToolStarted | ToolFinished):
                            # Do not speak during lookups — TTS mid-research was cancelled by false barge-in
                            # ("Reading a page: stopped"). The worker log covers progress; speech starts on the answer.
                            await flush()
                            await self._tool_event(run, chunk)
                        elif isinstance(chunk, Completed):
                            if voice is not None and chunk.extra.get("dialogue"):
                                voice.expect_answer()
                            await flush()
                            await self._complete(run, replace(chunk, extra=keep | chunk.extra))
                            return True
            raise RuntimeError_("runtime finished without a completion")
        except asyncio.CancelledError:
            await asyncio.shield(self._finish_after_cancel(run, flush))
            raise
        except TimeoutError:
            await flush()
            # concurrent.futures.TimeoutError is TimeoutError too. Only the run deadline uses this message.
            if limit.expired():
                await self._transition(run, RunStatus.FAILED, error=stood_still(self._timeout))
            else:
                log.exception("run %s hit a timeout that was not the run deadline", run.id)
                await self._transition(
                    run, RunStatus.FAILED, error="a step timed out before the reply finished"
                )
        except RuntimeUnavailable as e:
            await flush()
            await self._transition(run, RunStatus.FAILED, error=str(e), degraded=True)
        except RuntimeError_ as e:
            await flush()
            await self._transition(run, RunStatus.FAILED, error=str(e))
        except Exception:
            log.exception("run %s crashed", run.id)
            await self._transition(run, RunStatus.FAILED, error="internal error")
        return False

    async def _event(self, run: Run, kind: EventType, payload: dict[str, Any]) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            e = await repo.append_event(
                s,
                kind,
                actor=ACTOR_RUNTIME,
                conversation_id=run.conversation_id,
                run_id=run.id,
                correlation_id=run.id,
                payload=payload,
            )
            return None, [e]

        await self._writer.write(tx)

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
                if chunk.target:
                    payload["target"] = chunk.target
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
                payload={"text": done.text, "usage": done.usage} | done.extra,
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
