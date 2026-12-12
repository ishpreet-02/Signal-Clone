"""add optional group avatars

Revision ID: 0004_group_avatar
Revises: 0003_message_request_accepted_at
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_group_avatar"
down_revision: str | Sequence[str] | None = "0003_message_request_accepted_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations", sa.Column("avatar_url", sa.String(length=255), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("conversations", "avatar_url")
