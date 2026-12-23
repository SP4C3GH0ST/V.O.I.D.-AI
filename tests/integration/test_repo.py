import asyncio
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from void.domain.models import AuditRecord, EventType, PolicyDecisionKind, RunStatus
from void.persistence import repo
from void.persistence.tables import AuditRow

pytestmark = pytest.mark.integration

SM = async_sessionmaker[AsyncSession]


async def _conversation_with_run(sm: SM) -> tuple[UUID, UUID]:
    async with sm.begin() as s:
        conv = await repo.create_conversation(s, "owner")
        run = await repo.create_run(s, conv.id, "ollama/qwen3:8b", "fixture")
    return conv.id, run.id


async def test_conversation_roundtrip(sessionmaker: SM) -> None:
    async with sessionmaker.begin() as s:
        conv = await repo.create_conversation(s, "owner")
    async with sessionmaker() as s:
        loaded = await repo.get_conversation(s, conv.id)
        listed = await repo.list_conversations(s, "owner")
        other = await repo.list_conversations(s, "someone-else")
    assert loaded == conv
    assert loaded.runtime_session_ref == f"void-conv-{conv.id}"
    assert [c.id for c in listed] == [conv.id]
    assert other == []


async def test_run_lifecycle_and_terminal_is_final(sessionmaker: SM) -> None:
    conv_id, run_id = await _conversation_with_run(sessionmaker)
    async with sessionmaker.begin() as s:
        assert (await repo.active_run_for_conversation(s, conv_id)).id == run_id  # type: ignore[union-attr]
        assert await repo.set_run_status(s, run_id, RunStatus.RUNNING)
        assert await repo.set_run_status(s, run_id, RunStatus.SUCCEEDED, usage={"total_tokens": 5})
        assert not await repo.set_run_status(s, run_id, RunStatus.FAILED, error="late")
    async with sessionmaker() as s:
        run = await repo.get_run(s, run_id)
        assert await repo.active_run_for_conversation(s, conv_id) is None
    assert run is not None
    assert run.status is RunStatus.SUCCEEDED
    assert run.error is None
    assert run.usage == {"total_tokens": 5}
    assert run.started_at is not None and run.ended_at is not None


async def test_fail_unfinished_runs(sessionmaker: SM) -> None:
    _, run_id = await _conversation_with_run(sessionmaker)
    async with sessionmaker.begin() as s:
        assert await repo.fail_unfinished_runs(s, "api restarted") == [run_id]
    async with sessionmaker() as s:
        run = await repo.get_run(s, run_id)
    assert run is not None and run.status is RunStatus.FAILED and run.error == "api restarted"


async def test_events_replay_in_order_and_filter(sessionmaker: SM) -> None:
    conv_id, run_id = await _conversation_with_run(sessionmaker)
    async with sessionmaker.begin() as s:
        other = await repo.create_conversation(s, "owner")
        a = await repo.append_event(
            s,
            EventType.CONVERSATION_USER_SUBMITTED,
            actor="owner",
            conversation_id=conv_id,
            payload={"text": "hi"},
        )
        await repo.append_event(s, EventType.SYSTEM_DEGRADED, actor="void", conversation_id=other.id)
        b = await repo.append_event(
            s,
            EventType.MODEL_STREAM_DELTA,
            actor="runtime",
            conversation_id=conv_id,
            run_id=run_id,
            payload={"delta": "he"},
        )
    async with sessionmaker() as s:
        everything = await repo.events_since(s, 0)
        conv_only = await repo.events_since(s, 0, conversation_id=conv_id)
        after_a = await repo.events_since(s, a.seq, conversation_id=conv_id)
    assert [e.seq for e in everything] == sorted(e.seq for e in everything)
    assert len(everything) == 3
    assert [e.id for e in conv_only] == [a.id, b.id]
    assert [e.id for e in after_a] == [b.id]
    assert after_a[0].payload == {"delta": "he"}


async def test_concurrent_appends_commit_in_seq_order(sessionmaker: SM) -> None:
    conv_id, _ = await _conversation_with_run(sessionmaker)
    seen: list[int] = []

    async def writer(n: int) -> None:
        async with sessionmaker.begin() as s:
            e = await repo.append_event(
                s, EventType.MODEL_STREAM_DELTA, actor="runtime", conversation_id=conv_id, payload={"n": n}
            )
            await asyncio.sleep(0.01 * (5 - n % 5))
            seen.append(e.seq)

    await asyncio.gather(*(writer(n) for n in range(10)))
    assert seen == sorted(seen)


async def test_rolled_back_event_is_not_visible(sessionmaker: SM) -> None:
    conv_id, _ = await _conversation_with_run(sessionmaker)
    with pytest.raises(RuntimeError):
        async with sessionmaker.begin() as s:
            await repo.append_event(s, EventType.SYSTEM_DEGRADED, actor="void", conversation_id=conv_id)
            raise RuntimeError("abort")
    async with sessionmaker() as s:
        assert await repo.events_since(s, 0) == []


async def test_audit_write(sessionmaker: SM) -> None:
    async with sessionmaker.begin() as s:
        await repo.write_audit(
            s,
            AuditRecord(
                actor="owner",
                action="conversation.create",
                scope="conversation",
                policy_decision=PolicyDecisionKind.ALLOW,
                result="ok",
                redacted_summary="x" * 5000,
            ),
        )
        stored = await s.scalar(select(AuditRow.redacted_summary))
    assert stored == "x" * 1000
