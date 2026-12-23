"""Event loop selection. psycopg async cannot run on Windows' ProactorEventLoop, so VOID uses a selector loop
everywhere; child processes are therefore managed with `subprocess`, not asyncio subprocesses."""

import asyncio
import selectors
from collections.abc import Coroutine
from typing import Any


def loop_factory() -> asyncio.AbstractEventLoop:
    return asyncio.SelectorEventLoop(selectors.SelectSelector())


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro, loop_factory=loop_factory)
