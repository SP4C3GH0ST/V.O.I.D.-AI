# ruff: noqa: F811  (the imported `api` fixture intentionally shares its name with test parameters)
"""Phase 6 gates over real HTTP against PostgreSQL: T08, T09, T10 and T21.

Verifies:
- Multi-agent cited report DAG with owner approval interrupt -> real workspace artifact + effect ledger
- Crash and restart recovery: an expired worker lease is reclaimed and resumed from last confirmed checkpoint
  without re-running completed nodes or double-sending effects
- Uncertain external side effects are NEVER auto-retried
- Single durable scheduler prevents overlapping runs
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from sqlalchemy import update

import services.api.project_service as project_service
from services.api.project_service import ProjectService
from tests.integration.test_api import Api, api  # noqa: F401
from void.domain.models import EffectStatus, NodeStatus, utcnow
from void.persistence import project_repo
from void.persistence.tables import ProjectCheckpointRow, ProjectRunRow
from void.runtime.base import Completed, Stage

pytestmark = pytest.mark.integration


async def _wait_status(
    api: Api, run_id: str, targets: tuple[str, ...], timeout_s: float = 15.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = await api.http.get(f"/v1/project-runs/{run_id}")
        assert r.status_code == 200, r.text
        run = cast(dict[str, Any], r.json())
        if run["status"] in targets:
            return run
        await asyncio.sleep(0.05)
    raise AssertionError(f"project run {run_id} did not reach {targets}")


async def test_demo_report_approval_interrupt_artifact_and_effect_ledger(api: Api) -> None:
    r = await api.http.post("/v1/projects/demo-report", json={"topic": "solar policy"})
    assert r.status_code == 201, r.text
    plan = cast(dict[str, Any], r.json())
    assert plan["status"] == "draft"

    # Draft cannot run
    blocked = await api.http.post(f"/v1/projects/{plan['id']}/runs")
    assert blocked.status_code == 409

    # Activate and run
    act = await api.http.post(f"/v1/projects/{plan['id']}/activate")
    assert act.status_code == 200 and act.json()["status"] == "active"

    started = await api.http.post(f"/v1/projects/{plan['id']}/runs")
    assert started.status_code == 201, started.text
    run_id = str(started.json()["id"])

    # Should pause at the owner approval interrupt after research + review succeed
    paused = await _wait_status(api, run_id, ("waiting_approval",))
    by_node = {n["node_id"]: n for n in paused["node_states"]}
    assert by_node["research"]["status"] == "succeeded"
    assert by_node["review"]["status"] == "succeeded"
    assert by_node["approve_publish"]["status"] == "waiting_approval"
    assert by_node["write_artifact"]["status"] == "queued"

    # Owner approves -> writes real artifact + records confirmed effects
    dec = await api.http.post(f"/v1/project-runs/{run_id}/approve/approve_publish", json={"approve": True})
    assert dec.status_code == 200, dec.text

    done = await _wait_status(api, run_id, ("succeeded",))
    assert len(done["artifacts"]) == 1
    assert done["artifacts"][0].startswith("projects/")
    assert len(done["effects"]) == 2
    assert all(e["status"] == "confirmed" for e in done["effects"])


async def test_crash_recovery_resumes_from_checkpoint_without_rerun_or_double_send(api: Api) -> None:
    """Simulate a worker dying mid-project with an expired lease; reclaim resumes from checkpoint."""
    r = await api.http.post("/v1/projects/demo-report", json={"topic": "wind energy"})
    assert r.status_code == 201
    plan_id = str(r.json()["id"])
    assert (await api.http.post(f"/v1/projects/{plan_id}/activate")).status_code == 200

    # Create a run directly in DB as if a worker ran `research` (succeeded, attempts=1),
    # then died mid-`review` leaving an expired lease.
    st = api.app.state.void
    async with st.sm.begin() as s:
        plan = await project_repo.get_plan(s, principal_id="owner", project_id=UUID(plan_id))
        assert plan is not None
        run = await project_repo.create_project_run(s, principal_id="owner", plan=plan)
        await s.execute(
            update(ProjectRunRow)
            .where(ProjectRunRow.id == run.id)
            .values(
                status=NodeStatus.RUNNING.value,
                lease_owner="dead-worker-99",
                lease_expires_at=utcnow() - timedelta(seconds=60),
            )
        )
        await s.execute(
            update(ProjectCheckpointRow)
            .where(
                ProjectCheckpointRow.project_run_id == run.id,
                ProjectCheckpointRow.node_id == "research",
            )
            .values(status=NodeStatus.SUCCEEDED.value, attempts=1, output_text="saved research checkpoint")
        )

    # Startup reclaim picks up the expired-lease run and resumes from `review`
    reclaimed = await st.projects.reclaim()
    assert reclaimed >= 1

    paused = await _wait_status(api, str(run.id), ("waiting_approval",))
    by_node = {n["node_id"]: n for n in paused["node_states"]}
    # Confirmed checkpoint was NOT re-executed (attempts stayed 1, output preserved)
    assert by_node["research"]["attempts"] == 1
    assert by_node["research"]["output_text"] == "saved research checkpoint"
    assert by_node["review"]["status"] == "succeeded"


async def test_uncertain_effect_never_auto_retries(api: Api) -> None:
    """If an external side effect is recorded UNCERTAIN, resume must fail closed and never retry."""
    r = await api.http.post("/v1/projects/demo-report", json={"topic": "grid storage"})
    assert r.status_code == 201
    plan_id = str(r.json()["id"])
    assert (await api.http.post(f"/v1/projects/{plan_id}/activate")).status_code == 200

    st = api.app.state.void
    async with st.sm.begin() as s:
        plan = await project_repo.get_plan(s, principal_id="owner", project_id=UUID(plan_id))
        assert plan is not None
        run = await project_repo.create_project_run(s, principal_id="owner", plan=plan)
        for nid in ("research", "review", "approve_publish"):
            await project_repo.update_checkpoint(
                s, run_id=run.id, node_id=nid, status=NodeStatus.SUCCEEDED, output_text="ok"
            )
        await project_repo.record_effect(
            s,
            run_id=run.id,
            node_id="write_artifact",
            idempotency_key=f"{run.id}:write_artifact:write_report",
            effect_kind="artifact",
            status=EffectStatus.UNCERTAIN,
            summary="network drop before confirmation",
        )

    res = await api.http.post(f"/v1/project-runs/{run.id}/resume")
    assert res.status_code == 200
    failed = await _wait_status(api, str(run.id), ("failed",))
    assert "uncertain" in (failed["error"] or "").lower()
    assert failed["artifacts"] == []


async def test_scheduler_prevents_overlapping_runs(api: Api) -> None:
    r = await api.http.post("/v1/projects/demo-report", json={"topic": "weekly grid"})
    assert r.status_code == 201
    plan_id = str(r.json()["id"])
    assert (await api.http.post(f"/v1/projects/{plan_id}/activate")).status_code == 200

    s_res = await api.http.post(
        f"/v1/projects/{plan_id}/schedules",
        json={"timezone": "UTC", "weekday": 0, "hour": 9, "minute": 0, "enabled": True},
    )
    assert s_res.status_code == 201
    sched_id = UUID(str(s_res.json()["id"]))

    st = api.app.state.void
    # The owner set the schedule, so its run saves the report without waiting for an approval.
    started = await st.projects.tick_schedules(now=utcnow() + timedelta(days=8))
    assert len(started) == 1
    done = await _wait_status(api, str(started[0]), ("succeeded", "waiting_approval"))
    assert done["status"] == "succeeded" and done["artifacts"]

    # A run started by the model still waits. While it does, a due schedule must NOT start a second one.
    held = await api.http.post(f"/v1/projects/{plan_id}/runs")
    await _wait_status(api, str(held.json()["id"]), ("waiting_approval",))
    async with st.sm.begin() as s:
        await project_repo.advance_schedule(
            s, schedule_id=sched_id, next_run_at=utcnow() - timedelta(minutes=1)
        )
    assert await st.projects.tick_schedules(now=utcnow()) == []

    # A manual start must not open a second run either.
    again = await api.http.post(f"/v1/projects/{plan_id}/runs", params={"approved": True})
    assert again.status_code == 409


async def test_a_task_the_owner_made_runs_to_the_end_and_saves_the_report_once(
    api: Api, tmp_path: Path
) -> None:
    body = {"topic": "tide tables", "online": False, "depth": "brief", "saves": ["note", "docx"]}
    plan = (await api.http.post("/v1/projects/demo-report", json=body)).json()
    assert (await api.http.post(f"/v1/projects/{plan['id']}/activate")).status_code == 200
    async with api.app.state.void.sm() as s:
        stored = await project_repo.get_plan(s, principal_id="owner", project_id=UUID(plan["id"]))
    report = "# Tide tables\n\n" + "The sea rises and falls twice a day. " * 10
    worker = _worker(api, _Steps(0, report), tmp_path)
    try:
        assert stored is not None
        run = await worker.start_run(principal_id="owner", plan=stored)
        done = await _wait_status(api, str(run.id), ("succeeded", "failed", "waiting_approval"))
    finally:
        await worker.shutdown()
    assert done["status"] == "succeeded", done["error"]
    saved = next(a for a in done["artifacts"] if a.endswith(".txt"))
    note = await asyncio.to_thread((tmp_path / saved).read_text, "utf-8")
    assert " ".join(note.split()).count("The sea rises and falls twice a day.") == 10, (
        "research and review were both saved"
    )


class _Steps:
    """A model whose steps take as long as the test wants."""

    def __init__(self, seconds: float, text: str = "done") -> None:
        self.seconds = seconds
        self.text = text
        self.started = asyncio.Event()

    async def stream(self, **_: Any) -> AsyncIterator[Completed]:
        self.started.set()
        await asyncio.sleep(self.seconds)
        yield Completed(self.text)


async def _active_plan(api: Api, topic: str) -> Any:
    r = await api.http.post("/v1/projects/demo-report", json={"topic": topic})
    plan_id = str(r.json()["id"])
    assert (await api.http.post(f"/v1/projects/{plan_id}/activate")).status_code == 200
    async with api.app.state.void.sm() as s:
        return await project_repo.get_plan(s, principal_id="owner", project_id=UUID(plan_id))


def _worker(api: Api, steps: _Steps, path: Path) -> ProjectService:
    writer = api.app.state.void.projects._writer
    return ProjectService(writer, cast(Any, steps), default_model="ollama/test", workspace_dir=path)


async def test_closing_void_keeps_a_run_which_goes_on_at_the_next_start(api: Api, tmp_path: Path) -> None:
    slow = _Steps(60)
    before = _worker(api, slow, tmp_path)
    run = await before.start_run(principal_id="owner", plan=await _active_plan(api, "tidal power"))
    await asyncio.wait_for(slow.started.wait(), 10)
    await before.shutdown()
    kept = (await api.http.get(f"/v1/project-runs/{run.id}")).json()
    assert kept["status"] == "running" and kept["error"] is None

    after = _worker(api, _Steps(0), tmp_path)
    try:
        assert await after.reclaim() == 1
        paused = await _wait_status(api, str(run.id), ("waiting_approval",))
        by_node = {n["node_id"]: n for n in paused["node_states"]}
        # The step that was cut off is done again, and that is not counted as a failed attempt.
        assert by_node["research"]["status"] == "succeeded" and by_node["research"]["attempts"] == 1
    finally:
        await after.shutdown()


async def test_a_long_step_keeps_its_lease_and_a_dead_worker_is_replaced_while_running(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project_service, "LEASE_SECONDS", 1)
    monkeypatch.setattr(project_service, "SCHEDULER_POLL_S", 0.1)
    st = api.app.state.void
    slow = _Steps(60)
    first = _worker(api, slow, tmp_path)
    second = _worker(api, _Steps(0), tmp_path)
    try:
        run = await first.start_run(principal_id="owner", plan=await _active_plan(api, "wave power"))
        await asyncio.wait_for(slow.started.wait(), 10)
        await asyncio.sleep(2.5)
        assert await second.reclaim() == 0, "the run was still being worked on"

        # Another worker takes the run over: the first lets go without calling it cancelled.
        async with st.sm.begin() as s:
            await s.execute(
                update(ProjectRunRow)
                .where(ProjectRunRow.id == run.id)
                .values(lease_owner="dead-worker", lease_expires_at=utcnow() + timedelta(seconds=1.5))
            )
        for _ in range(100):
            if first.active == 0:
                break
            await asyncio.sleep(0.02)
        assert first.active == 0
        # That one dies too. The running scheduler finds the run without a restart.
        second.start_scheduler()
        await _wait_status(api, str(run.id), ("waiting_approval",))
    finally:
        await first.shutdown()
        await second.shutdown()


async def test_a_schedule_can_be_listed_and_turned_off(api: Api) -> None:
    plan = await _active_plan(api, "monthly grid")
    path = f"/v1/projects/{plan.id}/schedules"
    body = {"timezone": "UTC", "weekday": 0, "hour": 9, "minute": 0, "enabled": True}
    made = (await api.http.post(path, json=body)).json()
    off = await api.http.post(f"/v1/project-schedules/{made['id']}/toggle", json={"enabled": False})
    assert off.status_code == 200, off.text
    assert [(s["id"], s["enabled"]) for s in (await api.http.get(path)).json()] == [(made["id"], False)]
    assert await api.app.state.void.projects.tick_schedules(now=utcnow() + timedelta(days=8)) == []


class _Parts(_Steps):
    """Writes a report in parts, like the assistant does."""

    def __init__(self, parts: int, seconds: float) -> None:
        super().__init__(seconds, "The sea rises and falls twice a day. " * 30)
        self.parts = parts

    async def compose(self, **_: Any) -> AsyncIterator[Completed | Stage]:
        for part in range(self.parts):
            yield Stage(f"Writing: part {part}")
            await asyncio.sleep(self.seconds)
        yield Completed(self.text)


async def test_a_report_that_grows_slowly_is_finished_and_one_that_stands_still_is_not(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a PC without a graphics card a report takes longer than its step was given."""
    monkeypatch.setattr(
        project_service, "_DOCUMENT_TIMEOUT_S", dict.fromkeys(project_service.DEPTH_PROFILE, 0.6)
    )
    for steps, ends in ((_Parts(4, 0.3), "waiting_approval"), (_Parts(1, 30), "failed")):
        worker = _worker(api, steps, tmp_path)
        try:
            run = await worker.start_run(principal_id="owner", plan=await _active_plan(api, f"tides {ends}"))
            done = await _wait_status(api, str(run.id), ("waiting_approval", "succeeded", "failed"))
        finally:
            await worker.shutdown()
        assert done["status"] == ends
        errors = [n["error"] for n in done["node_states"] if n["error"]]
        assert errors == ([] if ends != "failed" else ["nothing new for 1 s, so it was stopped"])
