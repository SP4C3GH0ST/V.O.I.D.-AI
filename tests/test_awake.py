from __future__ import annotations

import asyncio
import sys

import pytest

from void import awake
from void.awake import Awake, awake_for


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_accepts_the_request_and_takes_it_back() -> None:
    held = Awake("a test")
    assert held._handle
    held.close()
    assert held._handle is None
    held.close()


async def test_the_pc_is_let_go_however_the_work_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    now: list[str] = []

    class Held:
        def __init__(self, why: str) -> None:
            self.why = why
            now.append(why)

        def close(self) -> None:
            now.remove(self.why)

    monkeypatch.setattr(awake, "Awake", Held)

    async def work(how: str) -> None:
        await asyncio.sleep(0.01)
        if how == "fails":
            raise ValueError
        if how == "is stopped":
            await asyncio.sleep(60)

    tasks = [asyncio.create_task(work(how)) for how in ("ends", "fails", "is stopped")]
    for task, how in zip(tasks, ("ends", "fails", "is stopped"), strict=True):
        awake_for(task, how)
    assert len(now) == 3
    await asyncio.sleep(0.05)
    assert now == ["is stopped"]
    tasks[2].cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(0)
    assert now == []
