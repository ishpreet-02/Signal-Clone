import re
from datetime import UTC, datetime

from pydantic import BaseModel, field_serializer, field_validator

PHONE_NUMBER_PATTERN = re.compile(r"^\+[1-9][0-9]{1,14}$", re.ASCII)


class ContactCreate(BaseModel):
    contact_user_id: int


class ContactResponse(BaseModel):
    id: int
    phone_number: str
    display_name: str | None
    avatar_url: str | None
    created_at: datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> str:
        if value.tzinfo is None:
            aware = value.replace(tzinfo=UTC)
        else:
            aware = value.astimezone(UTC)
        return aware.isoformat().replace("+00:00", "Z")


class ContactUserResponse(BaseModel):
    id: int
    phone_number: str
    display_name: str | None
    avatar_url: str | None


class PhoneNumberQuery(BaseModel):
    phone_number: str

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, value: str) -> str:
        value = value.strip()
        if not PHONE_NUMBER_PATTERN.fullmatch(value):
            raise ValueError("Phone number must use international format.")
        return value


class ContactListResponse(BaseModel):
    items: list[ContactResponse]
