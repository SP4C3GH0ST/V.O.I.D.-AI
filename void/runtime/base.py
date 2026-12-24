"""The agent runtime boundary. VOID owns conversations, runs and events; a runtime only produces model output."""

from __future__ import annotations

from collections.abc import AsyncIterator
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


Chunk = Delta | Completed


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
        self, *, session_ref: str, model: str, text: str, reasoning: bool = True
    ) -> AsyncIterator[Chunk]:
        """Yield zero or more `Delta`s then exactly one `Completed`, or raise `RuntimeError_`."""
        ...

    async def aclose(self) -> None: ...
