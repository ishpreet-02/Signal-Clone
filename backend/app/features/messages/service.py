from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import Session
from app.features.conversations.models import Conversation, ConversationMember
from app.features.messages.models import Message, MessageReceipt
from app.features.messages.schemas import MessagePage, MessageResponse
from app.features.users.models import User


class MessageOperationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class MessageSubmission:
    message: MessageResponse
    participant_ids: tuple[int, ...]


async def _begin_write(session: AsyncSession, auth: AuthenticationContext) -> None:
    await session.commit()
    await session.execute(text("BEGIN IMMEDIATE"))
    current = await session.scalar(
        select(Session)
        .where(Session.id == auth.session.id)
        .execution_options(populate_existing=True)
    )
    if (
        current is None
        or current.user_id != auth.user.id
        or current.revoked_at is not None
        or current.expires_at <= utc_now()
    ):
        await session.rollback()
        raise MessageOperationError(401, "Unauthorized.")


def _to_response(message: Message, sender: User) -> MessageResponse:
    return MessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        client_message_id=message.client_message_id,
        content=message.content,
        created_at=message.created_at,
        sender_name=sender.display_name or sender.phone_number,
        sender_avatar_url=sender.avatar_url,
    )


async def submit_message(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    *,
    client_message_id: UUID,
    content: str,
) -> MessageSubmission:
    content = content.strip()
    if not content:
        raise MessageOperationError(422, "Message content cannot be empty.")
    if len(content) > 10000:
        raise MessageOperationError(422, "Message content is too long.")

    await _begin_write(session, auth)
    try:
        conversation = await session.scalar(
            select(Conversation)
            .join(
                ConversationMember,
                Conversation.id == ConversationMember.conversation_id,
            )
            .where(
                Conversation.id == conversation_id,
                Conversation.type == "direct",
                ConversationMember.user_id == auth.user.id,
                ConversationMember.left_at.is_(None),
            )
        )
        if conversation is None:
            exists = await session.scalar(
                select(Conversation.id).where(Conversation.id == conversation_id)
            )
            await session.rollback()
            if exists is None:
                raise MessageOperationError(404, "Conversation not found.")
            raise MessageOperationError(404, "Conversation not found.")

        if conversation.message_request_status == "blocked":
            await session.rollback()
            raise MessageOperationError(403, "This conversation is blocked.")
        if (
            conversation.message_request_status == "pending"
            and conversation.message_requester_id != auth.user.id
        ):
            await session.rollback()
            raise MessageOperationError(
                403, "Accept this message request before replying."
            )

        existing = await session.scalar(
            select(Message).where(
                Message.sender_id == auth.user.id,
                Message.client_message_id == client_message_id,
            )
        )
        if existing is not None:
            if (
                existing.conversation_id != conversation_id
                or existing.content != content
            ):
                await session.rollback()
                raise MessageOperationError(
                    409,
                    "This message identifier was already used for different content.",
                )
            sender = auth.user
            response = _to_response(existing, sender)
            participants = tuple(
                await session.scalars(
                    select(ConversationMember.user_id).where(
                        ConversationMember.conversation_id == conversation_id,
                        ConversationMember.left_at.is_(None),
                    )
                )
            )
            await session.commit()
            return MessageSubmission(response, participants)

        now = utc_now()
        message = Message(
            conversation_id=conversation_id,
            sender_id=auth.user.id,
            client_message_id=client_message_id,
            content=content,
            created_at=now,
        )
        session.add(message)
        await session.flush()

        recipient_ids = tuple(
            user_id
            for user_id in await session.scalars(
                select(ConversationMember.user_id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.left_at.is_(None),
                )
            )
            if user_id != auth.user.id
        )
        session.add_all(
            MessageReceipt(message_id=message.id, user_id=user_id)
            for user_id in recipient_ids
        )
        if conversation.message_request_status is None:
            conversation.message_request_status = "pending"
            conversation.message_requester_id = auth.user.id
        conversation.updated_at = now
        await session.flush()
        response = _to_response(message, auth.user)
        await session.commit()
        return MessageSubmission(response, (auth.user.id, *recipient_ids))
    except IntegrityError as exc:
        await session.rollback()
        existing = await session.scalar(
            select(Message).where(
                Message.sender_id == auth.user.id,
                Message.client_message_id == client_message_id,
            )
        )
        if (
            existing is not None
            and existing.conversation_id == conversation_id
            and existing.content == content
        ):
            participant_ids = tuple(
                await session.scalars(
                    select(ConversationMember.user_id).where(
                        ConversationMember.conversation_id == conversation_id,
                        ConversationMember.left_at.is_(None),
                    )
                )
            )
            return MessageSubmission(_to_response(existing, auth.user), participant_ids)
        if existing is not None:
            raise MessageOperationError(
                409, "This message identifier was already used for different content."
            ) from exc
        raise MessageOperationError(500, "Unable to save this message.") from exc
    except Exception:
        await session.rollback()
        raise


async def get_message_page(
    session: AsyncSession,
    user_id: int,
    conversation_id: int,
    *,
    limit: int,
    before_id: int | None = None,
    after_id: int | None = None,
) -> MessagePage:
    if before_id is not None and after_id is not None:
        raise MessageOperationError(422, "Use either before_id or after_id.")

    member = await session.scalar(
        select(ConversationMember.id).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user_id,
            ConversationMember.left_at.is_(None),
        )
    )
    if member is None:
        raise MessageOperationError(404, "Conversation not found.")

    query = (
        select(Message, User)
        .join(User, User.id == Message.sender_id)
        .where(Message.conversation_id == conversation_id)
    )
    if before_id is not None:
        rows = (
            await session.execute(
                query.where(Message.id < before_id)
                .order_by(Message.id.desc())
                .limit(limit + 1)
            )
        ).all()
        has_more = len(rows) > limit
        selected = list(reversed(rows[:limit]))
        return MessagePage(
            messages=[_to_response(message, sender) for message, sender in selected],
            has_more=has_more,
            next_before_id=selected[0][0].id if has_more and selected else None,
            next_after_id=None,
        )

    if after_id is not None:
        rows = (
            await session.execute(
                query.where(Message.id > after_id)
                .order_by(Message.id.asc())
                .limit(limit + 1)
            )
        ).all()
        selected = rows[:limit]
        has_more = len(rows) > limit
        return MessagePage(
            messages=[_to_response(message, sender) for message, sender in selected],
            has_more=has_more,
            next_before_id=None,
            next_after_id=selected[-1][0].id if selected and has_more else None,
        )

    rows = (
        await session.execute(query.order_by(Message.id.desc()).limit(limit + 1))
    ).all()
    has_more = len(rows) > limit
    selected = list(reversed(rows[:limit]))
    return MessagePage(
        messages=[_to_response(message, sender) for message, sender in selected],
        has_more=has_more,
        next_before_id=selected[0][0].id if has_more and selected else None,
        next_after_id=None,
    )
