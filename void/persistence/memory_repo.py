"""PostgreSQL + pgvector persistence for canonical memories and explicit sharing grants."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from void.domain.models import MemoryGrant, MemoryItem, MemoryKind, MemoryPrivacy, utcnow
from void.memory import embed_text, looks_like_secret, vector_literal

MAX_MEMORY_CHARS = 2000
MAX_RETRIEVAL_ITEMS = 10


class MemoryRejected(ValueError):
    """Memory content was empty, too long, or looked like a secret."""


def _validate_content(content: str) -> str:
    clean = content.strip()
    if not clean:
        raise MemoryRejected("memory content is empty")
    if len(clean) > MAX_MEMORY_CHARS:
        raise MemoryRejected(f"memory content exceeds {MAX_MEMORY_CHARS} characters")
    if looks_like_secret(clean):
        raise MemoryRejected("memory rejected: secrets, passwords, and tokens must never be stored in memory")
    return clean


def _to_item(row: Any, *, score: float | None = None) -> MemoryItem:
    return MemoryItem(
        id=row.id,
        principal_id=row.principal_id,
        scope=row.scope,
        kind=MemoryKind(row.kind),
        content=row.content,
        source=row.source,
        privacy=MemoryPrivacy(row.privacy),
        created_at=row.created_at,
        updated_at=row.updated_at,
        score=score,
    )


async def create_memory(
    s: AsyncSession,
    *,
    principal_id: str,
    content: str,
    scope: str = "global",
    kind: MemoryKind = MemoryKind.FACT,
    source: str = "owner",
    privacy: MemoryPrivacy = MemoryPrivacy.PRIVATE,
) -> MemoryItem:
    clean = _validate_content(content)
    now = utcnow()
    mid = uuid4()
    vec = vector_literal(embed_text(clean))
    await s.execute(
        text(
            "INSERT INTO memories "
            "(id, principal_id, scope, kind, content, source, privacy, created_at, updated_at, embedding) "
            "VALUES (:id, :principal_id, :scope, :kind, :content, :source, :privacy, "
            ":created_at, :updated_at, CAST(:vec AS vector))"
        ),
        {
            "id": mid,
            "principal_id": principal_id,
            "scope": scope.strip() or "global",
            "kind": kind.value,
            "content": clean,
            "source": source[:256],
            "privacy": privacy.value,
            "created_at": now,
            "updated_at": now,
            "vec": vec,
        },
    )
    return MemoryItem(
        id=mid,
        principal_id=principal_id,
        scope=scope.strip() or "global",
        kind=kind,
        content=clean,
        source=source[:256],
        privacy=privacy,
        created_at=now,
        updated_at=now,
    )


async def list_memories(
    s: AsyncSession,
    *,
    principal_id: str,
    scope: str | None = None,
    limit: int = 100,
) -> list[MemoryItem]:
    capped = max(1, min(limit, 500))
    if scope:
        res = await s.execute(
            text(
                "SELECT id, principal_id, scope, kind, content, source, privacy, created_at, updated_at "
                "FROM memories WHERE principal_id = :pid AND scope = :scope "
                "ORDER BY updated_at DESC LIMIT :lim"
            ),
            {"pid": principal_id, "scope": scope, "lim": capped},
        )
    else:
        res = await s.execute(
            text(
                "SELECT id, principal_id, scope, kind, content, source, privacy, created_at, updated_at "
                "FROM memories WHERE principal_id = :pid ORDER BY updated_at DESC LIMIT :lim"
            ),
            {"pid": principal_id, "lim": capped},
        )
    return [_to_item(r) for r in res.fetchall()]


async def accessible_scopes(s: AsyncSession, *, principal_id: str, scope: str) -> list[str]:
    """Scopes readable from `scope`: itself plus any `from_scope` explicitly granted to `scope`."""
    res = await s.execute(
        text("SELECT from_scope FROM memory_grants WHERE principal_id = :pid AND to_scope = :to_scope"),
        {"pid": principal_id, "to_scope": scope},
    )
    scopes = [scope]
    for (src,) in res.fetchall():
        if src not in scopes:
            scopes.append(src)
    return scopes


async def search_memories(
    s: AsyncSession,
    *,
    principal_id: str,
    query: str,
    scope: str | None = None,
    limit: int = 5,
) -> list[MemoryItem]:
    """Bounded pgvector cosine-similarity retrieval, respecting scopes and explicit sharing grants."""
    capped = max(1, min(limit, MAX_RETRIEVAL_ITEMS))
    vec = vector_literal(embed_text(query))
    if scope:
        scopes = await accessible_scopes(s, principal_id=principal_id, scope=scope)
        res = await s.execute(
            text(
                "SELECT id, principal_id, scope, kind, content, source, privacy, created_at, updated_at, "
                "1 - (embedding <=> CAST(:vec AS vector)) AS score "
                "FROM memories WHERE principal_id = :pid AND scope = ANY(:scopes) "
                "ORDER BY embedding <=> CAST(:vec AS vector) ASC LIMIT :lim"
            ),
            {"pid": principal_id, "scopes": scopes, "vec": vec, "lim": capped},
        )
    else:
        res = await s.execute(
            text(
                "SELECT id, principal_id, scope, kind, content, source, privacy, created_at, updated_at, "
                "1 - (embedding <=> CAST(:vec AS vector)) AS score "
                "FROM memories WHERE principal_id = :pid "
                "ORDER BY embedding <=> CAST(:vec AS vector) ASC LIMIT :lim"
            ),
            {"pid": principal_id, "vec": vec, "lim": capped},
        )
    return [_to_item(r, score=round(float(r.score), 4)) for r in res.fetchall()]


async def update_memory(
    s: AsyncSession,
    *,
    principal_id: str,
    memory_id: UUID,
    content: str | None = None,
    scope: str | None = None,
    kind: MemoryKind | None = None,
    privacy: MemoryPrivacy | None = None,
) -> MemoryItem | None:
    res = await s.execute(
        text(
            "SELECT id, principal_id, scope, kind, content, source, privacy, created_at, updated_at "
            "FROM memories WHERE id = :id AND principal_id = :pid"
        ),
        {"id": memory_id, "pid": principal_id},
    )
    row = res.fetchone()
    if row is None:
        return None
    new_content = _validate_content(content) if content is not None else str(row.content)
    new_scope = scope.strip() if scope is not None and scope.strip() else str(row.scope)
    new_kind = kind.value if kind is not None else str(row.kind)
    new_privacy = privacy.value if privacy is not None else str(row.privacy)
    now = utcnow()
    vec = vector_literal(embed_text(new_content))
    await s.execute(
        text(
            "UPDATE memories SET content = :content, scope = :scope, kind = :kind, privacy = :privacy, "
            "updated_at = :updated_at, embedding = CAST(:vec AS vector) "
            "WHERE id = :id AND principal_id = :pid"
        ),
        {
            "id": memory_id,
            "pid": principal_id,
            "content": new_content,
            "scope": new_scope,
            "kind": new_kind,
            "privacy": new_privacy,
            "updated_at": now,
            "vec": vec,
        },
    )
    return MemoryItem(
        id=row.id,
        principal_id=row.principal_id,
        scope=new_scope,
        kind=MemoryKind(new_kind),
        content=new_content,
        source=row.source,
        privacy=MemoryPrivacy(new_privacy),
        created_at=row.created_at,
        updated_at=now,
    )


async def delete_memory(s: AsyncSession, *, principal_id: str, memory_id: UUID) -> bool:
    res = await s.execute(
        text("DELETE FROM memories WHERE id = :id AND principal_id = :pid RETURNING id"),
        {"id": memory_id, "pid": principal_id},
    )
    return res.fetchone() is not None


async def grant_memory_share(
    s: AsyncSession, *, principal_id: str, from_scope: str, to_scope: str
) -> MemoryGrant:
    gid = uuid4()
    now = utcnow()
    await s.execute(
        text(
            "INSERT INTO memory_grants (id, principal_id, from_scope, to_scope, created_at) "
            "VALUES (:id, :pid, :from_scope, :to_scope, :created_at) "
            "ON CONFLICT (principal_id, from_scope, to_scope) DO NOTHING"
        ),
        {"id": gid, "pid": principal_id, "from_scope": from_scope, "to_scope": to_scope, "created_at": now},
    )
    res = await s.execute(
        text(
            "SELECT id, principal_id, from_scope, to_scope, created_at FROM memory_grants "
            "WHERE principal_id = :pid AND from_scope = :from_scope AND to_scope = :to_scope"
        ),
        {"pid": principal_id, "from_scope": from_scope, "to_scope": to_scope},
    )
    row = res.fetchone()
    assert row is not None
    return MemoryGrant(
        id=row.id,
        principal_id=row.principal_id,
        from_scope=row.from_scope,
        to_scope=row.to_scope,
        created_at=row.created_at,
    )


async def list_memory_grants(s: AsyncSession, *, principal_id: str) -> list[MemoryGrant]:
    res = await s.execute(
        text(
            "SELECT id, principal_id, from_scope, to_scope, created_at FROM memory_grants "
            "WHERE principal_id = :pid ORDER BY created_at DESC"
        ),
        {"pid": principal_id},
    )
    return [
        MemoryGrant(
            id=r.id,
            principal_id=r.principal_id,
            from_scope=r.from_scope,
            to_scope=r.to_scope,
            created_at=r.created_at,
        )
        for r in res.fetchall()
    ]
