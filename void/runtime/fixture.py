"""Deterministic fixture runtime for tests and offline UI work. Never calls a model; always labelled as such."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from void.domain.models import ComponentHealth
from void.runtime.base import Chunk, Completed, Delta, ModelNotAllowed
from void.runtime.prompting import STYLE

FIXTURE_PREFIX = "[FIXTURE] "


class FixtureRuntime:
    name = "fixture"
    is_fixture = True

    def __init__(self, allowed_models: tuple[str, ...], delay_s: float = 0.02) -> None:
        self._allowed = allowed_models
        self._delay = delay_s

    async def health(self) -> ComponentHealth:
        return ComponentHealth(name="runtime", status="ok", detail="fixture runtime: no model is called")

    async def stream(
        self,
        *,
        session_ref: str,
        model: str,
        text: str,
        reasoning: bool = True,
        allowed_tools: Any = None,
        extra_instruction: str | None = None,
        max_steps: int | None = None,
        owner_text: str | None = None,
        spoken: bool = False,
        research_model: str | None = None,
    ) -> AsyncIterator[Chunk]:
        if model != "auto" and model not in self._allowed:
            raise ModelNotAllowed(f"model {model!r} is not allowed in local_only mode")
        reply = f"{FIXTURE_PREFIX}echo: {text.split(STYLE)[0].rstrip()}"
        parts = reply.split(" ")
        out: list[str] = []
        for i, word in enumerate(parts):
            piece = word if i == 0 else " " + word
            out.append(piece)
            await asyncio.sleep(self._delay)
            yield Delta(piece)
        yield Completed("".join(out), usage={"fixture": True})

    async def aclose(self) -> None:
        return None
