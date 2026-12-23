"""Alembic environment. The database password is read from VOID_DB_PASSWORD or Windows Credential Manager."""

import os

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from void import aio
from void.persistence.db import database_url
from void.persistence.tables import Base
from void.secrets import get_secret
from void.settings import get_settings

target_metadata = Base.metadata


def _url() -> str:
    settings = get_settings()
    password = os.environ.get("VOID_DB_PASSWORD") or get_secret("db-password")
    database = context.get_x_argument(as_dictionary=True).get("db")
    return database_url(settings, password, database).render_as_string(hide_password=False)


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def _run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    aio.run(run_migrations_online())
