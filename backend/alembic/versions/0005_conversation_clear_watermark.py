"""add per-member conversation clear history watermark

Revision ID: 0005_conversation_clear_watermark
Revises: 0004_group_avatar
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_conversation_clear_watermark"
down_revision: str | Sequence[str] | None = "0004_group_avatar"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("conversation_members")}
    if "cleared_through_message_id" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column("cleared_through_message_id", sa.Integer(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("conversation_members")}
    if "cleared_through_message_id" in columns:
        recreate = "always" if bind.dialect.name == "sqlite" else "auto"
        with op.batch_alter_table(
            "conversation_members", recreate=recreate
        ) as batch_op:
            batch_op.drop_column("cleared_through_message_id")
