from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.features.users.avatars import extract_custom_avatar_id

LEGACY_AVATAR_PATHS = frozenset(
    f"/avatars/avatar-{number:02d}.svg" for number in range(1, 9)
)
PORTRAIT_AVATAR_NUMBERS = (
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    17,
    18,
    19,
    20,
    21,
    23,
)
PORTRAIT_AVATAR_PATHS = frozenset(
    f"/avatars/avatar-{number:02d}.webp" for number in PORTRAIT_AVATAR_NUMBERS
)
AVATAR_PATHS = LEGACY_AVATAR_PATHS | PORTRAIT_AVATAR_PATHS
GROUP_AVATAR_PATHS = LEGACY_AVATAR_PATHS


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    avatar_url: str | None = None

    @model_validator(mode="before")
    @classmethod
    def validate_update(cls, value: Any) -> Any:
        if isinstance(value, dict):
            if not value:
                raise ValueError("At least one profile field is required.")
            if "display_name" in value and value["display_name"] is None:
                raise ValueError("Display name cannot be null.")
        return value

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value or len(value) > 100:
            raise ValueError("Display name must contain 1 to 100 characters.")
        return value

    @field_validator("avatar_url")
    @classmethod
    def validate_avatar_url(cls, value: str | None) -> str | None:
        if (
            value is not None
            and value not in AVATAR_PATHS
            and extract_custom_avatar_id(value) is None
        ):
            raise ValueError("Unsupported avatar.")
        return value


class AvatarUploadTicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_type: str = Field(min_length=1, max_length=128)
    size_bytes: int = Field(gt=0)
    display_name: str | None = None

    @field_validator("display_name")
    @classmethod
    def validate_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed or len(trimmed) > 100:
            raise ValueError("Display name must contain 1 to 100 characters.")
        return trimmed


class AvatarUploadTicketResponse(BaseModel):
    upload_ticket: str
    max_bytes: int


class ProfileResponse(BaseModel):
    id: int
    phone_number: str
    display_name: str | None
    avatar_url: str | None
    profile_complete: bool
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_utc(self, value: datetime) -> str:
        aware = (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        )
        return aware.isoformat().replace("+00:00", "Z")


class DeleteAccountChallengeResponse(BaseModel):
    challenge_id: UUID
    expires_in: int


class AccountDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation: Literal["DELETE"]
    challenge_id: UUID
    otp: str = Field(pattern=r"^\d{6}$")
