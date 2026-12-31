"""PostgreSQL persistence for durable projects: plans, runs, leases, checkpoints, effect ledger, schedules."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from void.domain.models import (
    EffectLedgerEntry,
    EffectStatus,
    NodeKind,
    NodeStatus,
    ProjectEdgeSpec,
    ProjectNodeSpec,
    ProjectNodeState,
    ProjectPlan,
    ProjectRunRecord,
    ProjectSchedule,
    ProjectStatus,
    utcnow,
)
from void.persistence.tables import (
    EffectLedgerRow,
    ProjectCheckpointRow,
    ProjectPlanRow,
    ProjectRunRow,
    ProjectScheduleRow,
)

MAX_NODE_OUTPUT_CHARS = 40_000
OWNER_APPROVED = "Approved by owner."


def _plan(row: ProjectPlanRow) -> ProjectPlan:
    return ProjectPlan(
        id=row.id,
        principal_id=row.principal_id,
        name=row.name,
        version=row.version,
        description=row.description,
        nodes=[ProjectNodeSpec.model_validate(n) for n in row.nodes],
        edges=[ProjectEdgeSpec.model_validate(e) for e in row.edges],
        status=ProjectStatus(row.status),
        autostart=row.autostart,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _node_state(row: ProjectCheckpointRow) -> ProjectNodeState:
    return ProjectNodeState(
        node_id=row.node_id,
        kind=NodeKind(row.kind),
        title=row.title,
        status=NodeStatus(row.status),
        attempts=row.attempts,
        output_text=row.output_text,
        artifact_path=row.artifact_path,
        error=row.error,
        updated_at=row.updated_at,
    )


def _effect(row: EffectLedgerRow) -> EffectLedgerEntry:
    return EffectLedgerEntry(
        id=row.id,
        project_run_id=row.project_run_id,
        node_id=row.node_id,
        idempotency_key=row.idempotency_key,
        effect_kind=row.effect_kind,
        status=EffectStatus(row.status),
        summary=row.summary,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _schedule(row: ProjectScheduleRow) -> ProjectSchedule:
    return ProjectSchedule(
        id=row.id,
        project_id=row.project_id,
        principal_id=row.principal_id,
        timezone=row.timezone,
        weekday=row.weekday,
        hour=row.hour,
        minute=row.minute,
        enabled=row.enabled,
        next_run_at=row.next_run_at,
        last_run_id=row.last_run_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def _hydrate_run(s: AsyncSession, row: ProjectRunRow) -> ProjectRunRecord:
    return (await _hydrate_runs(s, [row]))[0]


async def _hydrate_runs(s: AsyncSession, rows: list[ProjectRunRow]) -> list[ProjectRunRecord]:
    """Steps and effects of all these runs in two queries, however many runs there are."""
    ids = [r.id for r in rows]
    steps: dict[UUID, list[ProjectCheckpointRow]] = {i: [] for i in ids}
    effects: dict[UUID, list[EffectLedgerRow]] = {i: [] for i in ids}
    if ids:
        for cp in await s.scalars(
            select(ProjectCheckpointRow)
            .where(ProjectCheckpointRow.project_run_id.in_(ids))
            .order_by(ProjectCheckpointRow.node_id)
        ):
            steps[cp.project_run_id].append(cp)
        for eff in await s.scalars(
            select(EffectLedgerRow)
            .where(EffectLedgerRow.project_run_id.in_(ids))
            .order_by(EffectLedgerRow.created_at)
        ):
            effects[eff.project_run_id].append(eff)
    return [_run(r, steps[r.id], effects[r.id]) for r in rows]


def _run(
    row: ProjectRunRow, cp_rows: list[ProjectCheckpointRow], eff_rows: list[EffectLedgerRow]
) -> ProjectRunRecord:
    return ProjectRunRecord(
        id=row.id,
        project_id=row.project_id,
        project_version=row.project_version,
        principal_id=row.principal_id,
        status=NodeStatus(row.status),
        lease_owner=row.lease_owner,
        lease_expires_at=row.lease_expires_at,
        node_states=[_node_state(r) for r in cp_rows],
        effects=[_effect(e) for e in eff_rows],
        artifacts=list(row.artifacts),
        error=row.error,
        created_at=row.created_at,
        started_at=row.started_at,
        ended_at=row.ended_at,
    )


async def create_plan(
    s: AsyncSession,
    *,
    principal_id: str,
    name: str,
    description: str,
    nodes: list[ProjectNodeSpec],
    edges: list[ProjectEdgeSpec],
    autostart: bool = False,
) -> ProjectPlan:
    highest = await s.scalar(
        select(func.max(ProjectPlanRow.version)).where(
            ProjectPlanRow.principal_id == principal_id,
            ProjectPlanRow.name == name,
        )
    )
    now = utcnow()
    row = ProjectPlanRow(
        id=uuid4(),
        principal_id=principal_id,
        name=name,
        version=int(highest or 0) + 1,
        description=description,
        nodes=[n.model_dump(mode="json") for n in nodes],
        edges=[e.model_dump(mode="json") for e in edges],
        status=ProjectStatus.DRAFT.value,
        autostart=autostart,
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _plan(row)


async def get_plan(s: AsyncSession, *, principal_id: str, project_id: UUID) -> ProjectPlan | None:
    row = await s.get(ProjectPlanRow, project_id)
    if row is None or row.principal_id != principal_id:
        return None
    return _plan(row)


async def list_plans(s: AsyncSession, *, principal_id: str, limit: int = 100) -> list[ProjectPlan]:
    rows = await s.scalars(
        select(ProjectPlanRow)
        .where(ProjectPlanRow.principal_id == principal_id)
        .order_by(ProjectPlanRow.name, ProjectPlanRow.version.desc())
        .limit(max(1, min(limit, 500)))
    )
    return [_plan(r) for r in rows]


async def update_draft_plan(
    s: AsyncSession,
    *,
    principal_id: str,
    project_id: UUID,
    description: str | None = None,
    nodes: list[ProjectNodeSpec] | None = None,
    edges: list[ProjectEdgeSpec] | None = None,
    autostart: bool | None = None,
) -> ProjectPlan | None:
    """Editable draft revisions only; active/paused/archived plans cannot be mutated."""
    row = await s.scalar(
        select(ProjectPlanRow)
        .where(ProjectPlanRow.id == project_id, ProjectPlanRow.principal_id == principal_id)
        .with_for_update()
    )
    if row is None:
        return None
    if row.status != ProjectStatus.DRAFT.value:
        raise ValueError(f"cannot edit a project plan that is {row.status}")
    if description is not None:
        row.description = description
    if nodes is not None:
        row.nodes = [n.model_dump(mode="json") for n in nodes]
    if edges is not None:
        row.edges = [e.model_dump(mode="json") for e in edges]
    if autostart is not None:
        row.autostart = autostart
    row.updated_at = utcnow()
    await s.flush()
    return _plan(row)


async def set_plan_status(
    s: AsyncSession, *, principal_id: str, project_id: UUID, status: ProjectStatus
) -> ProjectPlan | None:
    row = await s.scalar(
        select(ProjectPlanRow)
        .where(ProjectPlanRow.id == project_id, ProjectPlanRow.principal_id == principal_id)
        .with_for_update()
    )
    if row is None:
        return None
    row.status = status.value
    row.updated_at = utcnow()
    await s.flush()
    return _plan(row)


async def create_project_run(
    s: AsyncSession, *, principal_id: str, plan: ProjectPlan, approved: bool = False
) -> ProjectRunRecord:
    """`approved` when the owner started or scheduled the run: its approval steps are answered beforehand."""
    now = utcnow()
    run_id = uuid4()
    row = ProjectRunRow(
        id=run_id,
        project_id=plan.id,
        project_version=plan.version,
        principal_id=principal_id,
        status=NodeStatus.QUEUED.value,
        lease_owner=None,
        lease_expires_at=None,
        artifacts=[],
        error=None,
        created_at=now,
        started_at=None,
        ended_at=None,
    )
    s.add(row)
    await s.flush()
    for node in plan.nodes:
        s.add(
            ProjectCheckpointRow(
                project_run_id=run_id,
                node_id=node.id,
                kind=node.kind.value,
                title=node.title,
                status=NodeStatus.QUEUED.value,
                attempts=0,
                output_text=OWNER_APPROVED if approved and node.kind is NodeKind.APPROVAL else None,
                artifact_path=None,
                error=None,
                updated_at=now,
            )
        )
    await s.flush()
    return await _hydrate_run(s, row)


async def get_project_run(s: AsyncSession, *, principal_id: str, run_id: UUID) -> ProjectRunRecord | None:
    row = await s.get(ProjectRunRow, run_id)
    if row is None or row.principal_id != principal_id:
        return None
    return await _hydrate_run(s, row)


async def name_of_run(s: AsyncSession, run_id: UUID) -> str | None:
    return await s.scalar(
        select(ProjectPlanRow.name)
        .join(ProjectRunRow, ProjectRunRow.project_id == ProjectPlanRow.id)
        .where(ProjectRunRow.id == run_id)
    )


async def list_project_runs(
    s: AsyncSession, *, principal_id: str, project_id: UUID | None = None, limit: int = 100
) -> list[ProjectRunRecord]:
    q = (
        select(ProjectRunRow)
        .where(ProjectRunRow.principal_id == principal_id)
        .order_by(ProjectRunRow.created_at.desc())
        .limit(max(1, min(limit, 500)))
    )
    if project_id is not None:
        q = q.where(ProjectRunRow.project_id == project_id)
    return await _hydrate_runs(s, list(await s.scalars(q)))


async def lock_plan(s: AsyncSession, *, principal_id: str, project_id: UUID) -> ProjectPlan | None:
    """Lock a plan row so two starts cannot both see an idle project."""
    row = await s.scalar(
        select(ProjectPlanRow)
        .where(ProjectPlanRow.id == project_id, ProjectPlanRow.principal_id == principal_id)
        .with_for_update()
    )
    if row is None:
        return None
    return _plan(row)


async def has_active_run(s: AsyncSession, *, project_id: UUID) -> bool:
    """Overlap prevention for starts, chat re-runs, and the durable scheduler."""
    active = [NodeStatus.QUEUED.value, NodeStatus.RUNNING.value, NodeStatus.WAITING_APPROVAL.value]
    found = await s.scalar(
        select(ProjectRunRow.id)
        .where(ProjectRunRow.project_id == project_id, ProjectRunRow.status.in_(active))
        .limit(1)
    )
    return found is not None


async def acquire_lease(s: AsyncSession, *, run_id: UUID, worker_id: str, lease_seconds: int = 30) -> bool:
    """Acquire or renew a PostgreSQL worker lease. Only succeeds if unleased, owned by us, or expired."""
    now = utcnow()
    expires = now + timedelta(seconds=lease_seconds)
    terminal = [st.value for st in NodeStatus if st.terminal]
    res = await s.execute(
        update(ProjectRunRow)
        .where(
            ProjectRunRow.id == run_id,
            ProjectRunRow.status.not_in(terminal),
            or_(
                ProjectRunRow.lease_owner.is_(None),
                ProjectRunRow.lease_owner == worker_id,
                ProjectRunRow.lease_expires_at < now,
            ),
        )
        .values(lease_owner=worker_id, lease_expires_at=expires)
    )
    return bool(res.rowcount)  # type: ignore[attr-defined]


async def release_lease(s: AsyncSession, *, run_id: UUID, worker_id: str) -> None:
    await s.execute(
        update(ProjectRunRow)
        .where(ProjectRunRow.id == run_id, ProjectRunRow.lease_owner == worker_id)
        .values(lease_owner=None, lease_expires_at=None)
    )


async def list_reclaimable_runs(s: AsyncSession) -> list[ProjectRunRecord]:
    """Runs that are queued/running with no active lease (or an expired lease after a crash)."""
    now = utcnow()
    rows = list(
        await s.scalars(
            select(ProjectRunRow).where(
                ProjectRunRow.status.in_([NodeStatus.QUEUED.value, NodeStatus.RUNNING.value]),
                or_(ProjectRunRow.lease_expires_at.is_(None), ProjectRunRow.lease_expires_at < now),
            )
        )
    )
    return [await _hydrate_run(s, r) for r in rows]


async def set_run_status(
    s: AsyncSession,
    *,
    run_id: UUID,
    status: NodeStatus,
    error: str | None = None,
    add_artifact: str | None = None,
) -> bool:
    row = await s.get(ProjectRunRow, run_id)
    if row is None or NodeStatus(row.status).terminal:
        return False
    now = utcnow()
    row.status = status.value
    if status is NodeStatus.RUNNING and row.started_at is None:
        row.started_at = now
    if status.terminal:
        row.ended_at = now
        row.lease_owner = None
        row.lease_expires_at = None
    if error is not None:
        row.error = error[:2000]
    if add_artifact is not None and add_artifact not in row.artifacts:
        row.artifacts = [*row.artifacts, add_artifact]
    await s.flush()
    return True


async def cancel_open_checkpoints(s: AsyncSession, *, run_id: UUID) -> None:
    """A cancelled run must not keep an approval button that can start work again."""
    open_status = [
        NodeStatus.QUEUED.value,
        NodeStatus.RUNNING.value,
        NodeStatus.WAITING_APPROVAL.value,
    ]
    await s.execute(
        update(ProjectCheckpointRow)
        .where(ProjectCheckpointRow.project_run_id == run_id, ProjectCheckpointRow.status.in_(open_status))
        .values(status=NodeStatus.CANCELLED.value, error="cancelled", updated_at=utcnow())
    )


async def update_checkpoint(
    s: AsyncSession,
    *,
    run_id: UUID,
    node_id: str,
    status: NodeStatus,
    attempts: int | None = None,
    output_text: str | None = None,
    artifact_path: str | None = None,
    error: str | None = None,
) -> ProjectNodeState | None:
    row = await s.get(ProjectCheckpointRow, (run_id, node_id))
    if row is None:
        return None
    row.status = status.value
    if attempts is not None:
        row.attempts = attempts
    if output_text is not None:
        row.output_text = output_text[:MAX_NODE_OUTPUT_CHARS]
    if artifact_path is not None:
        row.artifact_path = artifact_path
    if error is not None:
        row.error = error[:2000]
    row.updated_at = utcnow()
    await s.flush()
    return _node_state(row)


async def get_effect_by_key(s: AsyncSession, idempotency_key: str) -> EffectLedgerEntry | None:
    row = await s.scalar(select(EffectLedgerRow).where(EffectLedgerRow.idempotency_key == idempotency_key))
    return _effect(row) if row is not None else None


async def record_effect(
    s: AsyncSession,
    *,
    run_id: UUID,
    node_id: str,
    idempotency_key: str,
    effect_kind: str,
    status: EffectStatus,
    summary: str,
) -> EffectLedgerEntry:
    existing = await s.scalar(
        select(EffectLedgerRow).where(EffectLedgerRow.idempotency_key == idempotency_key)
    )
    now = utcnow()
    if existing is not None:
        existing.status = status.value
        existing.summary = summary[:1000]
        existing.updated_at = now
        await s.flush()
        return _effect(existing)
    row = EffectLedgerRow(
        id=uuid4(),
        project_run_id=run_id,
        node_id=node_id,
        idempotency_key=idempotency_key,
        effect_kind=effect_kind,
        status=status.value,
        summary=summary[:1000],
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _effect(row)


async def create_schedule(
    s: AsyncSession,
    *,
    principal_id: str,
    project_id: UUID,
    timezone: str,
    weekday: int,
    hour: int,
    minute: int,
    enabled: bool,
    next_run_at: datetime,
) -> ProjectSchedule:
    now = utcnow()
    row = ProjectScheduleRow(
        id=uuid4(),
        project_id=project_id,
        principal_id=principal_id,
        timezone=timezone,
        weekday=weekday,
        hour=hour,
        minute=minute,
        enabled=enabled,
        next_run_at=next_run_at,
        last_run_id=None,
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _schedule(row)


async def list_schedules(
    s: AsyncSession, *, principal_id: str, project_id: UUID | None = None
) -> list[ProjectSchedule]:
    q = select(ProjectScheduleRow).where(ProjectScheduleRow.principal_id == principal_id)
    if project_id is not None:
        q = q.where(ProjectScheduleRow.project_id == project_id)
    rows = await s.scalars(q.order_by(ProjectScheduleRow.created_at.desc()))
    return [_schedule(r) for r in rows]


async def toggle_schedule(
    s: AsyncSession, *, principal_id: str, schedule_id: UUID, enabled: bool, next_run_at: datetime
) -> ProjectSchedule | None:
    row = await s.get(ProjectScheduleRow, schedule_id)
    if row is None or row.principal_id != principal_id:
        return None
    row.enabled = enabled
    row.next_run_at = next_run_at
    row.updated_at = utcnow()
    await s.flush()
    return _schedule(row)


async def due_schedules(s: AsyncSession, *, now: datetime) -> list[ProjectSchedule]:
    rows = await s.scalars(
        select(ProjectScheduleRow).where(
            ProjectScheduleRow.enabled.is_(True),
            ProjectScheduleRow.next_run_at <= now,
        )
    )
    return [_schedule(r) for r in rows]


async def advance_schedule(
    s: AsyncSession, *, schedule_id: UUID, next_run_at: datetime, last_run_id: UUID | None = None
) -> None:
    values: dict[str, Any] = {"next_run_at": next_run_at, "updated_at": utcnow()}
    if last_run_id is not None:
        values["last_run_id"] = last_run_id
    await s.execute(update(ProjectScheduleRow).where(ProjectScheduleRow.id == schedule_id).values(**values))
