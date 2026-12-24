"""Repository functions. State changes and their events are written in the same transaction."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, exists, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from void.domain.models import (
    SCHEMA_VERSION,
    AuditRecord,
    Conversation,
    Event,
    EventType,
    Run,
    RunStatus,
    Sensitivity,
    utcnow,
)
from void.persistence.tables import AuditRow, ConversationRow, EventRow, RunRow

EVENT_APPEND_LOCK = 0x564F4944  # "VOID"


def _conversation(row: ConversationRow) -> Conversation:
    return Conversation(
        id=row.id,
        principal_id=row.principal_id,
        runtime_session_ref=row.runtime_session_ref,
        title=row.title,
        pinned=row.pinned,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _run(row: RunRow) -> Run:
    return Run(
        id=row.id,
        conversation_id=row.conversation_id,
        status=RunStatus(row.status),
        model=row.model,
        runtime=row.runtime,
        error=row.error,
        usage=row.usage,
        created_at=row.created_at,
        started_at=row.started_at,
        ended_at=row.ended_at,
    )


def _event(row: EventRow) -> Event:
    return Event(
        schema_version=row.schema_version,
        seq=row.seq,
        id=row.id,
        timestamp=row.timestamp,
        type=EventType(row.type),
        actor=row.actor,
        correlation_id=row.correlation_id,
        conversation_id=row.conversation_id,
        run_id=row.run_id,
        payload=row.payload,
        sensitivity=Sensitivity(row.sensitivity),
    )


async def create_conversation(s: AsyncSession, principal_id: str) -> Conversation:
    cid = uuid4()
    now = utcnow()
    row = ConversationRow(
        id=cid,
        principal_id=principal_id,
        runtime_session_ref=f"void-conv-{cid}",
        pinned=False,
        created_at=now,
        updated_at=now,
    )
    s.add(row)
    await s.flush()
    return _conversation(row)


async def get_conversation(s: AsyncSession, conversation_id: UUID) -> Conversation | None:
    row = await s.get(ConversationRow, conversation_id)
    return _conversation(row) if row else None


async def list_conversations(
    s: AsyncSession, principal_id: str, limit: int = 50, query: str | None = None
) -> list[Conversation]:
    """Pinned first, then most recently active. `query` matches titles, owner messages and finished replies."""
    q = select(ConversationRow).where(ConversationRow.principal_id == principal_id)
    if query:
        in_messages = exists().where(
            EventRow.conversation_id == ConversationRow.id,
            EventRow.type.in_(
                [EventType.CONVERSATION_USER_SUBMITTED.value, EventType.MODEL_STREAM_COMPLETED.value]
            ),
            EventRow.payload["text"].astext.icontains(query, autoescape=True),
        )
        q = q.where(or_(ConversationRow.title.icontains(query, autoescape=True), in_messages))
    rows = await s.scalars(
        q.order_by(ConversationRow.pinned.desc(), ConversationRow.updated_at.desc()).limit(limit)
    )
    return [_conversation(r) for r in rows]


async def update_conversation(
    s: AsyncSession, conversation_id: UUID, *, title: str | None = None, pinned: bool | None = None
) -> Conversation | None:
    """Owner edits. They do not count as activity, so the list order by recency is unchanged."""
    row = await s.get(ConversationRow, conversation_id, with_for_update=True)
    if row is None:
        return None
    if title is not None:
        row.title = title
    if pinned is not None:
        row.pinned = pinned
    await s.flush()
    return _conversation(row)


async def touch_conversation(
    s: AsyncSession, conversation_id: UUID, default_title: str
) -> Conversation | None:
    """Record activity, and name the conversation after its first message unless it already has a title."""
    row = await s.get(ConversationRow, conversation_id, with_for_update=True)
    if row is None:
        return None
    row.title = row.title or default_title
    row.updated_at = utcnow()
    await s.flush()
    return _conversation(row)


async def delete_conversation(s: AsyncSession, conversation_id: UUID) -> bool:
    """Remove a conversation with its runs and events (foreign keys cascade)."""
    result = await s.execute(delete(ConversationRow).where(ConversationRow.id == conversation_id))
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def user_messages(s: AsyncSession, conversation_id: UUID, limit: int = 200) -> list[str]:
    rows = await s.scalars(
        select(EventRow.payload["text"].astext)
        .where(
            EventRow.conversation_id == conversation_id,
            EventRow.type == EventType.CONVERSATION_USER_SUBMITTED.value,
        )
        .order_by(EventRow.seq.desc())
        .limit(limit)
    )
    return [r or "" for r in rows]


async def conversation_history(s: AsyncSession, conversation_id: UUID, limit: int) -> list[Event]:
    """The newest `limit` events in order. Deltas of succeeded runs are left out: the completion has the text."""
    finished = select(RunRow.id).where(
        RunRow.conversation_id == conversation_id, RunRow.status == RunStatus.SUCCEEDED.value
    )
    rows = await s.scalars(
        select(EventRow)
        .where(
            EventRow.conversation_id == conversation_id,
            or_(EventRow.type != EventType.MODEL_STREAM_DELTA.value, EventRow.run_id.not_in(finished)),
        )
        .order_by(EventRow.seq.desc())
        .limit(limit)
    )
    return [_event(r) for r in reversed(rows.all())]


async def create_run(s: AsyncSession, conversation_id: UUID, model: str, runtime: str) -> Run:
    row = RunRow(
        id=uuid4(),
        conversation_id=conversation_id,
        status=RunStatus.QUEUED.value,
        model=model,
        runtime=runtime,
        created_at=utcnow(),
    )
    s.add(row)
    await s.flush()
    return _run(row)


async def get_run(s: AsyncSession, run_id: UUID) -> Run | None:
    row = await s.get(RunRow, run_id)
    return _run(row) if row else None


async def active_run_for_conversation(s: AsyncSession, conversation_id: UUID) -> Run | None:
    row = await s.scalar(
        select(RunRow).where(
            RunRow.conversation_id == conversation_id,
            RunRow.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
        )
    )
    return _run(row) if row else None


async def list_active_runs(s: AsyncSession, principal_id: str) -> list[Run]:
    rows = await s.scalars(
        select(RunRow)
        .join(ConversationRow, ConversationRow.id == RunRow.conversation_id)
        .where(
            ConversationRow.principal_id == principal_id,
            RunRow.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
        )
        .order_by(RunRow.created_at)
    )
    return [_run(r) for r in rows]


async def set_run_status(
    s: AsyncSession,
    run_id: UUID,
    status: RunStatus,
    *,
    error: str | None = None,
    usage: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> bool:
    """Move a run to `status`. Terminal runs are never changed again; returns whether a row changed."""
    now = at or utcnow()
    values: dict[str, Any] = {"status": status.value}
    if status is RunStatus.RUNNING:
        values["started_at"] = now
    if status.terminal:
        values["ended_at"] = now
    if error is not None:
        values["error"] = error[:2000]
    if usage is not None:
        values["usage"] = usage
    terminal = [st.value for st in RunStatus if st.terminal]
    result = await s.execute(
        update(RunRow).where(RunRow.id == run_id, RunRow.status.not_in(terminal)).values(**values)
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def fail_unfinished_runs(s: AsyncSession, reason: str) -> list[UUID]:
    """At startup, any queued/running run belongs to a previous process and cannot be resumed in Phase 1."""
    rows = await s.scalars(
        select(RunRow.id).where(RunRow.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]))
    )
    ids = list(rows)
    for rid in ids:
        await set_run_status(s, rid, RunStatus.FAILED, error=reason)
    return ids


async def append_event(
    s: AsyncSession,
    type_: EventType,
    *,
    actor: str,
    payload: dict[str, Any] | None = None,
    conversation_id: UUID | None = None,
    run_id: UUID | None = None,
    correlation_id: UUID | None = None,
    sensitivity: Sensitivity = Sensitivity.PRIVATE,
) -> Event:
    # Held until commit so events become visible in seq order; replay cursors (`seq > since`) never skip.
    await s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": EVENT_APPEND_LOCK})
    row = EventRow(
        id=uuid4(),
        schema_version=SCHEMA_VERSION,
        timestamp=utcnow(),
        type=type_.value,
        actor=actor,
        correlation_id=correlation_id,
        conversation_id=conversation_id,
        run_id=run_id,
        payload=payload or {},
        sensitivity=sensitivity.value,
    )
    s.add(row)
    await s.flush()
    return _event(row)


async def events_since(
    s: AsyncSession, since: int, *, conversation_id: UUID | None = None, limit: int = 1000
) -> list[Event]:
    q = select(EventRow).where(EventRow.seq > since)
    if conversation_id is not None:
        q = q.where(EventRow.conversation_id == conversation_id)
    rows = await s.scalars(q.order_by(EventRow.seq).limit(limit))
    return [_event(r) for r in rows]


async def latest_seq(s: AsyncSession) -> int:
    return int(await s.scalar(select(func.coalesce(func.max(EventRow.seq), 0))) or 0)


async def list_audit(s: AsyncSession, limit: int = 100) -> list[AuditRecord]:
    rows = await s.scalars(select(AuditRow).order_by(AuditRow.timestamp.desc()).limit(limit))
    fields = ("id", "timestamp", "actor", "action", "scope", "policy_decision", "result", "redacted_summary")
    return [AuditRecord.model_validate({f: getattr(r, f) for f in fields}) for r in rows]


async def write_audit(s: AsyncSession, record: AuditRecord) -> None:
    s.add(
        AuditRow(
            id=record.id,
            timestamp=record.timestamp,
            actor=record.actor,
            action=record.action,
            scope=record.scope,
            policy_decision=record.policy_decision.value,
            result=record.result,
            redacted_summary=record.redacted_summary[:1000],
        )
    )
    await s.flush()
