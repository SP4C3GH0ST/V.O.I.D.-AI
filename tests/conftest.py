import asyncio
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Callable, Mapping
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from void import aio
from void.control import apps
from void.persistence.db import make_engine, make_sessionmaker
from void.personal.profile import clear_cache
from void.settings import Settings

REPO = Path(__file__).resolve().parents[1]
TEST_DB = "void_test"

# Tests run as a made-up PC. The owner's own profile is never read or changed, and results match on any machine.
_PERSONAL = Path(tempfile.mkdtemp(prefix="void-tests-")) / "personal"
_PROFILE = {
    "lighting": {"app": "LUMENBOX", "aliases": ["lumen box", "lumen fox", "lumen socks"]},
    "music": {"app": "YouTube Music", "aliases": ["yt music"]},
    "tile_app": {"app": "Tile Board", "aliases": [], "heard_as": ["tile bored"]},
}
_APPS = ("Microsoft Store", "Spotify", "Notepad", "Excel", "Discord", "Settings", "Google Chrome")
os.environ["VOID_PERSONAL_DIR"] = str(_PERSONAL)
os.environ["VOID_WORKSPACE_ROOT"] = str(_PERSONAL.parent / "workspace")


@pytest.fixture(autouse=True)
def _made_up_pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Files the tests make must not land in the owner's Downloads folder.
    monkeypatch.setenv("VOID_WORKSPACE_ROOT", str(tmp_path / "workspace"))
    _PERSONAL.mkdir(parents=True, exist_ok=True)
    (_PERSONAL / "profile.json").write_text(json.dumps(_PROFILE), encoding="utf-8")
    clear_cache()
    (_PERSONAL / "habits.json").unlink(missing_ok=True)
    # The apps of the made-up PC. Nothing asks the real Start menu.
    monkeypatch.setattr(apps, "_KNOWN", (float("inf"), {name: f"id-{name}" for name in _APPS}))


def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> Mapping[str, Callable[[], asyncio.AbstractEventLoop]]:
    return {"selector": aio.loop_factory}


def _db_password() -> str:
    password = os.environ.get("VOID_DB_PASSWORD")
    if password:
        return password
    from void.secrets import SecretMissingError, get_secret

    try:
        return get_secret("db-password")
    except SecretMissingError:
        pytest.skip("database password not configured (run scripts/setup.ps1)")


@pytest.fixture(autouse=True)
def _never_drive_the_owners_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not type or click in the real Chrome or other windows on this PC."""
    from void.control import browser

    def refuse() -> None:
        raise browser.BrowserError("browser automation is disabled in tests")

    monkeypatch.setattr(browser, "_uia", refuse)
    from void.control import desktop

    def refuse_desktop() -> None:
        raise desktop.DesktopError("desktop automation is disabled in tests")

    monkeypatch.setattr(desktop, "_uia", refuse_desktop)
    # Neither the windows that happen to be open here nor the apps that use the microphone are part of a test.
    from void.control import sound, target

    monkeypatch.setattr(target, "_visible", list)
    monkeypatch.setattr(target, "just_started", lambda _app: False)
    monkeypatch.setattr(target, "_PLACE", None)
    monkeypatch.setattr(sound, "_seen", lambda _flow, _listen_s: [])
    monkeypatch.setattr(sound, "microphone", lambda: "Desk microphone")


@pytest.fixture(scope="session")
def db_password() -> str:
    return _db_password()


@pytest.fixture(scope="session")
def migrated_test_db(db_password: str) -> str:
    env = {**os.environ, "VOID_DB_PASSWORD": db_password}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db={TEST_DB}", "upgrade", "head"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(f"alembic upgrade failed:\n{result.stderr[-2000:]}")
    return TEST_DB


@pytest.fixture(scope="session")
async def engine(migrated_test_db: str, db_password: str) -> AsyncIterator[AsyncEngine]:
    eng = make_engine(Settings(), db_password, migrated_test_db)
    yield eng
    await eng.dispose()


@pytest.fixture
async def sessionmaker(engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE events, runs, conversations, approvals, audit_records, "
                "project_schedules, effect_ledger, project_checkpoints, project_runs, project_plans, "
                "agent_runs, agent_definitions, memory_grants, memories RESTART IDENTITY CASCADE"
            )
        )
    yield make_sessionmaker(engine)
