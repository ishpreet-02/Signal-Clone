from datetime import UTC, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.features.conversations.avatars import extract_custom_group_avatar_id
from app.features.users.schemas import GROUP_AVATAR_PATHS


class DirectConversationCreate(BaseModel):
    participant_user_id: int


class GroupConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    member_ids: list[int] = Field(min_length=1, max_length=99)
    avatar_url: str | None = None
    staged_avatar_token: str | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def reject_dual_avatar(self):
        if self.avatar_url is not None and self.staged_avatar_token is not None:
            raise ValueError(
                "Specify either a predefined avatar or an uploaded photo, not both."
            )
        return self

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Group name cannot be empty.")
        return value

    @field_validator("member_ids")
    @classmethod
    def unique_members(cls, value: list[int]) -> list[int]:
        if any(member_id <= 0 for member_id in value):
            raise ValueError("Group members must be positive user IDs.")
        return list(dict.fromkeys(value))

    @field_validator("avatar_url")
    @classmethod
    def valid_avatar(cls, value: str | None) -> str | None:
        if value is not None and value not in GROUP_AVATAR_PATHS:
            raise ValueError("Unsupported group avatar.")
        return value


class GroupAvatarUploadTicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(gt=0)
    name: str | None = None

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 100:
            raise ValueError("Group name must contain 1 to 100 characters.")
        return value


class GroupAvatarUploadTicketResponse(BaseModel):
    upload_ticket: str
    max_bytes: int


class StagedGroupAvatarResponse(BaseModel):
    staged_avatar_token: str
    expires_in: int


class GroupMemberAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_ids: list[int] = Field(min_length=1, max_length=99)

    @field_validator("member_ids")
    @classmethod
    def unique_members(cls, value: list[int]) -> list[int]:
        if any(member_id <= 0 for member_id in value):
            raise ValueError("Group members must be positive user IDs.")
        return list(dict.fromkeys(value))


class GroupNameUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    avatar_url: str | None = None

    @model_validator(mode="before")
    @classmethod
    def require_a_change(cls, value):
        if isinstance(value, dict) and not value:
            raise ValueError("At least one group field is required.")
        if isinstance(value, dict) and "name" in value and value["name"] is None:
            raise ValueError("Group name cannot be null.")
        return value

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Group name cannot be empty.")
        return value

    @field_validator("avatar_url")
    @classmethod
    def valid_avatar(cls, value: str | None) -> str | None:
        if (
            value is not None
            and value not in GROUP_AVATAR_PATHS
            and extract_custom_group_avatar_id(value) is None
        ):
            raise ValueError("Unsupported group avatar.")
        return value


class ConversationParticipantResponse(BaseModel):
    id: int
    display_name: str | None
    phone_number: str
    avatar_url: str | None
    role: Literal["admin", "member"]
    is_deleted: bool = False


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    current_user_role: Literal["admin", "member"]
    created_by_id: int | None
    member_count: int
    display_name: str
    avatar_url: str | None
    participants: list[ConversationParticipantResponse]
    latest_message: str | None
    latest_message_sender_id: int | None
    latest_message_at: datetime | None
    latest_activity_at: datetime
    unread_count: int
    message_request_status: Literal["pending", "accepted", "blocked"] | None
    message_request_direction: Literal["incoming", "outgoing"] | None
    message_request_blocked_by_me: bool
    message_request_accepted_at: datetime | None
    cleared_through_message_id: int | None = None
    created_at: datetime
    updated_at: datetime

    @field_serializer(
        "latest_message_at",
        "latest_activity_at",
        "message_request_accepted_at",
        "created_at",
        "updated_at",
    )
    def serialize_utc(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            aware = value.replace(tzinfo=UTC)
        else:
            aware = value.astimezone(UTC)
        return aware.isoformat().replace("+00:00", "Z")


class ReadAllConversationsResponse(BaseModel):
    marked_conversation_ids: list[int]
    updated_receipt_count: int
    excluded_unread_count: int
    read_at: datetime | None

    @field_serializer("read_at")
    def serialize_read_at(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        aware = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        return aware.isoformat().replace("+00:00", "Z")
