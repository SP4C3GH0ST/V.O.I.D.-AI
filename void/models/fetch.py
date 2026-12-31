"""Fetching a language model through Ollama, which checks every file of it. One at a time, and only when asked."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from void.awake import awake_for
from void.models.pc import free
from void.personal.models import candidates, folder_for

log = logging.getLogger("void.models")

SPARE = 2 * 1024**3
"""Left free on the drive."""
QUIET_S = 120.0
"""Ollama says nothing for this long only when it hangs."""
# "qwen3:14b", "someone/model:tag", or a model from Hugging Face: "hf.co/someone/model-GGUF:Q4_K_M".
_NAME = re.compile(
    r"(?:hf\.co/|huggingface\.co/)?[A-Za-z0-9][\w.-]*(?:/[A-Za-z0-9][\w.-]*)?(?::[A-Za-z0-9][\w.-]*)?"
)


class FetchError(Exception):
    """What went wrong, in words for the owner."""


@dataclass
class Fetch:
    """How far it is, for the Settings page."""

    model: str
    done: int = 0
    total: int = 0
    error: str = ""
    finished: bool = False


def named(model: str) -> str:
    """The name as Ollama takes it. Raises when it is none."""
    name = (
        model.strip().removeprefix("ollama/").removeprefix("ollama run ").removeprefix("ollama pull ").strip()
    )
    if len(name) > 160 or not _NAME.fullmatch(name):
        raise FetchError("That is not a model name. It looks like this: qwen3:14b")
    return name


def store() -> Path | None:
    """The folder Ollama keeps its models in."""
    return folder_for("ollama") or next(iter(candidates()), None)


class Fetcher:
    def __init__(
        self, base_url: str, done: Callable[[], None], transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._base_url, self._transport, self._done = base_url, transport, done
        self.work: Fetch | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self, model: str) -> Fetch:
        if self._task is not None and not self._task.done():
            raise FetchError("Another model is still being fetched.")
        work = self.work = Fetch(named(model))
        self._task = asyncio.create_task(self._run(work), name="fetch-model")
        awake_for(self._task, "fetching a model")
        return work

    async def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _run(self, work: Fetch) -> None:
        try:
            await self._pull(work)
            self._done()
        except FetchError as e:
            work.error = str(e)
        except httpx.HTTPError as e:
            work.error = f"Ollama did not answer ({type(e).__name__}). Is it running?"
        except asyncio.CancelledError:
            work.error = "Stopped. What was fetched so far is kept."
            raise
        finally:
            work.finished = True

    async def _pull(self, work: Fetch) -> None:
        folder = await asyncio.to_thread(store)
        room = await asyncio.to_thread(free, folder) if folder is not None else 0
        sizes: dict[str, tuple[int, int]] = {}
        timeout = httpx.Timeout(30.0, read=QUIET_S)
        async with (
            httpx.AsyncClient(
                base_url=self._base_url, timeout=timeout, transport=self._transport, trust_env=False
            ) as client,
            client.stream("POST", "/api/pull", json={"model": work.model, "stream": True}) as answer,
        ):
            if answer.status_code != 200:
                raise FetchError(f"Ollama refused to fetch {work.model} ({answer.status_code}).")
            async for line in answer.aiter_lines():
                if not line.strip():
                    continue
                try:
                    said = json.loads(line)
                except ValueError:
                    continue
                if error := said.get("error"):
                    raise FetchError(_why(work.model, str(error)))
                if said.get("digest") and said.get("total"):
                    sizes[said["digest"]] = (int(said.get("completed") or 0), int(said["total"]))
                    work.done = sum(have for have, _ in sizes.values())
                    work.total = sum(size for _, size in sizes.values())
                    if room and work.total - work.done + SPARE > room and len(sizes) == 1:
                        raise FetchError(f"There is not enough room for {work.model} on {folder}.")
                if said.get("status") == "success":
                    work.done = work.total
                    return
        raise FetchError(f"Ollama broke off while fetching {work.model}.")


def _why(model: str, error: str) -> str:
    if "file does not exist" in error or "not found" in error:
        return f"There is no model called {model} in Ollama\u2019s library."
    if "newer version" in error or "requires" in error:
        return f"{model} needs a newer Ollama. Update Ollama, then try again."
    return f"{model} could not be fetched: {error[:200]}"
