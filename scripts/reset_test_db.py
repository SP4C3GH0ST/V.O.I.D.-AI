"""Migrate and empty the void_test database. Used by the desktop UI harness; never touches the owner's `void` DB."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from void import aio
from void.persistence.db import make_engine
from void.secrets import get_secret
from void.settings import Settings

TEST_DB = "void_test"
REPO = Path(__file__).resolve().parents[1]


async def _truncate(password: str) -> None:
    engine = make_engine(Settings(), password, TEST_DB)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE events, runs, conversations, approvals, audit_records, "
                    "project_schedules, effect_ledger, project_checkpoints, project_runs, project_plans, "
                    "agent_runs, agent_definitions, memory_grants, memories RESTART IDENTITY CASCADE"
                )
            )
    finally:
        await engine.dispose()


def main() -> int:
    password = os.environ.get("VOID_DB_PASSWORD") or get_secret("db-password")
    env = {**os.environ, "VOID_DB_PASSWORD": password}
    migrate = [sys.executable, "-m", "alembic", "-x", f"db={TEST_DB}", "upgrade", "head"]
    if subprocess.run(migrate, cwd=REPO, env=env, check=False).returncode != 0:  # noqa: S603 - fixed argv
        return 1
    aio.run(_truncate(password))
    return 0


if __name__ == "__main__":
    sys.exit(main())
