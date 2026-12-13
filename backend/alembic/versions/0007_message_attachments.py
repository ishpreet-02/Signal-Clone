"""add message attachment support and metadata table

Revision ID: 0007_message_attachments
Revises: 0006_account_deletion
Create Date: 2026-12-13

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_message_attachments"
down_revision: str | Sequence[str] | None = "0006_account_deletion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_CHECK_EXPR = (
    "(has_attachment = 1 AND length(trim(content)) <= 10000) "
    "OR (has_attachment = 0 AND length(trim(content)) BETWEEN 1 AND 10000)"
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    message_cols = {col["name"] for col in inspector.get_columns("messages")}
    check_names = {
        chk["name"]
        for chk in inspector.get_check_constraints("messages")
        if chk.get("name")
    }
    if "has_attachment" not in message_cols:
        recreate = "always" if bind.dialect.name == "sqlite" else "auto"
        with op.batch_alter_table("messages", recreate=recreate) as batch_op:
            if (
                "ck_messages_valid_content_length" in check_names
                or "valid_content_length" in check_names
            ):
                batch_op.drop_constraint("valid_content_length", type_="check")
            batch_op.add_column(
                sa.Column(
                    "has_attachment",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
            batch_op.create_check_constraint(
                "valid_content_length",
                _OLD_CHECK_EXPR,
            )

    tables = set(inspector.get_table_names())
    if "attachments" not in tables:
        op.create_table(
            "attachments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("message_id", sa.Integer(), nullable=False),
            sa.Column("original_filename", sa.String(length=255), nullable=False),
            sa.Column("storage_key", sa.String(length=128), nullable=False),
            sa.Column("content_type", sa.String(length=128), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column(
                "is_image",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(
                "size_bytes > 0", name=op.f("ck_attachments_valid_size_bytes")
            ),
            sa.ForeignKeyConstraint(
                ["message_id"],
                ["messages.id"],
                name=op.f("fk_attachments_message_id_messages"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_attachments")),
            sa.UniqueConstraint("message_id", name=op.f("uq_attachments_message_id")),
            sa.UniqueConstraint("storage_key", name=op.f("uq_attachments_storage_key")),
        )
        op.create_index(
            "ix_attachments_message_id",
            "attachments",
            ["message_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "attachments" in tables:
        op.drop_index("ix_attachments_message_id", table_name="attachments")
        op.drop_table("attachments")

    message_cols = {col["name"] for col in inspector.get_columns("messages")}
    if "has_attachment" in message_cols:
        recreate = "always" if bind.dialect.name == "sqlite" else "auto"
        op.execute(
            "DELETE FROM messages "
            "WHERE has_attachment = 1 AND length(trim(content)) = 0"
        )
        with op.batch_alter_table("messages", recreate=recreate) as batch_op:
            check_names = {
                chk["name"]
                for chk in inspector.get_check_constraints("messages")
                if chk.get("name")
            }
            if (
                "ck_messages_valid_content_length" in check_names
                or "valid_content_length" in check_names
            ):
                batch_op.drop_constraint("valid_content_length", type_="check")
            batch_op.drop_column("has_attachment")
            batch_op.create_check_constraint(
                "valid_content_length",
                "length(trim(content)) BETWEEN 1 AND 10000",
            )
