"""Somebody who installs V.O.I.D. starts with nothing in it: no chats, no memories, no name, no settings of anybody."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import text

from void.models import choice, learned
from void.persistence.db import make_engine
from void.personal import habits, profile
from void.personal import models as places
from void.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
NEW = "void_fresh"
pytestmark = pytest.mark.integration


@pytest.fixture
async def fresh(migrated_test_db: str, db_password: str) -> AsyncIterator[str]:
    """A database as the setup makes it on a new PC."""
    beside = make_engine(Settings(), db_password, migrated_test_db).execution_options(
        isolation_level="AUTOCOMMIT"
    )
    async with beside.connect() as conn:
        await conn.execute(text(f"DROP DATABASE IF EXISTS {NEW}"))
        await conn.execute(text(f"CREATE DATABASE {NEW}"))
    try:
        yield NEW
    finally:
        async with beside.connect() as conn:
            await conn.execute(text(f"DROP DATABASE IF EXISTS {NEW} WITH (FORCE)"))
        await beside.dispose()


async def test_a_new_database_holds_nothing(fresh: str, db_password: str) -> None:
    made = subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db={fresh}", "upgrade", "head"],
        cwd=ROOT, env={**os.environ, "VOID_DB_PASSWORD": db_password}, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert made.returncode == 0, made.stderr[-1500:]
    engine = make_engine(Settings(), db_password, fresh)
    try:
        async with engine.connect() as conn:
            names = (
                await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
            ).scalars()
            held = {n: (await conn.execute(text(f'SELECT count(*) FROM "{n}"'))).scalar_one() for n in names}  # noqa: S608
    finally:
        await engine.dispose()
    assert {"conversations", "events", "memories", "project_plans", "speech_lexicon"} <= set(held)
    assert held.pop("alembic_version") == 1, "only which version of the tables it is"
    assert not {n: rows for n, rows in held.items() if rows}


def test_a_new_owner_has_no_name_no_habits_and_no_choices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    # Models that lie on the PC already are looked for. That is no setting of anybody.
    monkeypatch.setattr(places, "discover", lambda: {})
    profile.clear_cache()
    new = profile.load_profile()
    assert new.pop("persona") == {"style": "", "address": "", "voice": ""}
    empty = [[], {}, {"app": "", "aliases": []}, {"app": "", "aliases": [], "heard_as": []}]
    assert all(value in empty for value in new.values()), new
    assert profile.address() == ""
    assert (
        not any(places.load_models().values())
        and choice.load_choices() == {}
        and learned.all_measured() == {}
    )
    assert habits.route_for("Spotify") is None and habits.preferred_window("Spotify") is None
    profile.clear_cache()
    left = {f.name for f in (tmp_path / "personal").rglob("*") if f.is_file()}
    assert left <= {"models.json"}, "only where models were looked for"
