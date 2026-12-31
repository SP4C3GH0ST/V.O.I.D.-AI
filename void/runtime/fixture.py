"""Deterministic fixture runtime for tests and offline UI work. Never calls a model; always labelled as such."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from void.domain.models import ComponentHealth
from void.pictures.wish import Wanted
from void.runtime.base import (
    Chunk,
    Completed,
    Delta,
    ModelNotAllowed,
    Stage,
    Thinking,
    ToolFinished,
    ToolStarted,
)
from void.runtime.coding import CodeContext
from void.runtime.prompting import STYLE

FIXTURE_PREFIX = "[FIXTURE] "
SHOW_STEPS = "show the steps"
SHOW_PICTURE = "show a picture"
SHOW_VIDEO = "show a video"
_SOURCES = [
    {"title": f"Made-up source {n}", "url": f"https://{host}.example/page"}
    for n, host in enumerate(("panels", "energy", "grid", "roof", "sun", "battery"), start=1)
]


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
        code: CodeContext | None = None,
        wanted: Wanted | None = None,
    ) -> AsyncIterator[Chunk]:
        if model != "auto" and model not in self._allowed:
            raise ModelNotAllowed(f"model {model!r} is not allowed in local_only mode")
        if (owner_text or text).lower().startswith(SHOW_STEPS):
            async for chunk in self._steps():
                yield chunk
            return
        if (owner_text or text).lower().startswith(SHOW_PICTURE) or (wanted and wanted.kind == "picture"):
            async for chunk in self._picture():
                yield chunk
            return
        if (owner_text or text).lower().startswith(SHOW_VIDEO) or wanted:
            async for chunk in self._video():
                yield chunk
            return
        reply = f"{FIXTURE_PREFIX}echo: {text.split(STYLE)[0].rstrip()}"
        if code and code.path:
            reply += f"\n\nOpen in the editor: {code.path}"
        parts = reply.split(" ")
        out: list[str] = []
        for i, word in enumerate(parts):
            piece = word if i == 0 else " " + word
            out.append(piece)
            await asyncio.sleep(self._delay)
            yield Delta(piece)
        yield Completed("".join(out), usage={"fixture": True})

    async def _picture(self) -> AsyncIterator[Chunk]:
        """A finished picture. The test puts the file itself into the workspace."""
        yield ToolStarted("p1", "make_picture", "Painting the picture", "Green hill.png")
        for step in range(1, 5):
            yield Stage(f"Painting, step {step} of 4")
            await asyncio.sleep(self._delay * 25)
        file = {
            "name": "Green hill.png",
            "path": "images/Green hill.png",
            "location": "images/Green hill.png",
        }
        detail = {"file": file, "picture": True, "output": "A green hill under a wide sky"}
        yield ToolFinished("p1", "make_picture", "Green hill.png: 960 by 640 pixels, 2 s", True, detail)
        reply = f"{FIXTURE_PREFIX}Here is **Green hill**, 960 by 640 pixels."
        yield Delta(reply)
        yield Completed(reply, usage={"fixture": True}, extra={"options": ["Another one", "Make it wider"]})

    async def _video(self) -> AsyncIterator[Chunk]:
        """A finished video. The test puts the file itself into the workspace."""
        yield ToolStarted("v1", "make_video", "Filming with MiniMax H3", "Slow waves.mp4")
        for step in range(1, 5):
            yield Stage(f"Filming, step {step} of 4")
            await asyncio.sleep(self._delay * 25)
        path = "videos/Slow waves.mp4"
        file = {"name": "Slow waves.mp4", "path": path, "location": path}
        detail = {"file": file, "video": True, "output": "Waves roll onto a dark beach"}
        yield ToolFinished("v1", "make_video", "Slow waves.mp4: 320 by 192 pixels, 2 seconds", True, detail)
        reply = f"{FIXTURE_PREFIX}Here is **Slow waves**, 2 seconds with sound, 320 by 192 pixels."
        yield Delta(reply)
        yield Completed(reply, usage={"fixture": True}, extra={"options": ["Another one", "Make it slower"]})

    async def _steps(self) -> AsyncIterator[Chunk]:
        """A made-up piece of work with everything a reply can show: stages, reasoning, tools, sources, a question."""
        pause = self._delay * 25
        yield Stage("Working out what this needs")
        await asyncio.sleep(pause)
        for word in "The owner wants an overview. I look it up first, then write it down.".split(" "):
            await asyncio.sleep(self._delay)
            yield Thinking(word + " ")
        yield ToolStarted("s1", "web_search", "Searching the web", "how solar panels work")
        await asyncio.sleep(pause)
        yield ToolFinished(
            "s1",
            "web_search",
            "Found 6 results",
            True,
            {"sources": _SOURCES, "output": "1. Made-up source 1\n2. Made-up source 2"},
        )
        yield Delta("I read the best one.")
        yield ToolStarted("s2", "read_page", "Reading a page", "panels.example/page")
        await asyncio.sleep(pause)
        yield ToolFinished("s2", "read_page", "The page did not answer", False)
        yield ToolStarted("s3", "run_python", "Running code", "print(6 * 7)")
        await asyncio.sleep(pause)
        yield ToolFinished("s3", "run_python", "Finished", True, {"output": "42"})
        reply = (
            f"{FIXTURE_PREFIX}Light frees electrons in the cells, and the panel turns that into current.\n\n"
            "**What matters**\n\n- The angle to the sun\n- The temperature of the cells\n- Shade, even a little\n\n"
            "An inverter then makes it usable at home. Shall I write that down?"
        )
        for i, word in enumerate(reply.split(" ")):
            await asyncio.sleep(self._delay)
            yield Delta(word if i == 0 else " " + word)
        yield Completed(
            reply, usage={"fixture": True}, extra={"options": ["Yes, as a note", "No, thank you"]}
        )

    async def aclose(self) -> None:
        return None
