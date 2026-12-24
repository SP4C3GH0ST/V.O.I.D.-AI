"""Committed events fan out to live subscribers in seq order; anything missed is replayed from PostgreSQL."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from void.domain.models import Event

T = TypeVar("T")
SUBSCRIBER_QUEUE = 2000


class SubscriberOverflow(Exception):
    """A subscriber fell too far behind; it must reconnect and replay with `since`."""


class Subscription:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[Event] = asyncio.Queue(SUBSCRIBER_QUEUE)
        self.overflowed = False

    async def get(self) -> Event:
        if self.overflowed and self.queue.empty():
            raise SubscriberOverflow
        return await self.queue.get()


class EventBus:
    def __init__(self) -> None:
        self._subs: set[Subscription] = set()

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[Subscription]:
        sub = Subscription()
        self._subs.add(sub)
        try:
            yield sub
        finally:
            self._subs.discard(sub)

    def publish(self, events: list[Event]) -> None:
        for sub in list(self._subs):
            for e in events:
                try:
                    sub.queue.put_nowait(e)
                except asyncio.QueueFull:
                    sub.overflowed = True
                    break


class EventWriter:
    """Runs a write transaction and publishes the events it produced, serialised so publish order == seq order."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], bus: EventBus) -> None:
        self._sm = sessionmaker
        self._bus = bus
        self._lock = asyncio.Lock()

    @property
    def sm(self) -> async_sessionmaker[AsyncSession]:
        """Session factory for read-only lookups outside an event-writing transaction."""
        return self._sm

    async def write(self, fn: Callable[[AsyncSession], Awaitable[tuple[T, list[Event]]]]) -> T:
        async with self._lock:
            async with self._sm.begin() as s:
                result, events = await fn(s)
            self._bus.publish(events)
        return result
