"""Phase 4 tests: pgvector memory store, scopes, sharing grants, secret blocking, and model router."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from void.domain.models import MemoryKind, MemoryPrivacy
from void.memory import embed_text, looks_like_secret
from void.persistence import memory_repo
from void.runtime.router import CloudBlockedError, ModelRouter, RouteRequest, RoutingError


def test_secret_detection_blocks_credentials() -> None:
    assert looks_like_secret("my api_key = sk-1234567890abcdef1234")
    assert looks_like_secret("password: supersecretvalue")
    assert looks_like_secret("-----BEGIN RSA PRIVATE KEY-----")
    for key in (
        "sk-proj-" + "a1B2" * 8,
        "github_pat_" + "a1B2" * 8,
        "AKIA" + "A1B2" * 4,
        "xoxb-" + "12ab" * 5,
    ):
        assert looks_like_secret(f"use {key} for it")
    assert not looks_like_secret("the sk-learn-contrib-examples-folder on my desk")
    assert not looks_like_secret("I prefer dark mode and concise answers.")
    assert not looks_like_secret("The project uses Postgres 17 with pgvector.")


def test_embeddings_are_normalized_and_similar_for_related_text() -> None:
    a = embed_text("I like drinking espresso in the morning")
    b = embed_text("morning coffee and espresso preference")
    c = embed_text("quarterly tax spreadsheet formulas")
    dot_ab = sum(x * y for x, y in zip(a, b, strict=True))
    dot_ac = sum(x * y for x, y in zip(a, c, strict=True))
    assert dot_ab > dot_ac
    assert abs(sum(x * x for x in a) - 1.0) < 1e-5


def test_router_blocks_cloud_in_local_only_mode_with_no_fallback() -> None:
    router = ModelRouter(privacy_mode="local_only")
    with pytest.raises(CloudBlockedError):
        router.route(RouteRequest(preferred_model="openai/gpt-4.1"))
    with pytest.raises(CloudBlockedError):
        router.route(RouteRequest(preferred_model="anthropic/claude-sonnet-4"))
    # Even when VRAM is too small for any local model, local_only must NOT fall back to cloud.
    with pytest.raises(CloudBlockedError):
        router.route(RouteRequest(available_vram_gb=2.0))


def test_router_picks_local_by_vram_and_enforces_cost_limit() -> None:
    local_router = ModelRouter(privacy_mode="local_only")
    d16 = local_router.route(RouteRequest(available_vram_gb=16.0, needs_tools=True))
    assert d16.model.id == "ollama/qwen3:14b" and d16.estimated_cost_usd == 0.0
    d7 = local_router.route(RouteRequest(available_vram_gb=7.0, needs_tools=True))
    assert d7.model.id == "ollama/qwen3:8b"

    hybrid = ModelRouter(privacy_mode="hybrid")
    with pytest.raises(RoutingError):
        hybrid.route(
            RouteRequest(preferred_model="openai/gpt-4.1", max_cost_usd=0.0001, estimated_tokens=10_000)
        )
    ok = hybrid.route(RouteRequest(preferred_model="openai/gpt-4.1", max_cost_usd=1.0, estimated_tokens=2000))
    assert ok.model.id == "openai/gpt-4.1" and ok.estimated_cost_usd > 0


@pytest.mark.integration
async def test_pgvector_memory_crud_scopes_grants_and_secret_rejection(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    pid = f"owner-mem-{uuid4().hex}"
    async with sessionmaker() as s:
        with pytest.raises(memory_repo.MemoryRejected):
            await memory_repo.create_memory(s, principal_id=pid, content="password=my_secret_12345")

        m1 = await memory_repo.create_memory(
            s,
            principal_id=pid,
            content="Owner prefers dark mode and British English.",
            scope="global",
            kind=MemoryKind.PREFERENCE,
            source="owner",
            privacy=MemoryPrivacy.PRIVATE,
        )
        m2 = await memory_repo.create_memory(
            s,
            principal_id=pid,
            content="Solar project uses 400W monocrystalline panels.",
            scope="project:solar",
            kind=MemoryKind.FACT,
            source="conversation:c1",
        )
        await s.commit()

        # Scope isolation: project:solar does not see global until explicitly granted.
        hits_before = await memory_repo.search_memories(
            s, principal_id=pid, query="dark mode preference", scope="project:solar", limit=5
        )
        assert [h.id for h in hits_before] == [m2.id]

        # Explicit sharing grant from global -> project:solar.
        await memory_repo.grant_memory_share(
            s, principal_id=pid, from_scope="global", to_scope="project:solar"
        )
        await s.commit()
        hits_after = await memory_repo.search_memories(
            s, principal_id=pid, query="dark mode preference", scope="project:solar", limit=5
        )
        assert hits_after[0].id == m1.id

        # Edit/correction updates content and embedding.
        edited = await memory_repo.update_memory(
            s, principal_id=pid, memory_id=m1.id, content="Owner prefers light mode and concise replies."
        )
        await s.commit()
        assert edited is not None and "light mode" in edited.content

        # Permanent forget deletes the row.
        assert await memory_repo.delete_memory(s, principal_id=pid, memory_id=m1.id) == edited.content
        assert await memory_repo.delete_memory(s, principal_id=pid, memory_id=m2.id) is not None
        assert await memory_repo.delete_memory(s, principal_id=pid, memory_id=m2.id) is None
        await s.commit()
        remaining = await memory_repo.list_memories(s, principal_id=pid)
        assert remaining == []
