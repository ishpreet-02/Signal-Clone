"""persist message-request acceptance time

Revision ID: 0003_message_request_accepted_at
Revises: 0002_message_request_state
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_message_request_accepted_at"
down_revision: str | Sequence[str] | None = "0002_message_request_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("message_request_accepted_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("conversations", "message_request_accepted_at")
