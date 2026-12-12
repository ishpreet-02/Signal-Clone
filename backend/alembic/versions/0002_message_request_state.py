"""add persistent direct-message request state

Revision ID: 0002_message_request_state
Revises: 0001_core_schema
Create Date: 2026-12-13

"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "0002_message_request_state"
down_revision: str | Sequence[str] | None = "0001_core_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REQUESTER_FK = "fk_conversations_message_requester_id_users"
_BLOCKED_BY_FK = "fk_conversations_message_request_blocked_by_id_users"


def _has_foreign_key(
    foreign_keys: list[dict[str, Any]],
    *,
    name: str,
    column: str,
) -> bool:
    for fk in foreign_keys:
        if fk.get("name") == name:
            return True
        if (
            fk.get("constrained_columns") == [column]
            and fk.get("referred_table") == "users"
            and fk.get("referred_columns") == ["id"]
        ):
            return True
    return False


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("conversations")}
    foreign_keys = inspector.get_foreign_keys("conversations")

    needs_status = "message_request_status" not in columns
    needs_requester = "message_requester_id" not in columns
    needs_blocked_by = "message_request_blocked_by_id" not in columns
    needs_requester_fk = not _has_foreign_key(
        foreign_keys,
        name=str(op.f(_REQUESTER_FK)),
        column="message_requester_id",
    )
    needs_blocked_by_fk = not _has_foreign_key(
        foreign_keys,
        name=str(op.f(_BLOCKED_BY_FK)),
        column="message_request_blocked_by_id",
    )

    if (
        needs_status
        or needs_requester
        or needs_blocked_by
        or needs_requester_fk
        or needs_blocked_by_fk
    ):
        recreate = "always" if bind.dialect.name == "sqlite" else "auto"
        with op.batch_alter_table("conversations", recreate=recreate) as batch_op:
            if needs_status:
                batch_op.add_column(
                    sa.Column(
                        "message_request_status",
                        sa.String(length=10),
                        nullable=True,
                    )
                )
            if needs_requester:
                batch_op.add_column(
                    sa.Column("message_requester_id", sa.Integer(), nullable=True)
                )
            if needs_blocked_by:
                batch_op.add_column(
                    sa.Column(
                        "message_request_blocked_by_id",
                        sa.Integer(),
                        nullable=True,
                    )
                )
            if needs_requester_fk:
                batch_op.create_foreign_key(
                    op.f(_REQUESTER_FK),
                    "users",
                    ["message_requester_id"],
                    ["id"],
                )
            if needs_blocked_by_fk:
                batch_op.create_foreign_key(
                    op.f(_BLOCKED_BY_FK),
                    "users",
                    ["message_request_blocked_by_id"],
                    ["id"],
                )

    op.execute(
        "UPDATE conversations "
        "SET message_request_status = 'accepted', "
        "message_requester_id = (SELECT sender_id FROM messages "
        "WHERE messages.conversation_id = conversations.id ORDER BY id LIMIT 1) "
        "WHERE type = 'direct' AND message_request_status IS NULL AND EXISTS "
        "(SELECT 1 FROM messages WHERE messages.conversation_id = conversations.id)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("conversations")}
    foreign_keys = inspector.get_foreign_keys("conversations")

    drop_cols = [
        col
        for col in (
            "message_request_blocked_by_id",
            "message_requester_id",
            "message_request_status",
        )
        if col in columns
    ]
    drop_fk_names = [
        fk["name"]
        for fk in foreign_keys
        if fk.get("name")
        and (
            fk["name"] in {str(op.f(_REQUESTER_FK)), str(op.f(_BLOCKED_BY_FK))}
            or set(fk.get("constrained_columns", []))
            <= {"message_requester_id", "message_request_blocked_by_id"}
        )
    ]

    if drop_cols or drop_fk_names:
        recreate = "always" if bind.dialect.name == "sqlite" else "auto"
        with op.batch_alter_table("conversations", recreate=recreate) as batch_op:
            for fk_name in drop_fk_names:
                batch_op.drop_constraint(fk_name, type_="foreignkey")
            for col in drop_cols:
                batch_op.drop_column(col)
