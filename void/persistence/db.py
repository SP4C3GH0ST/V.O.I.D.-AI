from __future__ import annotations

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from void.settings import Settings


def database_url(settings: Settings, password: str, database: str | None = None) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=password,
        host=settings.db_host,
        port=settings.db_port,
        database=database or settings.db_name,
    )


def make_engine(settings: Settings, password: str, database: str | None = None) -> AsyncEngine:
    return create_async_engine(
        database_url(settings, password, database),
        pool_pre_ping=True,
        # Voice, chat, running tasks and the window all ask at once.
        pool_size=15,
        max_overflow=20,
        # ChatOps runs on a worker thread with asyncio.run(); always clear leftover tx state.
        pool_reset_on_return="rollback",
    )


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker:  # type: ignore[type-arg]
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
