"""The routes for models: what the Settings page sees, and that only what was offered can be fetched or chosen."""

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
from void.pictures.catalog import ENGINES, KREA_2, MINIMAX_H3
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
    # Another test may have saved the model folders of the PC it ran on.
    monkeypatch.setenv("VOID_PERSONAL_DIR", str(tmp_path / "personal"))
    monkeypatch.setattr(models, "candidates", lambda: [tmp_path / "ollama"])
    monkeypatch.setattr(library, "_from_comfy", lambda: iter(()))
    monkeypatch.setattr(library, "fixed_drives", list)
    monkeypatch.setattr(library, "free", lambda _folder: 10**12)

    async def install(self: Engine, progress: library.Progress, _client: Any = None) -> None:
        progress(1_000, 2_000)
        await asyncio.sleep(30)

    monkeypatch.setattr(Engine, "install", install)
    app = create_app(
        Settings(runtime=RuntimeKind.FIXTURE, data_dir=tmp_path, workspace_root=tmp_path / "work"),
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
    assert state["supported"] and not state["engine"]["installed"] and state["work"] is None
    models_ = {m["id"]: m for m in state["models"]}
    krea = models_[KREA_2.id]
    assert not krea["ready"] and krea["to_fetch"] == krea["size"] == KREA_2.size
    assert str(tmp_path / "ollama" / "image") in [t["path"] for t in krea["targets"]]
    film = models_[MINIMAX_H3.id]
    assert film["kind"] == "video" and str(tmp_path / "ollama" / "video") in [
        t["path"] for t in film["targets"]
    ]
    assert "European Union" in film["terms"]


async def test_fetching_can_be_watched_and_stopped(
    client: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    order = {"model": KREA_2.id, "folder": ""}
    began = await client.post("/v1/pictures/setup", json=order)
    assert began.status_code == 200 and not began.json()["work"]["finished"]
    await asyncio.sleep(0.1)
    work = (await client.get("/v1/pictures")).json()["work"]
    assert work["done"] == 1_000 and work["total"] > KREA_2.size and work["model"] == KREA_2.id
    assert (await client.post("/v1/pictures/setup", json=order)).status_code == 409
    work = (await client.post("/v1/pictures/cancel")).json()["work"]
    assert work["finished"] and work["error"].startswith("Stopped")
    async with sessionmaker() as s:
        assert (await s.scalars(select(AuditRow.result).where(AuditRow.scope == "pictures"))).all() == ["ok"]


async def test_a_model_whose_licence_leaves_the_country_out_is_not_fetched(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("services.api.app.country", lambda: "DE")
    answer = await client.post("/v1/pictures/setup", json={"model": MINIMAX_H3.id})
    assert answer.status_code == 403 and "licence" in answer.json()["detail"]
    assert (await client.post("/v1/pictures/setup", json={"model": "unknown"})).status_code == 404


@pytest.mark.parametrize("route", ["setup", "move"])
async def test_only_an_offered_folder_is_used(client: httpx.AsyncClient, tmp_path: Path, route: str) -> None:
    order = {"model": KREA_2.id, "folder": str(tmp_path / "elsewhere")}
    answer = await client.post(f"/v1/pictures/{route}", json=order)
    if answer.status_code == 200:  # moving looks at the folder in its own time
        await asyncio.sleep(0.2)
        assert (await client.get("/v1/pictures")).json()["work"]["error"]
    else:
        assert answer.status_code == 422
    assert not (tmp_path / "elsewhere").exists()
    assert (
        await client.post("/v1/pictures/move", json={"model": KREA_2.id, "folder": ""})
    ).status_code == 422
    assert (await client.post("/v1/pictures/move", json=order | {"more": 1})).status_code == 422


async def test_the_suite_tells_what_this_pc_is_and_takes_only_what_is_there(
    client: httpx.AsyncClient,
) -> None:
    assert (await client.get("/v1/models/suite", headers={"Authorization": "Bearer no"})).status_code == 401
    seen = (await client.get("/v1/models/suite")).json()
    assert {r["id"] for r in seen["roles"]} >= {"chat", "code", "picture", "video"} and seen["shelf"]
    assert all(b["licence"] and b["page"].startswith("https://") for b in seen["shelf"])
    assert (
        await client.post("/v1/models/choose", json={"role": "chat", "model": "nobody:1b"})
    ).status_code == 422
    assert (await client.post("/v1/models/choose", json={"role": "cooking", "model": ""})).status_code == 422
    assert (await client.post("/v1/models/choose", json={"role": "chat", "model": ""})).status_code == 200
    answer = await client.post("/v1/models/fetch", json={"model": "not a name; rm"})
    assert answer.status_code == 409 and "not a model name" in answer.json()["detail"]


async def test_a_video_is_handed_over_whole(client: httpx.AsyncClient, tmp_path: Path) -> None:
    folder = Path((await client.post("/v1/files/mkdir", json={"path": "videos"})).json()["location"])
    (folder / "a.mp4").write_bytes(b"film")
    (folder / "a.txt").write_text("text", encoding="utf-8")
    answer = await client.post("/v1/files/video", json={"path": "videos/a.mp4"})
    assert answer.json()["data_url"] == "data:video/mp4;base64,ZmlsbQ=="
    assert (await client.post("/v1/files/video", json={"path": "videos/a.txt"})).status_code == 422
    assert (await client.post("/v1/files/video", json={"path": "../a.mp4"})).status_code in (404, 422)
