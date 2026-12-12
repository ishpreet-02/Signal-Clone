from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_message_id: UUID
    content: str = Field(min_length=1, max_length=10000)

    @field_validator("content")
    @classmethod
    def trim_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message content cannot be empty.")
        return value


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender_id: int
    client_message_id: UUID
    content: str
    created_at: datetime
    sender_name: str
    sender_avatar_url: str | None

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> str:
        aware = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        return aware.isoformat().replace("+00:00", "Z")


class MessagePage(BaseModel):
    messages: list[MessageResponse]
    has_more: bool
    next_before_id: int | None
    next_after_id: int | None
