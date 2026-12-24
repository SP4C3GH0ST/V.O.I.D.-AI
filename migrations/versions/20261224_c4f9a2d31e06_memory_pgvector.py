"""canonical memory store with pgvector and explicit sharing grants (Phase 4)

Revision ID: c4f9a2d31e06
Revises: b3e8f1a29045
Create Date: 2026-12-24 20:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4f9a2d31e06"
down_revision: str | Sequence[str] | None = "b3e8f1a29045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "memories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.String(length=128), nullable=False),
        sa.Column("scope", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=256), nullable=False),
        sa.Column("privacy", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute("ALTER TABLE memories ADD COLUMN embedding vector(384) NOT NULL")
    op.create_index("ix_memories_principal_scope", "memories", ["principal_id", "scope"])

    op.create_table(
        "memory_grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.String(length=128), nullable=False),
        sa.Column("from_scope", sa.String(length=128), nullable=False),
        sa.Column("to_scope", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("principal_id", "from_scope", "to_scope", name="uq_memory_grant"),
    )


def downgrade() -> None:
    op.drop_table("memory_grants")
    op.drop_index("ix_memories_principal_scope", table_name="memories")
    op.drop_table("memories")
