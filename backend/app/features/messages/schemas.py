from datetime import UTC, datetime
from typing import Literal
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


class AttachmentResponse(BaseModel):
    id: int
    original_filename: str
    content_type: str
    size_bytes: int
    is_image: bool


class AttachmentUploadTicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(default="application/octet-stream", max_length=128)
    size_bytes: int = Field(gt=0)
    client_message_id: UUID
    content: str = Field(default="", max_length=10000)

    @field_validator("content")
    @classmethod
    def trim_caption(cls, value: str) -> str:
        return value.strip()


class AttachmentUploadTicketResponse(BaseModel):
    upload_ticket: str
    max_bytes: int


class AttachmentDownloadTicketResponse(BaseModel):
    download_ticket: str


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender_id: int
    client_message_id: UUID
    content: str
    created_at: datetime
    sender_name: str
    sender_avatar_url: str | None
    status: Literal["sent", "delivered", "read"] = "sent"
    attachment: AttachmentResponse | None = None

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


class ReceiptAcknowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["delivered", "read"]
    message_ids: list[int] = Field(min_length=1, max_length=100)

    @field_validator("message_ids")
    @classmethod
    def require_unique_positive_ids(cls, value: list[int]) -> list[int]:
        if any(message_id <= 0 for message_id in value) or len(set(value)) != len(
            value
        ):
            raise ValueError("Message identifiers must be unique positive integers.")
        return value


class ReceiptUpdate(BaseModel):
    conversation_id: int
    message_id: int
    user_id: int
    delivered_at: datetime | None
    read_at: datetime | None

    @field_serializer("delivered_at", "read_at")
    def serialize_utc(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        aware = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        return aware.isoformat().replace("+00:00", "Z")


class ReceiptAcknowledgeResponse(BaseModel):
    receipts: list[ReceiptUpdate]
