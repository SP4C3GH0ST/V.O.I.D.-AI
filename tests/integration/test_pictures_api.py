"""The picture routes: what the Settings page sees, and that only an offered folder can take the model."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.api.app import create_app
from void.persistence.tables import AuditRow
from void.personal import models
from void.pictures import library
from void.pictures.catalog import ENGINES, MODEL
from void.pictures.engine import Engine
from void.runtime.fixture import FixtureRuntime
from void.settings import RuntimeKind, Settings

pytestmark = pytest.mark.integration

TOKEN = secrets.token_hex(32)


@pytest.fixture
async def client(
    sessionmaker: async_sessionmaker[AsyncSession],
    db_password: str,
    migrated_test_db: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[httpx.AsyncClient]:
    # Nothing is looked for on the real drives and nothing comes from the internet.
    monkeypatch.setattr("void.pictures.engine.engine_for", lambda: ENGINES["win32"])
    (tmp_path / "ollama").mkdir()
    monkeypatch.setattr(models, "candidates", lambda: [tmp_path / "ollama"])
    monkeypatch.setattr(library, "_from_comfy", lambda: iter(()))
    monkeypatch.setattr(library, "fixed_drives", list)
    monkeypatch.setattr(library, "free", lambda _folder: 10**12)

    async def install(self: Engine, progress: library.Progress, _client: Any = None) -> None:
        progress(1_000, 2_000)
        await asyncio.sleep(30)

    monkeypatch.setattr(Engine, "install", install)
    app = create_app(
        Settings(runtime=RuntimeKind.FIXTURE, data_dir=tmp_path),
        api_token=TOKEN,
        db_password=db_password,
        db_name=migrated_test_db,
        runtime=FixtureRuntime(("ollama/gemma4:12b",), delay_s=0),
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as c:
            yield c


async def test_what_is_missing_is_told(client: httpx.AsyncClient, tmp_path: Path) -> None:
    assert (await client.get("/v1/pictures", headers={"Authorization": "Bearer no"})).status_code == 401
    state = (await client.get("/v1/pictures")).json()
    assert state["supported"] and not state["ready"] and state["work"] is None
    assert state["model"]["to_fetch"] == state["model"]["size"] == MODEL.size
    assert str(tmp_path / "ollama" / "image") in [t["path"] for t in state["targets"]]


async def test_fetching_can_be_watched_and_stopped(
    client: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    began = await client.post("/v1/pictures/setup", json={"folder": ""})
    assert began.status_code == 200 and not began.json()["work"]["finished"]
    await asyncio.sleep(0.1)
    work = (await client.get("/v1/pictures")).json()["work"]
    assert work["done"] == 1_000 and work["total"] > MODEL.size
    assert (await client.post("/v1/pictures/setup", json={"folder": ""})).status_code == 409
    work = (await client.post("/v1/pictures/cancel")).json()["work"]
    assert work["finished"] and work["error"].startswith("Stopped")
    async with sessionmaker() as s:
        assert (await s.scalars(select(AuditRow.result).where(AuditRow.scope == "pictures"))).all() == ["ok"]


@pytest.mark.parametrize("route", ["setup", "move"])
async def test_only_an_offered_folder_is_used(client: httpx.AsyncClient, tmp_path: Path, route: str) -> None:
    answer = await client.post(f"/v1/pictures/{route}", json={"folder": str(tmp_path / "elsewhere")})
    if answer.status_code == 200:  # moving looks at the folder in its own time
        await asyncio.sleep(0.2)
        assert (await client.get("/v1/pictures")).json()["work"]["error"]
    else:
        assert answer.status_code == 422
    assert not (tmp_path / "elsewhere").exists()
    assert (await client.post("/v1/pictures/move", json={"folder": ""})).status_code == 422
    assert (await client.post("/v1/pictures/move", json={"folder": "x", "more": 1})).status_code == 422
