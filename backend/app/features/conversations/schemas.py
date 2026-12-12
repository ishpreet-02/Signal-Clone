from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, field_serializer


class DirectConversationCreate(BaseModel):
    participant_user_id: int


class ConversationParticipantResponse(BaseModel):
    id: int
    display_name: str | None
    phone_number: str
    avatar_url: str | None


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    display_name: str
    avatar_url: str | None
    participants: list[ConversationParticipantResponse]
    latest_message: str | None
    latest_message_sender_id: int | None
    latest_message_at: datetime | None
    latest_activity_at: datetime
    unread_count: int
    created_at: datetime
    updated_at: datetime

    @field_serializer(
        "latest_message_at", "latest_activity_at", "created_at", "updated_at"
    )
    def serialize_utc(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            aware = value.replace(tzinfo=UTC)
        else:
            aware = value.astimezone(UTC)
        return aware.isoformat().replace("+00:00", "Z")
