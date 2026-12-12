from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import Session
from app.features.conversations.models import Conversation, ConversationMember
from app.features.conversations.schemas import (
    ConversationParticipantResponse,
    ConversationResponse,
)
from app.features.messages.models import Message, MessageReceipt
from app.features.users.models import User


class ConversationOperationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


async def _begin_write(session: AsyncSession, auth: AuthenticationContext) -> None:
    # Authentication reads begin a transaction; end it before taking SQLite's
    # write lock, then revalidate the session under that lock.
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
        raise ConversationOperationError(401, "Unauthorized.")


def _direct_key(user_id: int, participant_id: int) -> str:
    first, second = sorted((user_id, participant_id))
    return f"{first}:{second}"


async def create_or_get_direct_conversation(
    session: AsyncSession, auth: AuthenticationContext, participant_id: int
) -> ConversationResponse:
    if participant_id == auth.user.id:
        raise ConversationOperationError(
            409, "You cannot start a conversation with yourself."
        )

    await _begin_write(session, auth)
    try:
        participant = await session.get(User, participant_id)
        if participant is None:
            raise ConversationOperationError(404, "Registered user not found.")

        key = _direct_key(auth.user.id, participant_id)
        conversation = await session.scalar(
            select(Conversation).where(Conversation.direct_key == key)
        )
        if conversation is None:
            conversation = Conversation(
                type="direct", direct_key=key, created_by_id=auth.user.id
            )
            session.add(conversation)
            await session.flush()
            session.add_all(
                [
                    ConversationMember(
                        conversation_id=conversation.id, user_id=auth.user.id
                    ),
                    ConversationMember(
                        conversation_id=conversation.id, user_id=participant_id
                    ),
                ]
            )
            await session.flush()
        else:
            members = (
                await session.scalars(
                    select(ConversationMember).where(
                        ConversationMember.conversation_id == conversation.id,
                        ConversationMember.user_id.in_((auth.user.id, participant_id)),
                    )
                )
            ).all()
            members_by_id = {member.user_id: member for member in members}
            for user_id in (auth.user.id, participant_id):
                member = members_by_id.get(user_id)
                if member is None:
                    session.add(
                        ConversationMember(
                            conversation_id=conversation.id, user_id=user_id
                        )
                    )
                elif member.left_at is not None:
                    member.left_at = None
            await session.flush()

        await session.commit()
        result = await get_conversation(session, auth.user.id, conversation.id)
        if result is None:
            raise RuntimeError("Created conversation is not accessible to its creator.")
        return result
    except IntegrityError as exc:
        await session.rollback()
        # The unique direct_key is the final guard if another process wins the
        # race despite SQLite's write lock.
        existing = await session.scalar(
            select(Conversation).where(
                Conversation.direct_key == _direct_key(auth.user.id, participant_id)
            )
        )
        if existing is not None:
            result = await get_conversation(session, auth.user.id, existing.id)
            if result is not None:
                return result
        raise ConversationOperationError(
            409, "Unable to create the conversation."
        ) from exc
    except Exception:
        await session.rollback()
        raise


async def _load_conversation_responses(
    session: AsyncSession, conversations: list[Conversation], current_user_id: int
) -> list[ConversationResponse]:
    if not conversations:
        return []
    ids = [conversation.id for conversation in conversations]

    member_rows = (
        await session.execute(
            select(ConversationMember.conversation_id, User)
            .join(User, User.id == ConversationMember.user_id)
            .where(
                ConversationMember.conversation_id.in_(ids),
                ConversationMember.left_at.is_(None),
            )
            .order_by(ConversationMember.conversation_id, User.id)
        )
    ).all()
    participants: dict[int, list[User]] = defaultdict(list)
    for conversation_id, user in member_rows:
        participants[conversation_id].append(user)

    ranked_messages = (
        select(
            Message.id.label("message_id"),
            Message.conversation_id.label("conversation_id"),
            Message.sender_id.label("sender_id"),
            Message.content.label("content"),
            Message.created_at.label("created_at"),
            func.row_number()
            .over(
                partition_by=Message.conversation_id,
                order_by=(Message.created_at.desc(), Message.id.desc()),
            )
            .label("message_rank"),
        )
        .where(Message.conversation_id.in_(ids))
        .subquery()
    )
    latest_rows = (
        await session.execute(
            select(
                ranked_messages.c.conversation_id,
                ranked_messages.c.sender_id,
                ranked_messages.c.content,
                ranked_messages.c.created_at,
            ).where(ranked_messages.c.message_rank == 1)
        )
    ).all()
    latest = {row.conversation_id: row for row in latest_rows}

    read_receipt_exists = (
        select(MessageReceipt.id)
        .where(
            MessageReceipt.message_id == Message.id,
            MessageReceipt.user_id == current_user_id,
            MessageReceipt.read_at.is_not(None),
        )
        .exists()
    )
    unread_rows = (
        await session.execute(
            select(Message.conversation_id, func.count(Message.id))
            .where(
                Message.conversation_id.in_(ids),
                Message.sender_id != current_user_id,
                ~read_receipt_exists,
            )
            .group_by(Message.conversation_id)
        )
    ).all()
    unread_counts = {conversation_id: count for conversation_id, count in unread_rows}

    responses = []
    activity_times: dict[int, datetime] = {}
    for conversation in conversations:
        members = participants[conversation.id]
        others = [user for user in members if user.id != current_user_id]
        other = others[0] if conversation.type == "direct" and others else None
        display_name = (
            conversation.name
            if conversation.type == "group"
            else (
                (other.display_name or other.phone_number)
                if other
                else "Unknown contact"
            )
        )
        latest_message = latest.get(conversation.id)
        activity_at = max(
            conversation.updated_at,
            (
                latest_message.created_at
                if latest_message is not None
                else conversation.updated_at
            ),
        )
        activity_times[conversation.id] = activity_at
        responses.append(
            ConversationResponse(
                id=conversation.id,
                type=conversation.type,
                display_name=display_name,
                avatar_url=other.avatar_url if other else None,
                participants=[
                    ConversationParticipantResponse(
                        id=user.id,
                        display_name=user.display_name,
                        phone_number=user.phone_number,
                        avatar_url=user.avatar_url,
                    )
                    for user in members
                ],
                latest_message=latest_message.content if latest_message else None,
                latest_message_sender_id=(
                    latest_message.sender_id if latest_message else None
                ),
                latest_message_at=latest_message.created_at if latest_message else None,
                latest_activity_at=activity_at,
                unread_count=unread_counts.get(conversation.id, 0),
                message_request_status=conversation.message_request_status,
                message_request_direction=(
                    "incoming"
                    if conversation.message_requester_id != current_user_id
                    else "outgoing"
                )
                if conversation.message_request_status is not None
                else None,
                message_request_blocked_by_me=(
                    conversation.message_request_blocked_by_id == current_user_id
                ),
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
            )
        )
    responses.sort(key=lambda item: (activity_times[item.id], item.id), reverse=True)
    return responses


async def list_conversations(
    session: AsyncSession, user_id: int
) -> list[ConversationResponse]:
    conversations = (
        await session.scalars(
            select(Conversation)
            .join(
                ConversationMember,
                ConversationMember.conversation_id == Conversation.id,
            )
            .where(
                ConversationMember.user_id == user_id,
                ConversationMember.left_at.is_(None),
            )
        )
    ).all()
    return await _load_conversation_responses(session, list(conversations), user_id)


async def get_conversation(
    session: AsyncSession, user_id: int, conversation_id: int
) -> ConversationResponse | None:
    conversation = await session.scalar(
        select(Conversation)
        .join(
            ConversationMember,
            ConversationMember.conversation_id == Conversation.id,
        )
        .where(
            Conversation.id == conversation_id,
            ConversationMember.user_id == user_id,
            ConversationMember.left_at.is_(None),
        )
    )
    if conversation is None:
        return None
    responses = await _load_conversation_responses(session, [conversation], user_id)
    return responses[0] if responses else None


async def update_message_request(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    action: str,
) -> ConversationResponse:
    await _begin_write(session, auth)
    try:
        conversation = await session.scalar(
            select(Conversation)
            .join(
                ConversationMember,
                ConversationMember.conversation_id == Conversation.id,
            )
            .where(
                Conversation.id == conversation_id,
                Conversation.type == "direct",
                ConversationMember.user_id == auth.user.id,
                ConversationMember.left_at.is_(None),
            )
        )
        if conversation is None:
            raise ConversationOperationError(404, "Conversation not found.")

        if action == "accept":
            if (
                conversation.message_request_status != "pending"
                or conversation.message_requester_id == auth.user.id
            ):
                raise ConversationOperationError(
                    409, "There is no incoming message request to accept."
                )
            conversation.message_request_status = "accepted"
        elif action == "block":
            if conversation.message_request_status == "blocked":
                if conversation.message_request_blocked_by_id == auth.user.id:
                    await session.commit()
                    result = await get_conversation(
                        session, auth.user.id, conversation_id
                    )
                    if result is None:
                        raise ConversationOperationError(404, "Conversation not found.")
                    return result
                raise ConversationOperationError(409, "This conversation is blocked.")
            if (
                conversation.message_request_status == "pending"
                and conversation.message_requester_id == auth.user.id
            ):
                raise ConversationOperationError(
                    409, "Only the recipient can block a pending message request."
                )
            if conversation.message_request_status not in {"pending", "accepted"}:
                raise ConversationOperationError(
                    409, "There is no message request to block."
                )
            conversation.message_request_status = "blocked"
            conversation.message_request_blocked_by_id = auth.user.id
        else:
            raise ConversationOperationError(404, "Request action not found.")

        conversation.updated_at = utc_now()
        await session.commit()
        result = await get_conversation(session, auth.user.id, conversation_id)
        if result is None:
            raise ConversationOperationError(404, "Conversation not found.")
        return result
    except ConversationOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise
