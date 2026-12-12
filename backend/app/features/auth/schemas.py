import re
from uuid import UUID

from pydantic import BaseModel, field_validator

PHONE_NUMBER_PATTERN = re.compile(r"^\+[1-9][0-9]{1,14}$", re.ASCII)


class OTPRequest(BaseModel):
    phone_number: str

    @field_validator("phone_number")
    @classmethod
    def normalize_phone_number(cls, value: str) -> str:
        normalized_value = value.strip()
        if not PHONE_NUMBER_PATTERN.fullmatch(normalized_value):
            raise ValueError(
                "Phone number must use international format, for example +919876543210."
            )
        return normalized_value


class OTPRequestResponse(BaseModel):
    challenge_id: UUID
    expires_in: int
    resend_after: int
    message: str
