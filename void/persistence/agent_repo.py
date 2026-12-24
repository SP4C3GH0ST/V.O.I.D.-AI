"""PostgreSQL persistence for agent definitions and runs. Definitions are immutable once created."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from void.agents.factory import ProposalSpec
from void.domain.models import (
    AgentDefinition,
    AgentLifecycle,
    AgentRunRecord,
    AgentStatus,
    RunStatus,
    utcnow,
)
from void.persistence.tables import AgentDefinitionRow, AgentRunRow

MAX_OUTPUT_CHARS = 60_000


def _definition(row: AgentDefinitionRow) -> AgentDefinition:
    return AgentDefinition(
        id=row.id,
        principal_id=row.principal_id,
        name=row.name,
        version=row.version,
        purpose=row.purpose,
        instruction=row.instruction,
        model_policy_id=row.model_policy_id,
        model=row.model,
        tool_allowlist=list(row.tool_allowlist),
        memory_scopes=list(row.memory_scopes),
        timeout_seconds=row.timeout_seconds,
        max_steps=row.max_steps,
        max_children=row.max_children,
        cost_budget_usd=row.cost_budget_usd,
        lifecycle=AgentLifecycle(row.lifecycle),
        status=AgentStatus(row.status),
        created_by=row.created_by,
        approved_at=row.approved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _run(row: AgentRunRow) -> AgentRunRecord:
    return AgentRunRecord(
        id=row.id,
        definition_id=row.definition_id,
        definition_version=row.definition_version,
        principal_id=row.principal_id,
        parent_run_id=row.parent_run_id,
        status=RunStatus(row.status),
        model=row.model,
        input_text=row.input_text,
        output_text=row.output_text,
        error=row.error,
        usage=row.usage,
        depth=row.depth,
        created_at=row.created_at,
        started_at=row.started_at,
        ended_at=row.ended_at,
    )


async def create_definition(
    s: AsyncSession,
    *,
    principal_id: str,
    created_by: str,
    spec: ProposalSpec,
    default_model: str,
) -> AgentDefinition:
    """Store a new draft version. The next version number is per (principal, name); content never edits."""
    highest = await s.scalar(
        select(func.max(AgentDefinitionRow.version)).where(
            AgentDefinitionRow.principal_id == principal_id,
            AgentDefinitionRow.name == spec.name,
        )
    )
    now = utcnow()
    row = AgentDefinitionRow(
        id=uuid4(),
        principal_id=principal_id,
        name=spec.name,
        version=int(highest or 0) + 1,
        purpose=spec.purpose,
        instruction=spec.instruction,
        model_policy_id=spec.model_policy_id,
        model=spec.model or default_model,
        tool_allowlist=list(spec.tool_allowlist),
        memory_scopes=list(spec.memory_scopes),
        timeout_seconds=spec.timeout_seconds,
        max_steps=spec.max_steps,
        max_children=spec.max_children,
        cost_budget_usd=spec.cost_budget_usd,
        lifecycle=spec.lifecycle.value,
        status=AgentStatus.DRAFT.value,
        created_by=created_by,
        approved_at=None,
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _definition(row)


async def get_definition(
    s: AsyncSession, *, principal_id: str, definition_id: UUID
) -> AgentDefinition | None:
    row = await s.get(AgentDefinitionRow, definition_id)
    if row is None or row.principal_id != principal_id:
        return None
    return _definition(row)


async def list_definitions(s: AsyncSession, *, principal_id: str, limit: int = 100) -> list[AgentDefinition]:
    rows = await s.scalars(
        select(AgentDefinitionRow)
        .where(AgentDefinitionRow.principal_id == principal_id)
        .order_by(AgentDefinitionRow.name, AgentDefinitionRow.version.desc())
        .limit(max(1, min(limit, 500)))
    )
    return [_definition(r) for r in rows]


async def set_definition_status(
    s: AsyncSession,
    *,
    principal_id: str,
    definition_id: UUID,
    status: AgentStatus,
) -> AgentDefinition | None:
    """Move lifecycle status only. Content fields are immutable, so no other update path exists."""
    row = await s.scalar(
        select(AgentDefinitionRow)
        .where(AgentDefinitionRow.id == definition_id, AgentDefinitionRow.principal_id == principal_id)
        .with_for_update()
    )
    if row is None:
        return None
    row.status = status.value
    row.updated_at = utcnow()
    if status is AgentStatus.ACTIVE and row.approved_at is None:
        row.approved_at = row.updated_at
    await s.flush()
    return _definition(row)


async def create_agent_run(
    s: AsyncSession,
    *,
    principal_id: str,
    definition: AgentDefinition,
    model: str,
    input_text: str,
    parent_run_id: UUID | None = None,
    depth: int = 0,
) -> AgentRunRecord:
    row = AgentRunRow(
        id=uuid4(),
        definition_id=definition.id,
        definition_version=definition.version,
        principal_id=principal_id,
        parent_run_id=parent_run_id,
        status=RunStatus.QUEUED.value,
        model=model,
        input_text=input_text,
        output_text=None,
        error=None,
        usage=None,
        depth=depth,
        created_at=utcnow(),
        started_at=None,
        ended_at=None,
    )
    s.add(row)
    await s.flush()
    return _run(row)


async def get_agent_run(s: AsyncSession, *, principal_id: str, run_id: UUID) -> AgentRunRecord | None:
    row = await s.get(AgentRunRow, run_id)
    if row is None or row.principal_id != principal_id:
        return None
    return _run(row)


async def list_agent_runs(
    s: AsyncSession,
    *,
    principal_id: str,
    definition_id: UUID | None = None,
    limit: int = 100,
) -> list[AgentRunRecord]:
    q = (
        select(AgentRunRow)
        .where(AgentRunRow.principal_id == principal_id)
        .order_by(AgentRunRow.created_at.desc())
        .limit(max(1, min(limit, 500)))
    )
    if definition_id is not None:
        q = q.where(AgentRunRow.definition_id == definition_id)
    rows = await s.scalars(q)
    return [_run(r) for r in rows]


async def count_children(s: AsyncSession, *, principal_id: str, parent_run_id: UUID) -> int:
    count = await s.scalar(
        select(func.count())
        .select_from(AgentRunRow)
        .where(AgentRunRow.principal_id == principal_id, AgentRunRow.parent_run_id == parent_run_id)
    )
    return int(count or 0)


async def set_agent_run_status(
    s: AsyncSession,
    *,
    run_id: UUID,
    status: RunStatus,
    output_text: str | None = None,
    error: str | None = None,
    usage: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> bool:
    """Terminal runs never change again. Returns whether a row changed."""
    now = at or utcnow()
    values: dict[str, Any] = {"status": status.value}
    if status is RunStatus.RUNNING:
        values["started_at"] = now
    if status.terminal:
        values["ended_at"] = now
    if output_text is not None:
        values["output_text"] = output_text[:MAX_OUTPUT_CHARS]
    if error is not None:
        values["error"] = error[:2000]
    if usage is not None:
        values["usage"] = usage
    terminal = [st.value for st in RunStatus if st.terminal]
    result = await s.execute(
        update(AgentRunRow)
        .where(AgentRunRow.id == run_id, AgentRunRow.status.not_in(terminal))
        .values(**values)
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def list_unfinished_agent_runs(s: AsyncSession) -> list[AgentRunRecord]:
    rows = await s.scalars(
        select(AgentRunRow).where(AgentRunRow.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]))
    )
    return [_run(r) for r in rows]
