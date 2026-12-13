from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.database.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint("type IN ('direct', 'group')", name="valid_type"),
        CheckConstraint(
            """
            (type = 'direct' AND direct_key IS NOT NULL AND name IS NULL)
            OR
            (type = 'group' AND direct_key IS NULL AND name IS NOT NULL
             AND length(trim(name)) > 0)
            """,
            name="valid_conversation_details",
        ),
        UniqueConstraint("direct_key", name="uq_conversations_direct_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    direct_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message_request_status: Mapped[str | None] = mapped_column(
        String(10), nullable=True
    )
    message_requester_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    message_request_blocked_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    message_request_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class ConversationMember(Base):
    __tablename__ = "conversation_members"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "user_id",
            name="uq_conversation_members_conversation_user",
        ),
        CheckConstraint("role IN ('admin', 'member')", name="valid_member_role"),
        Index("ix_conversation_members_user", "user_id", "conversation_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(10), default="member", nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        nullable=False,
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cleared_through_message_id: Mapped[int | None] = mapped_column(nullable=True)
