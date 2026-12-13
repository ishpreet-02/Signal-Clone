"""add account deletion tombstone timestamp to users

Revision ID: 0006_account_deletion
Revises: 0005_conversation_clear_watermark
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_account_deletion"
down_revision: str | Sequence[str] | None = "0005_conversation_clear_watermark"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("users")}
    if "deleted_at" not in columns:
        op.add_column(
            "users",
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("users")}
    if "deleted_at" in columns:
        recreate = "always" if bind.dialect.name == "sqlite" else "auto"
        with op.batch_alter_table("users", recreate=recreate) as batch_op:
            batch_op.drop_column("deleted_at")
