"""Postgres store for owner speech corrections — slowly trains ASR repair."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from void.domain.models import utcnow

PRINCIPAL = "owner"


def _plain(s: str) -> str:
    return " ".join(s.casefold().split())


async def upsert_correction(
    session: AsyncSession,
    *,
    principal_id: str = PRINCIPAL,
    heard: str,
    meant: str,
    source: str = "owner",
) -> dict[str, Any]:
    h, m = _plain(heard), meant.strip()
    if not h or not m or h == _plain(m):
        raise ValueError("need distinct heard and meant phrases")
    if len(h) > 500 or len(m) > 500:
        raise ValueError("correction too long")
    now = utcnow()
    existing = (
        (
            await session.execute(
                text("SELECT id, hits FROM speech_lexicon WHERE principal_id = :pid AND heard = :heard"),
                {"pid": principal_id, "heard": h},
            )
        )
        .mappings()
        .first()
    )
    if existing:
        await session.execute(
            text(
                "UPDATE speech_lexicon SET meant = :meant, hits = hits + 1, "
                "source = :source, updated_at = :now WHERE id = :id"
            ),
            {"meant": m, "source": source, "now": now, "id": existing["id"]},
        )
        return {"id": str(existing["id"]), "heard": h, "meant": m, "hits": int(existing["hits"]) + 1}
    new_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO speech_lexicon "
            "(id, principal_id, heard, meant, hits, source, created_at, updated_at) "
            "VALUES (CAST(:id AS uuid), :pid, :heard, :meant, 1, :source, :now, :now)"
        ),
        {"id": str(new_id), "pid": principal_id, "heard": h, "meant": m, "source": source, "now": now},
    )
    return {"id": str(new_id), "heard": h, "meant": m, "hits": 1}


async def list_corrections(
    session: AsyncSession,
    *,
    principal_id: str = PRINCIPAL,
    limit: int = 200,
) -> list[dict[str, Any]]:
    rows = (
        (
            await session.execute(
                text(
                    "SELECT id, heard, meant, hits, source, updated_at FROM speech_lexicon "
                    "WHERE principal_id = :pid ORDER BY hits DESC, updated_at DESC LIMIT :lim"
                ),
                {"pid": principal_id, "lim": limit},
            )
        )
        .mappings()
        .all()
    )
    return [
        {
            "id": str(r["id"]),
            "heard": r["heard"],
            "meant": r["meant"],
            "hits": int(r["hits"]),
            "source": r["source"] or "owner",
            "updated_at": (
                r["updated_at"].isoformat() if isinstance(r["updated_at"], datetime) else str(r["updated_at"])
            ),
        }
        for r in rows
    ]


async def update_correction(
    session: AsyncSession,
    *,
    correction_id: str,
    meant: str,
    principal_id: str = PRINCIPAL,
) -> dict[str, Any] | None:
    m = meant.strip()
    if not m or len(m) > 500:
        raise ValueError("meant phrase required")
    now = utcnow()
    row = (
        (
            await session.execute(
                text(
                    "UPDATE speech_lexicon SET meant = :meant, updated_at = :now "
                    "WHERE id = :id AND principal_id = :pid "
                    "RETURNING id, heard, meant, hits, source, updated_at"
                ),
                {"meant": m, "now": now, "id": correction_id, "pid": principal_id},
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    return {
        "id": str(row["id"]),
        "heard": row["heard"],
        "meant": row["meant"],
        "hits": int(row["hits"]),
        "source": row["source"] or "owner",
        "updated_at": (
            row["updated_at"].isoformat()
            if isinstance(row["updated_at"], datetime)
            else str(row["updated_at"])
        ),
    }


async def delete_correction(
    session: AsyncSession,
    *,
    correction_id: str,
    principal_id: str = PRINCIPAL,
) -> bool:
    result = await session.execute(
        text("DELETE FROM speech_lexicon WHERE id = :id AND principal_id = :pid"),
        {"id": correction_id, "pid": principal_id},
    )
    return bool(getattr(result, "rowcount", 0))


async def top_for_prompt(
    session: AsyncSession,
    *,
    principal_id: str = PRINCIPAL,
    limit: int = 24,
) -> list[tuple[str, str]]:
    rows = await list_corrections(session, principal_id=principal_id, limit=limit)
    return [(r["heard"], r["meant"]) for r in rows]
