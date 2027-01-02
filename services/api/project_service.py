"""Durable project worker and single scheduler (Phase 6).

VOID owns cross-run project execution: PostgreSQL leases prevent two workers from running the same
project run, per-node checkpoints let a restarted worker resume without re-running confirmed nodes,
and the separate effect ledger prevents double sends and never auto-retries uncertain side effects.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from services.api.events import EventWriter
from void.awake import awake_for
from void.control.documents import new_file
from void.domain.models import (
    EffectStatus,
    Event,
    EventType,
    NodeKind,
    NodeStatus,
    ProjectNodeSpec,
    ProjectPlan,
    ProjectRunRecord,
    ProjectStatus,
    utcnow,
)
from void.models.choice import load_choices
from void.persistence import project_repo, repo
from void.projects.dag import dependencies_of, next_weekly_run, owner_made, parse_task_marker, validate_dag
from void.runtime.base import (
    AgentRuntime,
    Completed,
    Delta,
    RuntimeError_,
    RuntimeUnavailable,
    Stage,
    ToolFinished,
    ToolStarted,
    move_on,
    reading,
    stood_still,
)
from void.studio import make

log = logging.getLogger("void.projects")

ACTOR_VOID = "void"
LEASE_SECONDS = 30
SCHEDULER_POLL_S = 15.0
MAX_NODE_TIMEOUT_S = 300
# The model named for a depth is taken when it is here, else the best one on this PC for that kind of work.
DEPTH_PROFILE: dict[str, dict[str, Any]] = {
    "brief": {"steps": 4, "timeout": 180, "work": "light", "models": ("ollama/qwen3:8b",)},
    "medium": {"steps": 6, "timeout": 240, "work": "documents", "models": ("ollama/gemma4:12b",)},
    "deep": {"steps": 8, "timeout": 360, "work": "deep", "models": ("ollama/qwen3:14b", "ollama/gemma4:12b")},
    "full": {
        "steps": 10,
        "timeout": 480,
        "work": "deep",
        "models": ("ollama/qwen3:14b", "ollama/gpt-oss:20b"),
    },
    "thesis": {
        "steps": 12,
        "timeout": 600,
        "work": "deep",
        "models": ("ollama/gpt-oss:20b", "ollama/qwen3:14b"),
    },
}
ONLINE_TOOLS = {"web_search", "news_search", "read_article", "read_page"}


# Of the local models this one stays closest to its sources. The larger ones added figures and events of their own.
_WRITER = "ollama/gemma4:12b"
# What each step may take when it writes a whole document part by part.
_DOCUMENT_TIMEOUT_S = {"brief": 480, "medium": 720, "deep": 1_080, "full": 1_440, "thesis": 2_400}
_REPORT_TOPIC = re.compile(r"^Research (.+?)(?:\. Use (?:web|only)\b| from public web sources)", re.DOTALL)
_GUIDELINES = re.compile(r"\n# Owner guidelines\n(.+)\Z", re.DOTALL)
_FINAL_STEP = re.compile(r"^## review[ \t]*\n+", re.MULTILINE)
_ANY_STEP = re.compile(r"^## (?:research|review)[ \t]*\n+", re.MULTILINE)
_SAVED_AS = {
    "save_note": "text",
    "save_docx": "word",
    "save_pdf": "pdf",
    "save_sheet": "sheet",
    "save_ppt": "deck",
    "save_artifact": "page",
    "write_report": "page",
}


def final_text(body: str) -> str:
    """The reviewed report on its own. Earlier steps' notes would repeat the same content."""
    found = list(_FINAL_STEP.finditer(body))
    if found:
        last = body[found[-1].end() :].strip()
        if len(last) >= 80:
            return last
    return _ANY_STEP.sub("", body).strip()


def report_request(nodes: list[ProjectNodeSpec]) -> str | None:
    """What a "research, then write it up" task is asked to write. None for any other plan."""
    by_id = {n.id: n for n in nodes}
    first, second = by_id.get("research"), by_id.get("review")
    if first is None or second is None or {first.kind, second.kind} != {NodeKind.AGENT}:
        return None
    _depth, _online, prompt = parse_task_marker(first.prompt)
    topic = _REPORT_TOPIC.match(prompt)
    if topic is None:
        return None
    wishes = _GUIDELINES.search(prompt)
    asked = f"Write a report on {topic[1].strip()}."
    return f"{asked}\n\nWhat I want from it: {wishes[1].strip()}" if wishes else asked


class ProjectRunRejected(ValueError):
    """The project run action broke a rule. Safe to show to the owner."""


class ProjectService:
    def __init__(
        self,
        writer: EventWriter,
        runtime: AgentRuntime,
        *,
        default_model: str,
        workspace_dir: Path,
        worker_id: str | None = None,
    ) -> None:
        self._writer = writer
        self._runtime = runtime
        self.default_model = default_model
        self._workspace_dir = workspace_dir
        self._worker_id = worker_id or f"worker-{uuid4().hex[:8]}"
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._scheduler_task: asyncio.Task[None] | None = None
        self._stopping = False
        self._lease_lost: set[UUID] = set()

    @property
    def worker_id(self) -> str:
        return self._worker_id

    @property
    def active(self) -> int:
        return len(self._tasks)

    def start_scheduler(self) -> None:
        if self._scheduler_task is None or self._scheduler_task.done():
            self._scheduler_task = asyncio.create_task(self._scheduler_loop(), name="project-scheduler")

    async def shutdown(self) -> None:
        """Stop working. Unfinished runs keep their state and go on when V.O.I.D. starts again."""
        self._stopping = True
        if self._scheduler_task is not None:
            self._scheduler_task.cancel()
            await asyncio.gather(self._scheduler_task, return_exceptions=True)
            self._scheduler_task = None
        tasks = list(self._tasks.values())
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def cancel_all(self) -> list[UUID]:
        tasks = dict(self._tasks)
        for t in tasks.values():
            t.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)
        return list(tasks)

    def cancel(self, run_id: UUID) -> bool:
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def start_run(
        self, *, principal_id: str, plan: ProjectPlan, approved: bool = False
    ) -> ProjectRunRecord:
        """Start one run. `approved` when the owner pressed the button or set the schedule: saving is part of it."""
        if plan.status is not ProjectStatus.ACTIVE:
            raise ProjectRunRejected(f"project {plan.name!r} is {plan.status.value}, not active")

        async def tx(s: AsyncSession) -> tuple[ProjectRunRecord, list[Event]]:
            locked = await project_repo.lock_plan(s, principal_id=principal_id, project_id=plan.id)
            if locked is None:
                raise ProjectRunRejected("project not found")
            if locked.status is not ProjectStatus.ACTIVE:
                raise ProjectRunRejected(f"project {locked.name!r} is {locked.status.value}, not active")
            if await project_repo.has_active_run(s, project_id=plan.id):
                raise ProjectRunRejected(
                    f"{locked.name} already has a run in progress. "
                    "Wait for it, or cancel it, instead of starting another."
                )
            run = await project_repo.create_project_run(
                s, principal_id=principal_id, plan=locked, approved=approved or owner_made(locked.nodes)
            )
            ev = await repo.append_event(
                s,
                EventType.PROJECT_RUN_STARTED,
                actor=ACTOR_VOID,
                correlation_id=run.id,
                payload={
                    "project_run_id": str(run.id),
                    "project_id": str(plan.id),
                    "project_name": locked.name,
                    "status": run.status.value,
                },
            )
            return run, [ev]

        run = await self._writer.write(tx)
        self._spawn(run.id, principal_id)
        return run

    async def resume_run(self, *, principal_id: str, run_id: UUID) -> ProjectRunRecord:
        """Resume a queued/running/crashed run from its last confirmed checkpoint."""
        async with self._writer.sm() as s:
            run = await project_repo.get_project_run(s, principal_id=principal_id, run_id=run_id)
        if run is None:
            raise ProjectRunRejected("project run not found")
        if run.status.terminal:
            raise ProjectRunRejected(f"project run is already {run.status.value}")
        if run.status is NodeStatus.WAITING_APPROVAL:
            raise ProjectRunRejected("project run is waiting for owner approval on a node")
        self._spawn(run.id, principal_id)
        return run

    async def approve_node(
        self, *, principal_id: str, run_id: UUID, node_id: str, approve: bool
    ) -> ProjectRunRecord:
        """Decide an approval-interrupt node. Approving resumes the DAG; denying fails the run."""

        async def tx(s: AsyncSession) -> tuple[ProjectRunRecord, list[Event]]:
            run = await project_repo.get_project_run(s, principal_id=principal_id, run_id=run_id)
            if run is None:
                raise ProjectRunRejected("project run not found")
            if run.status.terminal or run.status is not NodeStatus.WAITING_APPROVAL:
                raise ProjectRunRejected(f"project run is {run.status.value}, not waiting for approval")
            node = next((n for n in run.node_states if n.node_id == node_id), None)
            if node is None:
                raise ProjectRunRejected(f"node {node_id!r} not found in run")
            if node.status is not NodeStatus.WAITING_APPROVAL:
                raise ProjectRunRejected(f"node {node_id!r} is {node.status.value}, not waiting for approval")

            events: list[Event] = []
            if approve:
                # The steps after it read the research and review themselves, so nothing is copied here.
                await project_repo.update_checkpoint(
                    s,
                    run_id=run_id,
                    node_id=node_id,
                    status=NodeStatus.SUCCEEDED,
                    output_text=project_repo.OWNER_APPROVED,
                )
                await project_repo.set_run_status(s, run_id=run_id, status=NodeStatus.QUEUED)
                events.append(
                    await repo.append_event(
                        s,
                        EventType.PROJECT_NODE_UPDATED,
                        actor=principal_id,
                        correlation_id=run_id,
                        payload={
                            "project_run_id": str(run_id),
                            "node_id": node_id,
                            "status": NodeStatus.SUCCEEDED.value,
                        },
                    )
                )
            else:
                reason = "Owner denied approval interrupt"
                await project_repo.update_checkpoint(
                    s,
                    run_id=run_id,
                    node_id=node_id,
                    status=NodeStatus.FAILED,
                    error=reason,
                )
                await project_repo.set_run_status(s, run_id=run_id, status=NodeStatus.FAILED, error=reason)
                events.append(
                    await repo.append_event(
                        s,
                        EventType.PROJECT_RUN_FINISHED,
                        actor=principal_id,
                        correlation_id=run_id,
                        payload={
                            "project_run_id": str(run_id),
                            "status": NodeStatus.FAILED.value,
                            "error": reason,
                        },
                    )
                )
            updated = await project_repo.get_project_run(s, principal_id=principal_id, run_id=run_id)
            assert updated is not None
            return updated, events

        updated = await self._writer.write(tx)
        if approve:
            self._spawn(run_id, principal_id)
        return updated

    async def reclaim(self) -> int:
        """Resume unfinished runs that no worker holds: after a restart, or when a worker died."""
        async with self._writer.sm() as s:
            found = await project_repo.list_reclaimable_runs(s)
        reclaimable = [run for run in found if run.id not in self._tasks]
        for run in reclaimable:
            self._spawn(run.id, run.principal_id)
        return len(reclaimable)

    async def tick_schedules(self, *, now: Any = None) -> list[UUID]:
        """Single durable scheduler tick. Prevents overlapping runs of the same project."""
        current = now or utcnow()
        started: list[UUID] = []
        async with self._writer.sm() as s:
            due = await project_repo.due_schedules(s, now=current)

        for sched in due:
            next_at = next_weekly_run(
                timezone=sched.timezone,
                weekday=sched.weekday,
                hour=sched.hour,
                minute=sched.minute,
                after=current,
            )
            async with self._writer.sm() as s:
                plan = await project_repo.get_plan(
                    s, principal_id=sched.principal_id, project_id=sched.project_id
                )
                overlapping = await project_repo.has_active_run(s, project_id=sched.project_id)

            if plan is None or plan.status is not ProjectStatus.ACTIVE or overlapping:
                async with self._writer.sm.begin() as s:
                    await project_repo.advance_schedule(s, schedule_id=sched.id, next_run_at=next_at)
                continue

            try:
                # The owner set this schedule, so it does its work without waiting for another approval.
                run = await self.start_run(principal_id=sched.principal_id, plan=plan, approved=True)
            except ProjectRunRejected:
                async with self._writer.sm.begin() as s:
                    await project_repo.advance_schedule(s, schedule_id=sched.id, next_run_at=next_at)
                continue
            started.append(run.id)
            async with self._writer.sm.begin() as s:
                await project_repo.advance_schedule(
                    s, schedule_id=sched.id, next_run_at=next_at, last_run_id=run.id
                )
        return started

    async def _scheduler_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(SCHEDULER_POLL_S)
                await self.reclaim()
                await self.tick_schedules()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("project scheduler tick failed")

    def _spawn(self, run_id: UUID, principal_id: str) -> None:
        if self._stopping:
            return
        existing = self._tasks.get(run_id)
        if existing is not None and not existing.done():
            return
        task = asyncio.create_task(self._execute(run_id, principal_id), name=f"project-run-{run_id}")
        self._tasks[run_id] = task
        awake_for(task, "a project is running")
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))

    async def _keep_lease(self, run_id: UUID, work: asyncio.Task[None]) -> None:
        """A step can take minutes, far longer than a lease. If another worker has the run, stop this one."""
        while True:
            await asyncio.sleep(LEASE_SECONDS / 3)
            try:
                async with self._writer.sm.begin() as s:
                    held = await project_repo.acquire_lease(
                        s, run_id=run_id, worker_id=self._worker_id, lease_seconds=LEASE_SECONDS
                    )
            except Exception:
                log.exception("lease of project run %s not renewed; trying again", run_id)
                continue
            if not held:
                log.warning("project run %s is no longer ours", run_id)
                self._lease_lost.add(run_id)
                work.cancel()
                return

    async def _execute(self, run_id: UUID, principal_id: str) -> None:
        # Acquire PostgreSQL worker lease
        async with self._writer.sm.begin() as s:
            leased = await project_repo.acquire_lease(
                s, run_id=run_id, worker_id=self._worker_id, lease_seconds=LEASE_SECONDS
            )
        if not leased:
            return

        work = asyncio.current_task()
        assert work is not None
        lease = asyncio.create_task(self._keep_lease(run_id, work), name=f"project-lease-{run_id}")
        try:
            async with self._writer.sm() as s:
                run = await project_repo.get_project_run(s, principal_id=principal_id, run_id=run_id)
                if run is None or run.status.terminal:
                    return
                plan = await project_repo.get_plan(s, principal_id=principal_id, project_id=run.project_id)
                if plan is None:
                    await self._finish_run(run_id, NodeStatus.FAILED, error="project plan missing")
                    return

            ordered = validate_dag(plan.nodes, plan.edges)
            deps = dependencies_of(plan.edges)

            async with self._writer.sm.begin() as s:
                await project_repo.set_run_status(s, run_id=run_id, status=NodeStatus.RUNNING)

            outputs: dict[str, str] = {
                n.node_id: (n.output_text or "") for n in run.node_states if n.status is NodeStatus.SUCCEEDED
            }
            states = {n.node_id: n for n in run.node_states}

            for node in ordered:
                # Renew lease before each node
                async with self._writer.sm.begin() as s:
                    ok = await project_repo.acquire_lease(
                        s, run_id=run_id, worker_id=self._worker_id, lease_seconds=LEASE_SECONDS
                    )
                if not ok:
                    return

                cp = states.get(node.id)
                if cp is not None and cp.status is NodeStatus.SUCCEEDED:
                    # Confirmed checkpoint: never re-run!
                    continue

                # Gather upstream outputs as context. Approval nodes only say "Approved by owner." —
                # for artifacts, pull every prior agent/review output so the report has substance.
                upstream = self._upstream_context(node.id, deps, outputs, plan.nodes)

                if node.kind is NodeKind.APPROVAL:
                    if cp is not None and cp.output_text == project_repo.OWNER_APPROVED:
                        await self._set_node(run_id, node.id, NodeStatus.SUCCEEDED)
                        outputs[node.id] = project_repo.OWNER_APPROVED
                        continue
                    await self._pause_for_approval(run_id, node)
                    return

                result_text, artifact_path, err = await self._run_node(
                    run_id=run_id,
                    node=node,
                    upstream_context=upstream,
                    # An attempt cut off by a restart did not fail, so it does not count.
                    prior_attempts=(cp.attempts - (cp.status is NodeStatus.RUNNING)) if cp else 0,
                    request=report_request(plan.nodes),
                )
                if err is not None:
                    await self._finish_run(run_id, NodeStatus.FAILED, error=f"node {node.id}: {err}")
                    return

                outputs[node.id] = result_text
                if artifact_path:
                    async with self._writer.sm.begin() as s:
                        await project_repo.set_run_status(
                            s, run_id=run_id, status=NodeStatus.RUNNING, add_artifact=artifact_path
                        )

            await self._finish_run(run_id, NodeStatus.SUCCEEDED)
        except asyncio.CancelledError:
            if not self._stopping and run_id not in self._lease_lost:
                await asyncio.shield(self._finish_run(run_id, NodeStatus.CANCELLED, error="cancelled"))
            raise
        except Exception:
            log.exception("project run %s crashed", run_id)
            await self._finish_run(run_id, NodeStatus.FAILED, error="internal error")
        finally:
            lease.cancel()
            self._lease_lost.discard(run_id)
            async with self._writer.sm.begin() as s:
                await project_repo.release_lease(s, run_id=run_id, worker_id=self._worker_id)

    async def _pause_for_approval(self, run_id: UUID, node: ProjectNodeSpec) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            await project_repo.update_checkpoint(
                s, run_id=run_id, node_id=node.id, status=NodeStatus.WAITING_APPROVAL
            )
            await project_repo.set_run_status(s, run_id=run_id, status=NodeStatus.WAITING_APPROVAL)
            await project_repo.release_lease(s, run_id=run_id, worker_id=self._worker_id)
            ev = await repo.append_event(
                s,
                EventType.PROJECT_NODE_UPDATED,
                actor=ACTOR_VOID,
                correlation_id=run_id,
                payload={
                    "project_run_id": str(run_id),
                    "node_id": node.id,
                    "status": NodeStatus.WAITING_APPROVAL.value,
                },
            )
            return None, [ev]

        await self._writer.write(tx)

    @staticmethod
    def _upstream_context(
        node_id: str,
        deps: dict[str, list[str]],
        outputs: dict[str, str],
        nodes: list[ProjectNodeSpec],
    ) -> str:
        """Text earlier steps produced for this node. Artifacts need agent briefs, not approval stubs."""
        kinds = {n.id: n.kind for n in nodes}
        seen: set[str] = set()
        ordered: list[str] = []

        def walk(nid: str) -> None:
            for dep in deps.get(nid, []):
                if dep in seen:
                    continue
                seen.add(dep)
                walk(dep)
                text = (outputs.get(dep) or "").strip()
                if not text:
                    continue
                if kinds.get(dep) is NodeKind.APPROVAL and len(text) < 80:
                    continue
                ordered.append(f"## {dep}\n\n{text}")

        walk(node_id)
        if ordered:
            return "\n\n".join(ordered)
        # Fallback: any non-empty prior agent output in the run.
        extras = [
            f"## {nid}\n\n{text}"
            for nid, text in outputs.items()
            if text.strip() and kinds.get(nid) is NodeKind.AGENT
        ]
        return "\n\n".join(extras)

    async def _run_node(
        self,
        *,
        run_id: UUID,
        node: ProjectNodeSpec,
        upstream_context: str,
        prior_attempts: int,
        request: str | None = None,
    ) -> tuple[str, str | None, str | None]:
        """Execute one non-approval node with bounded retries and effect-ledger idempotency."""
        if node.kind in (NodeKind.ARTIFACT, NodeKind.NOTIFY):
            return await self._run_effect_node(run_id=run_id, node=node, upstream_context=upstream_context)

        # AGENT node: bounded retries on transient failure
        max_attempts = 1 + node.max_retries
        last_err = "unknown error"
        depth, online, clean_prompt = parse_task_marker(node.prompt)
        profile = DEPTH_PROFILE.get(depth or "", None)
        timeout_s = int(profile["timeout"]) if profile else MAX_NODE_TIMEOUT_S
        steps = int(profile["steps"]) if profile else 6
        tools = set() if online is False else ONLINE_TOOLS
        model = await self._pick_model(depth)
        # A report is written part by part from pages that were read, when the runtime can do that.
        compose = getattr(self._runtime, "compose", None) if request else None
        writes = callable(compose) and node.id in ("research", "review")
        if writes:
            timeout_s = _DOCUMENT_TIMEOUT_S[depth or "deep"]
            model = await self._pick_model(None, first=_WRITER)
        for attempt in range(prior_attempts + 1, max_attempts + 1):
            await self._set_node(run_id, node.id, NodeStatus.RUNNING, attempts=attempt)
            prompt = clean_prompt if not upstream_context else f"{clean_prompt}\n\n{upstream_context}"
            try:
                out_chunks: list[str] = []
                async with asyncio.timeout(timeout_s) as limit:
                    if writes and compose is not None:
                        stream = compose(
                            model=model,
                            request=request,
                            size=depth or "deep",
                            online=online is not False,
                            key=f"run-{run_id}",
                            stage="research" if node.id == "research" else "write",
                        )
                    else:
                        stream = self._runtime.stream(
                            session_ref=f"project-run-{run_id}-{node.id}",
                            model=model,
                            text=prompt,
                            reasoning=True,
                            allowed_tools=tools,
                            extra_instruction=f"You are executing project step '{node.title}'.",
                            max_steps=steps,
                        )
                    stage: ToolStarted | None = None
                    async with reading(stream) as chunks:
                        async for chunk in chunks:
                            if stage is not None and not isinstance(chunk, Delta):
                                over = ToolFinished(stage.call_id, stage.tool, stage.label, True)
                                await self._show_step(run_id, node.id, over)
                                stage = None
                            if isinstance(chunk, Delta):
                                out_chunks.append(chunk.text)
                            elif isinstance(chunk, Stage) and writes:
                                move_on(limit, timeout_s)
                                stage = ToolStarted(uuid4().hex, "write_part", chunk.label)
                                await self._show_step(run_id, node.id, stage)
                            elif isinstance(chunk, ToolStarted | ToolFinished):
                                await self._show_step(run_id, node.id, chunk)
                            elif isinstance(chunk, Completed):
                                text = chunk.text or "".join(out_chunks)
                                await self._set_node(
                                    run_id, node.id, NodeStatus.SUCCEEDED, attempts=attempt, output_text=text
                                )
                                return text, None, None
                last_err = "runtime finished without completion"
            except TimeoutError:
                last_err = stood_still(timeout_s)
            except (RuntimeUnavailable, RuntimeError_) as e:
                last_err = str(e)
            await self._set_node(run_id, node.id, NodeStatus.FAILED, attempts=attempt, error=last_err)
        return "", None, last_err

    async def _show_step(self, run_id: UUID, node_id: str, chunk: ToolStarted | ToolFinished) -> None:
        """What a running task does now, for the task card. Nothing depends on these events."""
        payload: dict[str, Any] = {
            "project_run_id": str(run_id),
            "node_id": node_id,
            "call_id": chunk.call_id,
            "tool": chunk.tool,
        }
        if isinstance(chunk, ToolStarted):
            payload |= {"state": "running", "label": chunk.label, "target": chunk.target}
        else:
            payload |= {"state": "done" if chunk.verified else "failed", "summary": chunk.summary}
            if sources := chunk.detail.get("sources"):
                payload["sources"] = sources[:8]

        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            ev = await repo.append_event(
                s, EventType.PROJECT_STEP, actor=ACTOR_VOID, correlation_id=run_id, payload=payload
            )
            return None, [ev]

        await self._writer.write(tx)

    async def _pick_model(self, depth: str | None, first: str = "") -> str:
        """The owner's pick for this work, else a stronger model for deeper research, else the best one here."""
        profile = DEPTH_PROFILE.get(depth or "")
        work = "documents" if first or not profile else str(profile["work"])
        allows = getattr(self._runtime, "allows", None)
        if not callable(allows):
            allowed = getattr(self._runtime, "_allowed", None)
            wanted = [*([first] if first else []), *(profile["models"] if profile else [])]
            return next((m for m in wanted if allowed is None or m in allowed), self.default_model)
        best = getattr(self._runtime, "model_for", None)
        try:
            mine = f"ollama/{(await asyncio.to_thread(load_choices)).get(work, '')}"
            for model in (mine, first, *(profile["models"] if profile else ())):
                if model and await allows(model):
                    return str(model)
            if first or profile:
                return str(await best(work)) if callable(best) else self.default_model
        except Exception:
            log.debug("no model could be picked for this task", exc_info=True)
        return self.default_model

    async def _run_effect_node(
        self, *, run_id: UUID, node: ProjectNodeSpec, upstream_context: str
    ) -> tuple[str, str | None, str | None]:
        """Effect-ledger guarded node: idempotent on CONFIRMED, never auto-retried on UNCERTAIN."""
        idem_key = f"{run_id}:{node.id}:{node.effect_key or node.kind.value}"
        async with self._writer.sm() as s:
            existing = await project_repo.get_effect_by_key(s, idem_key)

        if existing is not None:
            if existing.status is EffectStatus.CONFIRMED:
                await self._set_node(run_id, node.id, NodeStatus.SUCCEEDED, output_text=existing.summary)
                return existing.summary, None, None
            if existing.status is EffectStatus.UNCERTAIN:
                msg = (
                    f"uncertain external side effect ({idem_key}); "
                    "automatic retry is disabled to prevent double sends"
                )
                await self._set_node(run_id, node.id, NodeStatus.FAILED, error=msg)
                return "", None, msg

        await self._set_node(run_id, node.id, NodeStatus.RUNNING, attempts=1)
        async with self._writer.sm.begin() as s:
            await project_repo.record_effect(
                s,
                run_id=run_id,
                node_id=node.id,
                idempotency_key=idem_key,
                effect_kind=node.kind.value,
                status=EffectStatus.PENDING,
                summary=f"starting {node.title}",
            )

        if node.kind is NodeKind.ARTIFACT:
            title = (node.prompt or node.title).strip() or "Project report"
            body = upstream_context.strip()
            stub = body.lower() in {"approved by owner.", "approved by owner", "approved.", ""}
            if stub or len(body) < 120:
                # Last resort: reload the run and take every substantial succeeded node output.
                from void.persistence.tables import ProjectRunRow

                async with self._writer.sm() as s:
                    row = await s.get(ProjectRunRow, run_id)
                    live = (
                        await project_repo.get_project_run(s, principal_id=row.principal_id, run_id=run_id)
                        if row is not None
                        else None
                    )
                if live is not None:
                    skip = {"approved by owner.", "approved by owner", "approved."}
                    chunks = [
                        f"## {n.node_id}\n\n{(n.output_text or '').strip()}"
                        for n in live.node_states
                        if n.status is NodeStatus.SUCCEEDED
                        and len((n.output_text or "").strip()) >= 80
                        and not (n.output_text or "").strip().lower().startswith("wrote artifact")
                        and (n.output_text or "").strip().lower() not in skip
                    ]
                    if chunks:
                        body = "\n\n".join(chunks)
            # Every format holds the finished report. The notes of the steps before it say the same again.
            body = final_text(body)
            if not body.strip():
                msg = "there is no report text to save: the steps before this one wrote nothing"
                await self._set_node(run_id, node.id, NodeStatus.FAILED, error=msg)
                return "", None, msg
            name = await self._name_of(run_id)
            try:
                rel = await asyncio.to_thread(
                    self._write_saved_file, run_id, name, node.effect_key or "write_report", title, body
                )
            except Exception as e:
                log.exception("could not save %s", node.effect_key)
                msg = f"the file could not be made: {str(e)[:200] or type(e).__name__}"
                async with self._writer.sm.begin() as s:
                    await project_repo.record_effect(
                        s,
                        run_id=run_id,
                        node_id=node.id,
                        idempotency_key=idem_key,
                        effect_kind="artifact",
                        status=EffectStatus.FAILED,
                        summary=msg,
                    )
                await self._set_node(run_id, node.id, NodeStatus.FAILED, error=msg)
                return "", None, msg
            summary = f"Wrote artifact {rel} ({len(body)} chars)"
            async with self._writer.sm.begin() as s:
                await project_repo.record_effect(
                    s,
                    run_id=run_id,
                    node_id=node.id,
                    idempotency_key=idem_key,
                    effect_kind="artifact",
                    status=EffectStatus.CONFIRMED,
                    summary=summary,
                )
            await self._set_node(
                run_id, node.id, NodeStatus.SUCCEEDED, attempts=1, output_text=summary, artifact_path=rel
            )
            return summary, rel, None

        # NOTIFY node
        summary = node.prompt or f"Completed {node.title}"
        async with self._writer.sm.begin() as s:
            await project_repo.record_effect(
                s,
                run_id=run_id,
                node_id=node.id,
                idempotency_key=idem_key,
                effect_kind="notify",
                status=EffectStatus.CONFIRMED,
                summary=summary,
            )
        await self._set_node(run_id, node.id, NodeStatus.SUCCEEDED, attempts=1, output_text=summary)
        return summary, None, None

    async def _name_of(self, run_id: UUID) -> str:
        async with self._writer.sm() as s:
            return await project_repo.name_of_run(s, run_id) or "Report"

    def _write_saved_file(self, run_id: UUID, name: str, effect_key: str, title: str, body: str) -> str:
        """Make the file in the format the task asks for, in the task's own folder, and return its path."""
        kind = _SAVED_AS.get(effect_key, "page")
        kept = make.recall(self._workspace_dir, f"run-{run_id}")
        story = kept[0] if kept is not None else make.from_text(title, body, name)
        folder = re.sub(r"\s+", " ", re.sub(r"[^\w \-]", " ", name)).strip()[:60].strip() or "Report"
        called = f"{story.title[:64].strip()} {datetime.now():%Y-%m-%d}"
        dest = new_file(self._workspace_dir, f"projects/{folder}", called, make.FORMATS[kind][0])
        if not make.write(dest, kind, story):
            raise RuntimeError("it did not open again after it was saved")
        return dest.relative_to(self._workspace_dir).as_posix()

    async def _set_node(
        self,
        run_id: UUID,
        node_id: str,
        status: NodeStatus,
        *,
        attempts: int | None = None,
        output_text: str | None = None,
        artifact_path: str | None = None,
        error: str | None = None,
    ) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            await project_repo.update_checkpoint(
                s,
                run_id=run_id,
                node_id=node_id,
                status=status,
                attempts=attempts,
                output_text=output_text,
                artifact_path=artifact_path,
                error=error,
            )
            ev = await repo.append_event(
                s,
                EventType.PROJECT_NODE_UPDATED,
                actor=ACTOR_VOID,
                correlation_id=run_id,
                payload={
                    "project_run_id": str(run_id),
                    "node_id": node_id,
                    "status": status.value,
                },
            )
            return None, [ev]

        await self._writer.write(tx)

    async def _finish_run(self, run_id: UUID, status: NodeStatus, *, error: str | None = None) -> None:
        async def tx(s: AsyncSession) -> tuple[None, list[Event]]:
            changed = await project_repo.set_run_status(s, run_id=run_id, status=status, error=error)
            if not changed:
                return None, []
            payload: dict[str, Any] = {"project_run_id": str(run_id), "status": status.value}
            if error:
                payload["error"] = error
            ev = await repo.append_event(
                s,
                EventType.PROJECT_RUN_FINISHED,
                actor=ACTOR_VOID,
                correlation_id=run_id,
                payload=payload,
            )
            return None, [ev]

        await self._writer.write(tx)
