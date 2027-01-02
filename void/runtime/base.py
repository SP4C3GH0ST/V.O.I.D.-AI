"""The agent runtime boundary. VOID owns conversations, runs and events; a runtime only produces model output."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Collection
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

from void.domain.models import ComponentHealth
from void.pictures.wish import Wanted
from void.runtime.coding import CodeContext


@dataclass(frozen=True)
class Delta:
    text: str


@dataclass(frozen=True)
class Completed:
    text: str
    usage: dict[str, Any] | None = field(default=None)
    extra: dict[str, Any] = field(default_factory=dict)
    """Stored beside the text: a question's state and quick answers."""


@dataclass(frozen=True)
class ToolStarted:
    """A tool is about to run. `label` is a short line for the owner, such as "Searching the web"."""

    call_id: str
    tool: str
    label: str
    target: str = ""
    """What it works on: the search words, the file name, the app."""


@dataclass(frozen=True)
class ToolFinished:
    """What a tool actually did. `verified` is false when it failed or its result could not be confirmed."""

    call_id: str
    tool: str
    summary: str
    verified: bool
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Thinking:
    """A piece of the model's reasoning before it answers. Shown folded in chat, never spoken."""

    text: str


@dataclass(frozen=True)
class Stage:
    """What is going on while there is no output, such as planning or checking the result."""

    label: str


Chunk = Delta | Completed | ToolStarted | ToolFinished | Thinking | Stage


class RuntimeError_(Exception):
    """A run failed. Messages are safe to show and store: they never contain credentials or prompts."""


class RuntimeUnavailable(RuntimeError_):
    """The runtime could not be reached or is not ready; VOID reports itself degraded."""


class ModelNotAllowed(RuntimeError_):
    """The requested model is outside the privacy-mode allowlist."""


class AgentRuntime(Protocol):
    name: str
    is_fixture: bool

    async def health(self) -> ComponentHealth: ...

    def stream(
        self,
        *,
        session_ref: str,
        model: str,
        text: str,
        reasoning: bool = True,
        allowed_tools: Collection[str] | None = None,
        extra_instruction: str | None = None,
        max_steps: int | None = None,
        owner_text: str | None = None,
        spoken: bool = False,
        research_model: str | None = None,
        code: CodeContext | None = None,
        wanted: Wanted | None = None,
    ) -> AsyncIterator[Chunk]:
        """Yield zero or more `Delta`s then exactly one `Completed`, or raise `RuntimeError_`."""
        ...

    async def aclose(self) -> None: ...


def move_on(limit: asyncio.Timeout, seconds: float) -> None:
    """The work has reached its next step, so its time starts again. Only work that stands still is cut off.

    How long a video, a long report or the download of a model takes depends on the PC.
    """
    if not limit.expired():
        limit.reschedule(asyncio.get_running_loop().time() + seconds)


def stood_still(seconds: float) -> str:
    waited = f"{seconds / 60:.0f} minutes" if seconds >= 120 else f"{seconds:.0f} s"
    return f"nothing new for {waited}, so it was stopped"


@asynccontextmanager
async def reading[T](stream: AsyncIterator[T]) -> AsyncIterator[AsyncIterator[T]]:
    """Read a reply, and close it at once when the reading stops early.

    Left to itself, the connection of a cut reply stays open until Python tidies up, a minute or more later, and the
    model goes on writing for nobody meanwhile.
    """
    try:
        yield stream
    finally:
        close = getattr(stream, "aclose", None)
        if close is not None:
            await close()
