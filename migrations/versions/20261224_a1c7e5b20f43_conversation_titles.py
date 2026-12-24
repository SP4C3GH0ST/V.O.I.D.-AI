"""conversation titles, pinning and last activity

Revision ID: a1c7e5b20f43
Revises: 39773d521afc
Create Date: 2026-12-24 06:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from void.runtime.prompting import title_from

revision: str = "a1c7e5b20f43"
down_revision: str | Sequence[str] | None = "39773d521afc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("title", sa.String(length=120), nullable=True))
    op.add_column(
        "conversations", sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column("conversations", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE conversations c SET updated_at = GREATEST(c.created_at, "
            "(SELECT max(r.created_at) FROM runs r WHERE r.conversation_id = c.id))"
        )
    )
    op.alter_column("conversations", "updated_at", nullable=False)
    # Existing conversations get the title they would have had: their first message.
    first = conn.execute(
        sa.text(
            "SELECT DISTINCT ON (conversation_id) conversation_id, payload->>'text' FROM events "
            "WHERE type = 'conversation.user_submitted' AND conversation_id IS NOT NULL "
            "ORDER BY conversation_id, seq"
        )
    ).all()
    for cid, text in first:
        conn.execute(
            sa.text("UPDATE conversations SET title = :t WHERE id = :i"),
            {"t": title_from(text or ""), "i": cid},
        )


def downgrade() -> None:
    op.drop_column("conversations", "updated_at")
    op.drop_column("conversations", "pinned")
    op.drop_column("conversations", "title")
