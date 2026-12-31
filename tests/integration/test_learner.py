"""Learning by itself, with a real database and a scripted model: what is kept, when, and when it gives way."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.api.learner import Learner
from void.domain.models import EventType, MemoryItem, MemoryKind
from void.persistence import memory_repo, repo
from void.runtime.ops import LEARNED, PRINCIPAL, ChatOps

pytestmark = pytest.mark.integration

MODEL = "ollama/gemma4:12b"
Sessions = async_sessionmaker[AsyncSession]


class Scripted:
    def __init__(self) -> None:
        self.lessons: list[dict[str, Any]] = []
        self.prompts: list[str] = []
        self.loaded = {"gemma4:12b"}
        self.slow = 0.0
        self.asked = asyncio.Event()

    async def fill(self, _model: str, prompt: str, _form: dict[str, Any], most: int = 400) -> str:
        self.prompts.append(prompt)
        self.asked.set()
        await asyncio.sleep(self.slow)
        return json.dumps({"learned": self.lessons})

    async def loaded_on_gpu(self) -> set[str]:
        return self.loaded


async def _say(sm: Sessions, *lines: str, guest: str | None = None) -> None:
    async with sm() as s:
        conv = await repo.create_conversation(s, "owner")
        for at, text in enumerate(lines):
            kind = EventType.MODEL_STREAM_COMPLETED if at % 2 else EventType.CONVERSATION_USER_SUBMITTED
            payload = {"text": text} | ({"guest": guest} if guest else {})
            await repo.append_event(s, kind, actor="owner", conversation_id=conv.id, payload=payload)
        await s.commit()


async def _memories(sm: Sessions) -> list[MemoryItem]:
    async with sm() as s:
        return await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=500)


@pytest.fixture
async def learn(sessionmaker: Sessions, tmp_path: Path) -> tuple[Learner, Scripted, dict[str, bool]]:
    async with sessionmaker() as s:
        for item in await memory_repo.list_memories(s, principal_id=PRINCIPAL, limit=500):
            await memory_repo.delete_memory(s, principal_id=PRINCIPAL, memory_id=item.id)
        await s.commit()
    state = {"allowed": True, "busy": False}
    model = Scripted()
    told: list[dict[str, Any]] = []
    ops = ChatOps(sessionmaker, default_model=MODEL, emit_memory=told.append, loop=asyncio.get_running_loop())
    learner = Learner(
        sessionmaker,
        model,
        ops,
        model=MODEL,
        data_dir=tmp_path,
        allowed=lambda: state["allowed"],
        busy=lambda: state["busy"],
    )
    learner.quiet_s = 0
    await learner.look()  # starts from now, not from the past
    return learner, model, state


BERGEN = {"text": "The owner lives in Bergen.", "words": "I moved to Bergen last month", "folder": "notes"}


async def test_what_was_said_is_kept_once_and_marked(learn: Any, sessionmaker: Sessions) -> None:
    learner, model, _ = learn
    assert await learner.look() == [] and not model.prompts, "nothing new, so the model is not asked"
    model.lessons = [BERGEN, {"text": "The owner likes jazz.", "words": "I like jazz very much"}]
    await _say(sessionmaker, "I moved to Bergen last month, so use that for the weather", "Of course.")
    assert await learner.look() == ["The owner lives in Bergen."]
    assert "Owner: I moved to Bergen" in model.prompts[0] and "V.O.I.D.: Of course." in model.prompts[0]
    [kept] = await _memories(sessionmaker)
    assert (kept.content, kept.source, kept.scope) == ("The owner lives in Bergen.", LEARNED, "notes")

    # The same words are not gone through twice, and the same thing is not kept twice.
    assert await learner.look() == [] and len(model.prompts) == 1
    await _say(sessionmaker, "as I said, I moved to Bergen last month")
    assert await learner.look() == [] and len(await _memories(sessionmaker)) == 1


async def test_a_correction_replaces_only_what_was_learned(learn: Any, sessionmaker: Sessions) -> None:
    learner, model, _ = learn
    async with sessionmaker() as s:
        for text, source in (("The owner lives in Oslo.", LEARNED), ("My dog is called Bruno", "owner")):
            await memory_repo.create_memory(s, principal_id=PRINCIPAL, content=text, source=source)
        await s.commit()
    model.lessons = [
        BERGEN | {"replaces": 2},
        {"text": "The owner's dog is Rex.", "words": "my dog is Rex now"} | {"replaces": 1},
    ]
    await _say(sessionmaker, "I moved to Bergen last month and my dog is Rex now")
    await learner.look()
    assert {m.content for m in await _memories(sessionmaker)} == {
        "The owner lives in Bergen.",
        "My dog is called Bruno",
        "The owner's dog is Rex.",
    }


async def test_it_gives_way_and_comes_back(learn: Any, sessionmaker: Sessions) -> None:
    learner, model, state = learn
    model.lessons, model.slow = [BERGEN], 5.0
    await _say(sessionmaker, "I moved to Bergen last month, you know")
    state["busy"] = True
    assert await learner.look() == [] and not model.prompts
    state["busy"] = False
    looking = asyncio.create_task(learner.look())
    await asyncio.wait_for(model.asked.wait(), 5)
    state["busy"] = True
    assert await asyncio.wait_for(looking, 2) == [], "it stops the model at once"
    state["busy"], model.slow = False, 0.0
    assert await learner.look() == ["The owner lives in Bergen."]


@pytest.mark.parametrize("how", ["off", "guest", "not loaded"])
async def test_when_it_does_not_learn(learn: Any, sessionmaker: Sessions, how: str) -> None:
    learner, model, state = learn
    model.lessons = [BERGEN]
    state["allowed"] = how != "off"
    model.loaded = set() if how == "not loaded" else model.loaded
    await _say(
        sessionmaker, "I moved to Bergen last month, you know", guest="Kim" if how == "guest" else None
    )
    assert await learner.look() == [] and not model.prompts
    # Turned on again, it does not go back to what was said while it was off.
    state["allowed"] = True
    assert await learner.look() == [] and not await _memories(sessionmaker)


async def test_remembering_the_same_wish_again_changes_nothing(sessionmaker: Sessions) -> None:
    told: list[dict[str, Any]] = []
    ops = ChatOps(sessionmaker, default_model=MODEL, emit_memory=told.append, loop=asyncio.get_running_loop())
    keep: Callable[..., str] = ops.remember

    async def remember(text: str) -> str:
        return await asyncio.to_thread(keep, text, kind="preference", folder="tasks")

    assert (await remember("Reports always use the green letterhead")).startswith("Remembered")
    assert (await remember("Reports use the green letterhead.")).startswith("Remembered")
    assert (await remember("Reports use the green letterhead.")).startswith("Already remembered")
    assert [t["action"] for t in told] == ["created", "updated"]
    kept = [m for m in await _memories(sessionmaker) if "letterhead" in m.content]
    assert [(m.content, m.kind) for m in kept] == [
        ("Reports use the green letterhead.", MemoryKind.PREFERENCE)
    ]
