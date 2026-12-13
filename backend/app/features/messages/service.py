from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import Session
from app.features.contacts.models import Contact
from app.features.conversations.models import Conversation, ConversationMember
from app.features.messages.models import Message, MessageReceipt
from app.features.messages.schemas import MessagePage, MessageResponse, ReceiptUpdate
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
    is_group: bool = False


@dataclass(frozen=True)
class ReceiptSubmission:
    receipts: tuple[ReceiptUpdate, ...]
    changed_receipts: tuple[ReceiptUpdate, ...]
    participant_ids: tuple[int, ...]
    is_group: bool = False


async def current_group_member_ids(
    session: AsyncSession, conversation_id: int, *, as_of=None
) -> tuple[int, ...] | None:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None or conversation.type != "group":
        return None
    query = select(ConversationMember.user_id).where(
        ConversationMember.conversation_id == conversation_id,
        ConversationMember.left_at.is_(None),
    )
    if as_of is not None:
        query = query.where(ConversationMember.joined_at <= as_of)
    return tuple(await session.scalars(query))


async def _begin_write(session: AsyncSession, auth: AuthenticationContext) -> None:
    session_id = auth.session.id
    user_id = auth.user.id
    await session.commit()
    await session.execute(text("BEGIN IMMEDIATE"))
    current = await session.scalar(
        select(Session)
        .where(Session.id == session_id)
        .execution_options(populate_existing=True)
    )
    if (
        current is None
        or current.user_id != user_id
        or current.revoked_at is not None
        or current.expires_at <= utc_now()
    ):
        await session.rollback()
        raise MessageOperationError(401, "Unauthorized.")


def _to_response(
    message: Message, sender: User, status: str = "sent"
) -> MessageResponse:
    return MessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        client_message_id=message.client_message_id,
        content=message.content,
        created_at=message.created_at,
        sender_name=sender.display_name or sender.phone_number,
        sender_avatar_url=sender.avatar_url,
        status=status,
    )


async def _page_responses(
    session: AsyncSession,
    user_id: int,
    rows: list[tuple[Message, User]],
    *,
    hide_read: bool = False,
) -> list[MessageResponse]:
    outgoing_ids = [message.id for message, _ in rows if message.sender_id == user_id]
    receipt_counts: dict[int, tuple[int, int, int]] = {}
    if outgoing_ids:
        counts = (
            await session.execute(
                select(
                    MessageReceipt.message_id,
                    func.count(MessageReceipt.id),
                    func.count(MessageReceipt.delivered_at),
                    func.count(MessageReceipt.read_at),
                )
                .where(MessageReceipt.message_id.in_(outgoing_ids))
                .group_by(MessageReceipt.message_id)
            )
        ).all()
        receipt_counts = {
            message_id: (total, delivered, read)
            for message_id, total, delivered, read in counts
        }
    responses = []
    for message, sender in rows:
        status = "sent"
        if message.sender_id == user_id:
            total, delivered, read = receipt_counts.get(message.id, (0, 0, 0))
            if total > 0 and read == total and not hide_read:
                status = "read"
            elif total > 0 and delivered == total:
                status = "delivered"
        responses.append(_to_response(message, sender, status))
    return responses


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

    user_id = auth.user.id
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
                ConversationMember.user_id == user_id,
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

        if (
            conversation.type == "direct"
            and conversation.message_request_status == "blocked"
        ):
            await session.rollback()
            raise MessageOperationError(403, "This conversation is blocked.")
        if (
            conversation.type == "direct"
            and conversation.message_request_status == "pending"
            and conversation.message_requester_id != user_id
        ):
            await session.rollback()
            raise MessageOperationError(
                403, "Accept this message request before replying."
            )

        existing = await session.scalar(
            select(Message).where(
                Message.sender_id == user_id,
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
            response = (
                await _page_responses(
                    session,
                    user_id,
                    [(existing, sender)],
                    hide_read=(
                        conversation.type == "direct"
                        and conversation.message_request_status == "pending"
                        and conversation.message_requester_id == user_id
                    ),
                )
            )[0]
            participants = tuple(
                await session.scalars(
                    select(ConversationMember.user_id).where(
                        ConversationMember.conversation_id == conversation_id,
                        ConversationMember.left_at.is_(None),
                    )
                )
            )
            await session.commit()
            return MessageSubmission(
                response, participants, conversation.type == "group"
            )

        now = utc_now()
        message = Message(
            conversation_id=conversation_id,
            sender_id=user_id,
            client_message_id=client_message_id,
            content=content,
            created_at=now,
        )
        session.add(message)
        await session.flush()

        recipient_ids = tuple(
            member_user_id
            for member_user_id in await session.scalars(
                select(ConversationMember.user_id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.left_at.is_(None),
                )
            )
            if member_user_id != user_id
        )
        session.add_all(
            MessageReceipt(message_id=message.id, user_id=member_user_id)
            for member_user_id in recipient_ids
        )
        if (
            conversation.type == "direct"
            and conversation.message_request_status is None
        ):
            recipient_id = recipient_ids[0] if recipient_ids else None
            recipient_saved_sender = (
                await session.scalar(
                    select(Contact.id).where(
                        Contact.owner_id == recipient_id,
                        Contact.contact_id == user_id,
                    )
                )
                if recipient_id is not None
                else None
            )
            conversation.message_request_status = (
                "accepted" if recipient_saved_sender is not None else "pending"
            )
            conversation.message_requester_id = user_id
        conversation.updated_at = now
        await session.flush()
        response = _to_response(message, auth.user)
        await session.commit()
        return MessageSubmission(
            response, (user_id, *recipient_ids), conversation.type == "group"
        )
    except IntegrityError as exc:
        await session.rollback()
        existing = await session.scalar(
            select(Message).where(
                Message.sender_id == user_id,
                Message.client_message_id == client_message_id,
            )
        )
        if (
            existing is not None
            and existing.conversation_id == conversation_id
            and existing.content == content
        ):
            sender = await session.get(User, user_id)
            if sender is None:
                raise MessageOperationError(401, "Unauthorized.") from exc
            conversation = await session.get(Conversation, conversation_id)
            hide_read = bool(
                conversation is not None
                and conversation.type == "direct"
                and conversation.message_request_status == "pending"
                and conversation.message_requester_id == user_id
            )
            participant_ids = tuple(
                await session.scalars(
                    select(ConversationMember.user_id).where(
                        ConversationMember.conversation_id == conversation_id,
                        ConversationMember.left_at.is_(None),
                    )
                )
            )
            response = (
                await _page_responses(
                    session,
                    user_id,
                    [(existing, sender)],
                    hide_read=hide_read,
                )
            )[0]
            return MessageSubmission(
                response,
                participant_ids,
                bool(conversation is not None and conversation.type == "group"),
            )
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

    membership = await session.execute(
        select(Conversation, ConversationMember)
        .join(
            ConversationMember,
            ConversationMember.conversation_id == Conversation.id,
        )
        .where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user_id,
            ConversationMember.left_at.is_(None),
        )
    )
    member_row = membership.one_or_none()
    conversation, member = member_row if member_row is not None else (None, None)
    if conversation is None:
        raise MessageOperationError(404, "Conversation not found.")
    hide_read = (
        conversation.type == "direct"
        and conversation.message_request_status == "pending"
        and conversation.message_requester_id == user_id
    )

    query = (
        select(Message, User)
        .join(User, User.id == Message.sender_id)
        .where(Message.conversation_id == conversation_id)
    )
    if conversation.type == "group":
        query = query.where(Message.created_at >= member.joined_at)
    if member.cleared_through_message_id is not None:
        query = query.where(Message.id > member.cleared_through_message_id)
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
            messages=await _page_responses(
                session, user_id, selected, hide_read=hide_read
            ),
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
            messages=await _page_responses(
                session, user_id, selected, hide_read=hide_read
            ),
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
        messages=await _page_responses(session, user_id, selected, hide_read=hide_read),
        has_more=has_more,
        next_before_id=selected[0][0].id if has_more and selected else None,
        next_after_id=None,
    )


async def acknowledge_receipts(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    *,
    status: str,
    message_ids: list[int],
) -> ReceiptSubmission:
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
                ConversationMember.user_id == auth.user.id,
                ConversationMember.left_at.is_(None),
            )
        )
        if conversation is None:
            raise MessageOperationError(404, "Conversation not found.")
        if (
            conversation.type == "direct"
            and conversation.message_request_status == "blocked"
        ):
            raise MessageOperationError(403, "This conversation is blocked.")
        if (
            status == "read"
            and conversation.type == "direct"
            and conversation.message_request_status == "pending"
            and conversation.message_requester_id != auth.user.id
        ):
            raise MessageOperationError(
                403, "Accept this message request before marking messages read."
            )

        rows = (
            await session.execute(
                select(Message, MessageReceipt)
                .join(MessageReceipt, MessageReceipt.message_id == Message.id)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.id.in_(message_ids),
                    Message.sender_id != auth.user.id,
                    MessageReceipt.user_id == auth.user.id,
                )
            )
        ).all()
        if len(rows) != len(message_ids):
            raise MessageOperationError(404, "Receipt messages not found.")

        now = utc_now()
        updates: list[ReceiptUpdate] = []
        changed: list[ReceiptUpdate] = []
        for message, receipt in rows:
            modified = False
            if receipt.delivered_at is None:
                receipt.delivered_at = receipt.read_at or now
                modified = True
            if status == "read" and receipt.read_at is None:
                receipt.read_at = max(receipt.delivered_at or now, now)
                modified = True
            update = ReceiptUpdate(
                conversation_id=conversation_id,
                message_id=message.id,
                user_id=auth.user.id,
                delivered_at=receipt.delivered_at,
                read_at=receipt.read_at,
            )
            updates.append(update)
            if modified:
                changed.append(update)

        participant_ids = tuple(
            await session.scalars(
                select(ConversationMember.user_id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.left_at.is_(None),
                )
            )
        )
        await session.commit()
        return ReceiptSubmission(
            tuple(updates),
            tuple(changed),
            participant_ids,
            conversation.type == "group",
        )
    except MessageOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise
