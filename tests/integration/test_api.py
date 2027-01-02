"""API over real HTTP/WebSocket against PostgreSQL with the labelled fixture runtime. Includes gate test T01."""

import asyncio
import json
import secrets
import socket
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
import uvicorn
import websockets
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from websockets.exceptions import InvalidStatus

from services.api.app import create_app
from void.domain.models import RunStatus
from void.persistence import repo
from void.persistence.tables import AuditRow
from void.runtime.fixture import FIXTURE_PREFIX, FixtureRuntime
from void.runtime.prompting import current_style
from void.settings import RuntimeKind, Settings

pytestmark = pytest.mark.integration

TOKEN = secrets.token_hex(32)
MODELS = ("ollama/gemma4:12b", "ollama/qwen3:14b")


@dataclass
class Api:
    base: str
    ws: str
    http: httpx.AsyncClient
    sm: async_sessionmaker[AsyncSession]
    app: FastAPI


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
async def api(
    sessionmaker: async_sessionmaker[AsyncSession], db_password: str, migrated_test_db: str, tmp_path: Any
) -> AsyncIterator[Api]:
    port = _free_port()
    settings = Settings(runtime=RuntimeKind.FIXTURE, api_port=port, data_dir=tmp_path, max_concurrent_runs=2)
    app = create_app(
        settings,
        api_token=TOKEN,
        db_password=db_password,
        db_name=migrated_test_db,
        runtime=FixtureRuntime(MODELS, delay_s=0.03),
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=port, loop="none", log_level="warning", timeout_graceful_shutdown=3
        )
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
        await asyncio.sleep(0.02)
    base = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(
        base_url=base, headers={"Authorization": f"Bearer {TOKEN}"}, trust_env=False, timeout=10
    ) as http:
        yield Api(base, f"ws://127.0.0.1:{port}/v1/events", http, sessionmaker, app)
    server.should_exit = True
    started = asyncio.get_running_loop().time()
    await task
    assert asyncio.get_running_loop().time() - started < 2, "a connection handler outlived its client"


async def _ws(api: Api, since: int = 0) -> websockets.ClientConnection:
    return await websockets.connect(
        f"{api.ws}?since={since}", additional_headers={"Authorization": f"Bearer {TOKEN}"}
    )


async def _new_conversation(api: Api) -> str:
    r = await api.http.post("/v1/conversations")
    assert r.status_code == 201
    return str(r.json()["id"])


async def _send(api: Api, conv: str, text: str, **extra: Any) -> httpx.Response:
    return await api.http.post(f"/v1/conversations/{conv}/messages", json={"text": text, **extra})


def _terminal(frame: dict[str, Any], run_id: str) -> bool:
    e = frame.get("event") or {}
    return (
        e.get("type") == "run.state.changed"
        and e.get("run_id") == run_id
        and e["payload"]["status"] in ("succeeded", "failed", "cancelled")
    )


async def _read_until(
    ws: websockets.ClientConnection, run_id: str, limit: int | None = None
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
        if frame["type"] != "event":
            continue
        events.append(frame["event"])
        if _terminal(frame, run_id) or (limit is not None and len(events) >= limit):
            return events


async def test_t01_chat_reconnect_without_duplicates(api: Api) -> None:
    conv = await _new_conversation(api)
    ws = await _ws(api)
    text = "one two three four five six seven eight nine ten eleven twelve"
    run_id = (await _send(api, conv, text)).json()["run"]["id"]

    first = await _read_until(ws, run_id, limit=3)
    await ws.close()
    await asyncio.sleep(0.2)  # output keeps arriving while the client is away
    ws2 = await _ws(api, since=first[-1]["seq"])
    rest = await _read_until(ws2, run_id)
    await ws2.close()

    events = first + rest
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert len({e["id"] for e in events}) == len(events)
    types = [e["type"] for e in events]
    assert types[0] == "conversation.user_submitted"
    assert types.count("model.stream.completed") == 1
    streamed = "".join(e["payload"]["delta"] for e in events if e["type"] == "model.stream.delta")
    completed = next(e for e in events if e["type"] == "model.stream.completed")["payload"]["text"]
    assert streamed == completed == f"{FIXTURE_PREFIX}echo: {text}"
    assert events[-1]["payload"]["status"] == "succeeded"

    # A fresh client restores the whole conversation from the event log.
    history = (await api.http.get("/v1/events", params={"conversation_id": conv})).json()
    assert [e["seq"] for e in history] == seqs
    assert (await api.http.get("/v1/events/head")).json() == {"seq": seqs[-1]}
    run = (await api.http.get(f"/v1/runs/{run_id}")).json()
    assert run["status"] == "succeeded" and run["runtime"] == "fixture"


async def test_second_turn_and_conflict(api: Api) -> None:
    conv = await _new_conversation(api)
    ws = await _ws(api)
    run1 = (await _send(api, conv, "first")).json()["run"]["id"]
    assert (await _send(api, conv, "too soon")).status_code == 409
    await _read_until(ws, run1)
    r2 = await _send(api, conv, "second")
    assert r2.status_code == 202
    await _read_until(ws, r2.json()["run"]["id"])
    await ws.close()


async def test_cancel_mid_run(api: Api) -> None:
    conv = await _new_conversation(api)
    ws = await _ws(api)
    run_id = (await _send(api, conv, " ".join(["word"] * 60))).json()["run"]["id"]
    await _read_until(ws, run_id, limit=3)
    assert (await api.http.post(f"/v1/runs/{run_id}/cancel")).status_code == 202
    events = await _read_until(ws, run_id)
    await ws.close()
    assert events[-1]["payload"]["status"] == "cancelled"
    assert all(e["type"] != "model.stream.completed" for e in events)
    assert (await api.http.get(f"/v1/runs/{run_id}")).json()["status"] == "cancelled"
    assert (await api.http.post(f"/v1/runs/{run_id}/cancel")).status_code == 202


async def test_active_runs_and_stop_all(api: Api) -> None:
    convs = [await _new_conversation(api), await _new_conversation(api)]
    ws = await _ws(api)
    runs = [(await _send(api, c, " ".join(["word"] * 80))).json()["run"]["id"] for c in convs]
    active = (await api.http.get("/v1/runs")).json()
    assert sorted(r["id"] for r in active) == sorted(runs)

    r = await api.http.post("/v1/runs/stop-all")
    assert r.status_code == 202
    assert sorted(r.json()["cancelled_runs"]) == sorted(runs)
    assert (await api.http.get("/v1/runs")).json() == []

    seen: list[dict[str, Any]] = []
    while not any(e["type"] == "system.stopped" for e in seen):
        frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
        if frame["type"] == "event":
            seen.append(frame["event"])
    await ws.close()
    cancelled = {
        e["run_id"]
        for e in seen
        if e["type"] == "run.state.changed" and e["payload"]["status"] == "cancelled"
    }
    assert cancelled == set(runs)
    stopped = next(e for e in seen if e["type"] == "system.stopped")
    assert stopped["seq"] > max(e["seq"] for e in seen if e["run_id"] in runs)
    assert sorted(stopped["payload"]["cancelled_runs"]) == sorted(runs)

    async with api.sm() as s:
        actions = (await s.scalars(select(AuditRow.redacted_summary).where(AuditRow.scope == "runs:*"))).all()
    assert actions == ["stop: 2 run(s), 0 agent run(s), 0 sandbox job(s)"]
    # Stopping with nothing running is harmless and still recorded.
    assert (await api.http.post("/v1/runs/stop-all")).json() == {"cancelled_runs": []}
    audit = (await api.http.get("/v1/audit", params={"limit": 5})).json()
    assert audit[0]["redacted_summary"] == "stop: 0 run(s), 0 agent run(s), 0 sandbox job(s)"
    assert audit[0]["action"] == "run.cancel" and audit[0]["policy_decision"] == "allow"


async def _finish(api: Api, conv: str, text: str) -> None:
    ws = await _ws(api, since=(await api.http.get("/v1/events/head")).json()["seq"])
    run_id = (await _send(api, conv, text)).json()["run"]["id"]
    await _read_until(ws, run_id)
    await ws.close()


async def test_titles_pin_rename_search_and_order(api: Api) -> None:
    a, b = await _new_conversation(api), await _new_conversation(api)
    r = await _send(api, a, "Plan a trip to Kyoto\nin spring", reasoning=False)
    assert r.json()["conversation"]["title"] == "Plan a trip to Kyoto"
    await _finish(api, b, "100% cotton_shirt")
    listed = (await api.http.get("/v1/conversations")).json()
    assert [c["id"] for c in listed] == [b, a]

    r = await api.http.patch(f"/v1/conversations/{a}", json={"title": "  Japan  ", "pinned": True})
    assert r.status_code == 200 and r.json()["title"] == "Japan" and r.json()["pinned"] is True
    assert [c["id"] for c in (await api.http.get("/v1/conversations")).json()] == [a, b]

    async def search(q: str) -> list[str]:
        return [c["id"] for c in (await api.http.get("/v1/conversations", params={"q": q})).json()]

    assert await search("japan") == [a]
    assert await search("KYOTO") == [a]  # message text, not only the title
    assert await search("0% cotton_") == [b]
    assert await search("%") == [b]  # wildcards are literal
    assert await search("nothing like this") == []
    for bad in ({"title": "   "}, {"title": "x" * 121}, {"principal_id": "x"}):
        assert (await api.http.patch(f"/v1/conversations/{a}", json=bad)).status_code == 422
    async with api.sm() as s:
        audit = (await s.scalars(select(AuditRow).where(AuditRow.action == "conversation.update"))).all()
    assert [r.redacted_summary for r in audit] == ["changed: pinned, title"]


async def test_delete_conversation(api: Api) -> None:
    conv = await _new_conversation(api)
    ws = await _ws(api)
    run_id = (await _send(api, conv, " ".join(["word"] * 60))).json()["run"]["id"]
    assert (await api.http.delete(f"/v1/conversations/{conv}")).status_code == 409
    await api.http.post(f"/v1/runs/{run_id}/cancel")
    await _read_until(ws, run_id)
    await ws.close()
    assert (await api.http.delete(f"/v1/conversations/{conv}")).status_code == 204
    assert (await api.http.get(f"/v1/conversations/{conv}")).status_code == 404
    assert (await api.http.get(f"/v1/runs/{run_id}")).status_code == 404
    assert (await api.http.get("/v1/events", params={"conversation_id": conv})).json() == []
    assert (await _send(api, conv, "hi")).status_code == 404
    assert (await api.http.delete(f"/v1/conversations/{conv}")).status_code == 404


async def test_history_returns_newest_without_finished_deltas(api: Api) -> None:
    conv = await _new_conversation(api)
    for text in ("first message", "second message", "third message"):
        await _finish(api, conv, text)
    path = f"/v1/conversations/{conv}/history"
    full = (await api.http.get(path)).json()
    assert [e["seq"] for e in full] == sorted(e["seq"] for e in full)
    assert all(e["type"] != "model.stream.delta" for e in full)
    done = [e["payload"]["text"] for e in full if e["type"] == "model.stream.completed"]
    assert done == [f"{FIXTURE_PREFIX}echo: {t} message" for t in ("first", "second", "third")]
    assert (await api.http.get(path, params={"limit": 4})).json() == full[-4:]


async def test_repeated_message_asks_for_a_fresh_answer(
    sessionmaker: async_sessionmaker[AsyncSession], db_password: str, migrated_test_db: str, tmp_path: Any
) -> None:
    calls: list[tuple[bool, str]] = []

    class Spy(FixtureRuntime):
        async def stream(self, **kw: Any) -> AsyncIterator[Any]:
            calls.append((kw["reasoning"], kw["text"]))
            async for c in super().stream(**kw):
                yield c

    app = create_app(
        Settings(runtime=RuntimeKind.FIXTURE, data_dir=tmp_path),
        api_token=TOKEN,
        db_password=db_password,
        db_name=migrated_test_db,
        runtime=Spy(MODELS, delay_s=0),
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as c:
            conv = (await c.post("/v1/conversations")).json()["id"]
            for body in [{"text": t, "reasoning": False} for t in ("Hi there", "hi there!", "what is new")]:
                assert (await c.post(f"/v1/conversations/{conv}/messages", json=body)).status_code == 202
                async with asyncio.timeout(10):
                    while (await c.get("/v1/runs")).json():  # noqa: ASYNC110
                        await asyncio.sleep(0.02)
            shown = (await c.get(f"/v1/conversations/{conv}/history")).json()
    # Quick replies are honoured, except for a repeat, which always reasons.
    assert [r for r, _ in calls] == [False, True, False]
    assert ["1 time(s)" in text for _, text in calls] == [False, True, False]
    # What VOID adds for the model never appears in the owner's history.
    typed = [e["payload"]["text"] for e in shown if e["type"] == "conversation.user_submitted"]
    assert typed == ["Hi there", "hi there!", "what is new"]
    style = current_style()
    assert all(style in text for _, text in calls) and style not in str(shown)


async def test_health_and_capabilities_label_fixture(api: Api) -> None:
    health = (await api.http.get("/v1/health")).json()
    assert health["status"] == "ok"
    assert {c["name"]: c["status"] for c in health["components"]} == {
        "database": "ok",
        "runtime": "ok",
        "voice": "ok",
    }
    caps = (await api.http.get("/v1/capabilities")).json()
    assert caps["runtime"] == "fixture" and caps["runtime_is_fixture"] is True
    assert caps["privacy_mode"] == "local_only"
    items = {i["name"]: i for i in caps["items"]}
    assert items["chat"]["available"] is True
    assert items["desktop_control"]["available"] is False  # UFO stays disabled without a test account
    assert items["tools"]["available"] is True and "approval" in items["tools"]["reason"]
    assert items["voice"]["available"] is True


async def test_models_are_listed_by_name(api: Api) -> None:
    caps = (await api.http.get("/v1/capabilities")).json()
    talks = [m for m in caps["models"] if m["kind"] == "talk"]
    assert [m["id"] for m in talks] == caps["allowed_models"]
    assert not any(m["name"].startswith(("ollama/", "hf.co/")) for m in caps["models"])


@pytest.mark.skipif(sys.platform != "win32", reason="the picture engine is a Windows program")
async def test_a_picture_is_asked_for_with_its_settings(api: Api) -> None:
    listed = {m["id"]: m for m in (await api.http.get("/v1/capabilities")).json()["models"]}
    assert listed["krea2-turbo"]["kind"] == "picture" and listed["krea2-turbo"]["name"] == "Krea 2 Turbo"

    conv = await _new_conversation(api)
    ws = await _ws(api, since=(await api.http.get("/v1/events/head")).json()["seq"])
    make = {"kind": "picture", "model": "krea2-turbo", "shape": "wide", "seconds": 0, "quick": True}
    run_id = (await _send(api, conv, "a green hill", make=make)).json()["run"]["id"]
    seen = await _read_until(ws, run_id)
    asked = next(e for e in seen if e["type"] == "conversation.user_submitted")
    assert asked["payload"]["make"] == make
    assert any(e["type"] == "tool.started" and e["payload"]["tool"] == "make_picture" for e in seen)
    await ws.close()
    for wrong in ({"kind": "song"}, {"kind": "video", "seconds": 900}, {"kind": "picture", "path": "C:/x"}):
        assert (await _send(api, conv, "a green hill", make=wrong)).status_code == 422


async def test_work_that_moves_on_is_not_cut_off_by_the_time_limit(api: Api) -> None:
    """A video on a slow PC or a model being fetched takes longer than the limit, and still has to end well."""
    api.app.state.void.runs._timeout = 1.5
    conv = await _new_conversation(api)
    ws = await _ws(api)
    began = asyncio.get_running_loop().time()
    run_id = (await _send(api, conv, "show a video")).json()["run"]["id"]
    filmed = (await _read_until(ws, run_id))[-1]["payload"]
    assert filmed["status"] == "succeeded"
    assert asyncio.get_running_loop().time() - began > 2.5

    stuck = (await _send(api, conv, " ".join(["word"] * 120))).json()["run"]["id"]
    ended = (await _read_until(ws, stuck))[-1]["payload"]
    await ws.close()
    assert ended["status"] == "failed" and ended["error"] == "nothing new for 2 s, so it was stopped"


async def test_requires_token_and_audits_denial(api: Api) -> None:
    async with httpx.AsyncClient(base_url=api.base, trust_env=False) as anon:
        for method, path in [("GET", "/v1/health"), ("POST", "/v1/conversations"), ("GET", "/v1/events")]:
            assert (await anon.request(method, path)).status_code == 401
        bad = await anon.get("/v1/health", headers={"Authorization": "Bearer " + "0" * 64})
        assert bad.status_code == 401
        assert (await anon.get("/healthz")).json() == {"ok": True}
    for headers in ({}, {"Authorization": "Bearer " + "0" * 64}):
        with pytest.raises(InvalidStatus) as rejected:
            async with websockets.connect(api.ws, additional_headers=headers):
                pass
        assert rejected.value.response.status_code == 403
    async with api.sm() as s:
        denied = (await s.scalars(select(AuditRow).where(AuditRow.result == "denied"))).all()
    assert len(denied) >= 5
    assert all(TOKEN not in row.redacted_summary for row in denied)


async def test_rejects_non_loopback_host_header(api: Api) -> None:
    r = await api.http.get("/v1/health", headers={"Host": "attacker.example"})
    assert r.status_code == 400


async def test_input_limits(api: Api) -> None:
    conv = await _new_conversation(api)
    assert (await _send(api, conv, "")).status_code == 422
    # Long text is allowed. Only the size of the whole request is capped.
    assert (await _send(api, conv, "x" * 16_001)).status_code == 202
    huge = await api.http.post(
        f"/v1/conversations/{conv}/messages",
        content=b'{"text":"' + b"x" * 70_000 + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert huge.status_code == 413
    assert (await _send(api, conv, "hi", extra="field")).status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    assert (await _send(api, missing, "hi")).status_code == 404
    assert (await api.http.get(f"/v1/runs/{missing}")).status_code == 404


async def test_non_local_model_denied_and_audited(api: Api) -> None:
    conv = await _new_conversation(api)
    r = await _send(api, conv, "hello", model="openai/gpt-5")
    assert r.status_code == 422
    async with api.sm() as s:
        rows = (await s.scalars(select(AuditRow).where(AuditRow.action == "conversation.message"))).all()
    assert [r.result for r in rows] == ["denied"]
    assert "hello" not in rows[0].redacted_summary


async def test_message_text_not_in_audit(api: Api) -> None:
    conv = await _new_conversation(api)
    ws = await _ws(api)
    secret_text = f"private-note-{secrets.token_hex(4)}"
    run_id = (await _send(api, conv, secret_text)).json()["run"]["id"]
    await _read_until(ws, run_id)
    await ws.close()
    async with api.sm() as s:
        rows = (await s.scalars(select(AuditRow))).all()
    assert rows and all(secret_text not in r.redacted_summary for r in rows)


async def test_orphaned_runs_failed_on_startup(
    sessionmaker: async_sessionmaker[AsyncSession], db_password: str, migrated_test_db: str, tmp_path: Any
) -> None:
    async with sessionmaker.begin() as s:
        conv = await repo.create_conversation(s, "owner")
        run = await repo.create_run(s, conv.id, MODELS[0], "fixture")
        await repo.set_run_status(s, run.id, RunStatus.RUNNING)
    app = create_app(
        Settings(runtime=RuntimeKind.FIXTURE, data_dir=tmp_path),
        api_token=TOKEN,
        db_password=db_password,
        db_name=migrated_test_db,
        runtime=FixtureRuntime(MODELS, delay_s=0),
    )
    async with app.router.lifespan_context(app):
        pass
    async with sessionmaker() as s:
        reloaded = await repo.get_run(s, run.id)
        events = await repo.events_since(s, 0, conversation_id=conv.id)
    assert reloaded is not None and reloaded.status is RunStatus.FAILED
    assert events[-1].payload["status"] == "failed"


async def test_shutdown_requires_owner_and_is_audited(
    sessionmaker: async_sessionmaker[AsyncSession], db_password: str, migrated_test_db: str, tmp_path: Any
) -> None:
    calls: list[bool] = []
    app = create_app(
        Settings(runtime=RuntimeKind.FIXTURE, data_dir=tmp_path),
        api_token=TOKEN,
        db_password=db_password,
        db_name=migrated_test_db,
        runtime=FixtureRuntime(MODELS, delay_s=0),
        request_shutdown=lambda: calls.append(True),
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
            assert (await c.post("/v1/system/shutdown")).status_code == 401
            assert calls == []
            ok = await c.post("/v1/system/shutdown", headers={"Authorization": f"Bearer {TOKEN}"})
            assert ok.status_code == 202
    assert calls == [True]
    async with sessionmaker() as s:
        actions = (await s.scalars(select(AuditRow.result).where(AuditRow.action == "system.shutdown"))).all()
    assert sorted(actions) == ["denied", "ok"]


@pytest.mark.parametrize("token", ["", "short"])
def test_app_refuses_to_start_without_strong_token(token: str, tmp_path: Any) -> None:
    with pytest.raises(RuntimeError, match="VOID_API_TOKEN"):
        create_app(Settings(data_dir=tmp_path), api_token=token, db_password="x")
