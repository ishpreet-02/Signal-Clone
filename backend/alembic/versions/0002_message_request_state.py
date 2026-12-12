"""add persistent direct-message request state

Revision ID: 0002_message_request_state
Revises: 0001_core_schema
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_message_request_state"
down_revision: str | Sequence[str] | None = "0001_core_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("message_request_status", sa.String(length=10), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "message_requester_id",
            sa.Integer(),
            sa.ForeignKey(
                "users.id", name=op.f("fk_conversations_message_requester_id_users")
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "message_request_blocked_by_id",
            sa.Integer(),
            sa.ForeignKey(
                "users.id",
                name=op.f("fk_conversations_message_request_blocked_by_id_users"),
            ),
            nullable=True,
        ),
    )
    op.execute(
        "UPDATE conversations "
        "SET message_request_status = 'accepted', "
        "message_requester_id = (SELECT sender_id FROM messages "
        "WHERE messages.conversation_id = conversations.id ORDER BY id LIMIT 1) "
        "WHERE type = 'direct' AND EXISTS "
        "(SELECT 1 FROM messages WHERE messages.conversation_id = conversations.id)"
    )


def downgrade() -> None:
    op.drop_column("conversations", "message_request_blocked_by_id")
    op.drop_column("conversations", "message_requester_id")
    op.drop_column("conversations", "message_request_status")
