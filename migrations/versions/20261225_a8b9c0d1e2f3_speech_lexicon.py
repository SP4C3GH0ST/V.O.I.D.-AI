"""Speech lexicon: owner corrections that train ASR repair over time.

Revision ID: a8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a8b9c0d1e2f3"
down_revision: str | Sequence[str] | None = "f7a8b9c0d1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "speech_lexicon",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("principal_id", sa.String(length=128), nullable=False),
        sa.Column("heard", sa.String(length=512), nullable=False),
        sa.Column("meant", sa.String(length=512), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source", sa.String(length=64), nullable=False, server_default="owner"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("principal_id", "heard", name="uq_speech_lexicon_heard"),
    )
    op.create_index("ix_speech_lexicon_principal", "speech_lexicon", ["principal_id"])


def downgrade() -> None:
    op.drop_index("ix_speech_lexicon_principal", table_name="speech_lexicon")
    op.drop_table("speech_lexicon")
