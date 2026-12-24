"""The agent runtime boundary. VOID owns conversations, runs and events; a runtime only produces model output."""

from __future__ import annotations

from collections.abc import AsyncIterator, Collection
from dataclasses import dataclass, field
from typing import Any, Protocol

from void.domain.models import ComponentHealth


@dataclass(frozen=True)
class Delta:
    text: str


@dataclass(frozen=True)
class Completed:
    text: str
    usage: dict[str, Any] | None = field(default=None)


@dataclass(frozen=True)
class ToolStarted:
    """A tool is about to run. `label` is a short line for the owner, such as "Searching the web"."""

    call_id: str
    tool: str
    label: str


@dataclass(frozen=True)
class ToolFinished:
    """What a tool actually did. `verified` is false when it failed or its result could not be confirmed."""

    call_id: str
    tool: str
    summary: str
    verified: bool
    detail: dict[str, Any] = field(default_factory=dict)


Chunk = Delta | Completed | ToolStarted | ToolFinished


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
    ) -> AsyncIterator[Chunk]:
        """Yield zero or more `Delta`s then exactly one `Completed`, or raise `RuntimeError_`."""
        ...

    async def aclose(self) -> None: ...
