from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import Session
from app.features.contacts.models import Contact
from app.features.conversations.models import Conversation, ConversationMember
from app.features.conversations.schemas import (
    ConversationParticipantResponse,
    ConversationResponse,
    GroupConversationCreate,
)
from app.features.messages.models import Attachment, Message, MessageReceipt
from app.features.users.models import User


class ConversationOperationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


async def _begin_write(session: AsyncSession, auth: AuthenticationContext) -> None:
    session_id = auth.session.id
    user_id = auth.user.id
    # Authentication reads begin a transaction; end it before taking SQLite's
    # write lock, then revalidate the session under that lock.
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
        raise ConversationOperationError(401, "Unauthorized.")


def _direct_key(user_id: int, participant_id: int) -> str:
    first, second = sorted((user_id, participant_id))
    return f"{first}:{second}"


async def create_or_get_direct_conversation(
    session: AsyncSession, auth: AuthenticationContext, participant_id: int
) -> ConversationResponse:
    user_id = auth.user.id
    if participant_id == user_id:
        raise ConversationOperationError(
            409, "You cannot start a conversation with yourself."
        )

    await _begin_write(session, auth)
    try:
        participant = await session.get(User, participant_id)
        if participant is None or participant.deleted_at is not None:
            raise ConversationOperationError(404, "Registered user not found.")

        key = _direct_key(user_id, participant_id)
        conversation = await session.scalar(
            select(Conversation).where(Conversation.direct_key == key)
        )
        if conversation is None:
            conversation = Conversation(
                type="direct", direct_key=key, created_by_id=user_id
            )
            session.add(conversation)
            await session.flush()
            session.add_all(
                [
                    ConversationMember(
                        conversation_id=conversation.id, user_id=user_id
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
                        ConversationMember.user_id.in_((user_id, participant_id)),
                    )
                )
            ).all()
            members_by_id = {member.user_id: member for member in members}
            for member_user_id in (user_id, participant_id):
                member = members_by_id.get(member_user_id)
                if member is None:
                    session.add(
                        ConversationMember(
                            conversation_id=conversation.id, user_id=member_user_id
                        )
                    )
                elif member.left_at is not None:
                    member.left_at = None
            await session.flush()

        await session.commit()
        result = await get_conversation(session, user_id, conversation.id)
        if result is None:
            raise RuntimeError("Created conversation is not accessible to its creator.")
        return result
    except IntegrityError as exc:
        await session.rollback()
        # The unique direct_key is the final guard if another process wins the
        # race despite SQLite's write lock.
        existing = await session.scalar(
            select(Conversation).where(
                Conversation.direct_key == _direct_key(user_id, participant_id)
            )
        )
        if existing is not None:
            result = await get_conversation(session, user_id, existing.id)
            if result is not None:
                return result
        raise ConversationOperationError(
            409, "Unable to create the conversation."
        ) from exc
    except Exception:
        await session.rollback()
        raise


async def create_group_conversation(
    session: AsyncSession, auth: AuthenticationContext, payload: GroupConversationCreate
) -> ConversationResponse:
    if auth.user.id in payload.member_ids:
        raise ConversationOperationError(422, "You are already included in the group.")
    await _begin_write(session, auth)
    try:
        users = set(
            await session.scalars(
                select(User.id).where(
                    User.id.in_(payload.member_ids), User.deleted_at.is_(None)
                )
            )
        )
        if users != set(payload.member_ids):
            raise ConversationOperationError(404, "Registered user not found.")
        contacts = set(
            await session.scalars(
                select(Contact.contact_id).where(
                    Contact.owner_id == auth.user.id,
                    Contact.contact_id.in_(payload.member_ids),
                )
            )
        )
        if contacts != set(payload.member_ids):
            raise ConversationOperationError(
                409, "Groups can include only your saved contacts."
            )
        now = utc_now()
        conversation = Conversation(
            type="group",
            name=payload.name,
            avatar_url=payload.avatar_url,
            created_by_id=auth.user.id,
            created_at=now,
            updated_at=now,
        )
        session.add(conversation)
        await session.flush()
        session.add_all(
            [
                ConversationMember(
                    conversation_id=conversation.id,
                    user_id=auth.user.id,
                    role="admin",
                    joined_at=now,
                ),
                *[
                    ConversationMember(
                        conversation_id=conversation.id,
                        user_id=user_id,
                        role="member",
                        joined_at=now,
                    )
                    for user_id in payload.member_ids
                ],
            ]
        )
        await session.commit()
        result = await get_conversation(session, auth.user.id, conversation.id)
        if result is None:
            raise RuntimeError("Created group is not accessible to its creator.")
        return result
    except ConversationOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise


async def _active_group_and_actor(
    session: AsyncSession, auth: AuthenticationContext, conversation_id: int
) -> tuple[Conversation, ConversationMember]:
    row = await session.execute(
        select(Conversation, ConversationMember)
        .join(
            ConversationMember,
            ConversationMember.conversation_id == Conversation.id,
        )
        .where(
            Conversation.id == conversation_id,
            Conversation.type == "group",
            ConversationMember.user_id == auth.user.id,
            ConversationMember.left_at.is_(None),
        )
    )
    result = row.one_or_none()
    if result is None:
        raise ConversationOperationError(404, "Group not found.")
    return result


async def add_group_members(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    member_ids: list[int],
) -> ConversationResponse:
    await _begin_write(session, auth)
    try:
        conversation, actor = await _active_group_and_actor(
            session, auth, conversation_id
        )
        if actor.role != "admin":
            raise ConversationOperationError(403, "Only group admins can add members.")
        if auth.user.id in member_ids:
            raise ConversationOperationError(409, "You are already in this group.")
        users = set(
            await session.scalars(
                select(User.id).where(
                    User.id.in_(member_ids), User.deleted_at.is_(None)
                )
            )
        )
        if users != set(member_ids):
            raise ConversationOperationError(404, "Registered user not found.")
        contacts = set(
            await session.scalars(
                select(Contact.contact_id).where(
                    Contact.owner_id == auth.user.id,
                    Contact.contact_id.in_(member_ids),
                )
            )
        )
        if contacts != set(member_ids):
            raise ConversationOperationError(
                409, "Groups can include only your saved contacts."
            )
        existing = (
            await session.scalars(
                select(ConversationMember).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.user_id.in_(member_ids),
                )
            )
        ).all()
        rows = {member.user_id: member for member in existing}
        active_ids = set(
            await session.scalars(
                select(ConversationMember.user_id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.left_at.is_(None),
                )
            )
        )
        if len(active_ids | set(member_ids)) > 100:
            raise ConversationOperationError(409, "Groups can have up to 100 members.")
        now = utc_now()
        for user_id in member_ids:
            member = rows.get(user_id)
            if member is not None and member.left_at is None:
                raise ConversationOperationError(
                    409, "A selected user is already a member."
                )
            if member is None:
                session.add(
                    ConversationMember(
                        conversation_id=conversation_id,
                        user_id=user_id,
                        role="member",
                        joined_at=now,
                    )
                )
            else:
                member.role = "member"
                member.joined_at = now
                member.left_at = None
        conversation.updated_at = now
        await session.commit()
        result = await get_conversation(session, auth.user.id, conversation_id)
        if result is None:
            raise ConversationOperationError(404, "Group not found.")
        return result
    except ConversationOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise


async def _remove_group_member(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    member_id: int,
    *,
    leaving: bool,
) -> tuple[ConversationResponse | None, tuple[int, ...]]:
    await _begin_write(session, auth)
    try:
        conversation, actor = await _active_group_and_actor(
            session, auth, conversation_id
        )
        if leaving:
            member_id = auth.user.id
        elif actor.role != "admin":
            raise ConversationOperationError(
                403, "Only group admins can remove members."
            )
        target = await session.scalar(
            select(ConversationMember).where(
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.user_id == member_id,
                ConversationMember.left_at.is_(None),
            )
        )
        if target is None:
            raise ConversationOperationError(404, "Group member not found.")
        active_ids = tuple(
            await session.scalars(
                select(ConversationMember.user_id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.left_at.is_(None),
                )
            )
        )
        other_ids = tuple(user_id for user_id in active_ids if user_id != member_id)
        active_admins = await session.scalar(
            select(func.count(ConversationMember.id)).where(
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.left_at.is_(None),
                ConversationMember.role == "admin",
                ConversationMember.user_id != member_id,
            )
        )
        if target.role == "admin" and not active_admins and other_ids:
            raise ConversationOperationError(
                409, "Promote another admin before removing or leaving."
            )
        target.left_at = utc_now()
        conversation.updated_at = target.left_at
        await session.commit()
        result = (
            None
            if leaving
            else await get_conversation(session, auth.user.id, conversation_id)
        )
        return result, tuple(set(active_ids) | set(other_ids))
    except ConversationOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise


async def remove_group_member(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    member_id: int,
) -> tuple[ConversationResponse, tuple[int, ...]]:
    result, participant_ids = await _remove_group_member(
        session, auth, conversation_id, member_id, leaving=False
    )
    if result is None:
        raise RuntimeError("Removed-member update did not return the group.")
    return result, participant_ids


async def leave_group(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
) -> tuple[int, ...]:
    _, participant_ids = await _remove_group_member(
        session, auth, conversation_id, auth.user.id, leaving=True
    )
    return participant_ids


async def update_group_name(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
    name: str | None,
    avatar_url: str | None,
    update_avatar: bool,
) -> ConversationResponse:
    await _begin_write(session, auth)
    try:
        conversation, actor = await _active_group_and_actor(
            session, auth, conversation_id
        )
        if actor.role != "admin":
            raise ConversationOperationError(
                403, "Only group admins can edit group info."
            )
        if name is not None:
            conversation.name = name
        if update_avatar:
            conversation.avatar_url = avatar_url
        conversation.updated_at = utc_now()
        await session.commit()
        result = await get_conversation(session, auth.user.id, conversation_id)
        if result is None:
            raise ConversationOperationError(404, "Group not found.")
        return result
    except ConversationOperationError:
        await session.rollback()
        raise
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
            select(ConversationMember.conversation_id, ConversationMember, User)
            .join(User, User.id == ConversationMember.user_id)
            .where(
                ConversationMember.conversation_id.in_(ids),
                ConversationMember.left_at.is_(None),
            )
            .order_by(ConversationMember.conversation_id, User.id)
        )
    ).all()
    participants: dict[int, list[User]] = defaultdict(list)
    roles: dict[int, dict[int, str]] = defaultdict(dict)
    cleared_watermarks: dict[int, int | None] = {}
    for conversation_id, member, user in member_rows:
        participants[conversation_id].append(user)
        roles[conversation_id][user.id] = member.role
        if user.id == current_user_id:
            cleared_watermarks[conversation_id] = member.cleared_through_message_id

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
        .join(
            ConversationMember,
            ConversationMember.conversation_id == Message.conversation_id,
        )
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.conversation_id.in_(ids),
            ConversationMember.user_id == current_user_id,
            ConversationMember.left_at.is_(None),
            or_(
                Conversation.type == "direct",
                Message.created_at >= ConversationMember.joined_at,
            ),
            or_(
                ConversationMember.cleared_through_message_id.is_(None),
                Message.id > ConversationMember.cleared_through_message_id,
            ),
        )
        .subquery()
    )
    latest_rows = (
        await session.execute(
            select(
                ranked_messages.c.conversation_id,
                ranked_messages.c.message_id,
                ranked_messages.c.sender_id,
                ranked_messages.c.content,
                ranked_messages.c.created_at,
            ).where(ranked_messages.c.message_rank == 1)
        )
    ).all()
    latest = {row.conversation_id: row for row in latest_rows}
    latest_message_ids = [row.message_id for row in latest_rows]
    latest_attachments: dict[int, Attachment] = {}
    if latest_message_ids:
        att_rows = (
            await session.scalars(
                select(Attachment).where(Attachment.message_id.in_(latest_message_ids))
            )
        ).all()
        latest_attachments = {att.message_id: att for att in att_rows}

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
            .join(Conversation, Conversation.id == Message.conversation_id)
            .join(
                ConversationMember,
                ConversationMember.conversation_id == Message.conversation_id,
            )
            .where(
                Message.conversation_id.in_(ids),
                ConversationMember.user_id == current_user_id,
                ConversationMember.left_at.is_(None),
                or_(
                    Conversation.message_request_status.is_(None),
                    Conversation.message_request_status != "blocked",
                ),
                Message.sender_id != current_user_id,
                or_(
                    Conversation.type == "direct",
                    Message.created_at >= ConversationMember.joined_at,
                ),
                or_(
                    ConversationMember.cleared_through_message_id.is_(None),
                    Message.id > ConversationMember.cleared_through_message_id,
                ),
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
                "Deleted account"
                if other is not None and other.deleted_at is not None
                else (other.display_name or other.phone_number)
                if other
                else "Unknown contact"
            )
        )
        latest_message = latest.get(conversation.id)
        latest_attachment = (
            latest_attachments.get(latest_message.message_id)
            if latest_message is not None
            else None
        )
        latest_preview: str | None = None
        if latest_message is not None:
            if latest_message.content.strip():
                latest_preview = latest_message.content
            elif latest_attachment is not None:
                latest_preview = (
                    "Photo"
                    if latest_attachment.is_image
                    else latest_attachment.original_filename
                )
            else:
                latest_preview = latest_message.content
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
                current_user_role=roles[conversation.id][current_user_id],
                created_by_id=conversation.created_by_id,
                member_count=len(members),
                display_name=display_name,
                avatar_url=(
                    None
                    if other is not None and other.deleted_at is not None
                    else (other.avatar_url if other else conversation.avatar_url)
                ),
                participants=[
                    ConversationParticipantResponse(
                        id=user.id,
                        display_name=(
                            "Deleted account"
                            if user.deleted_at is not None
                            else user.display_name
                        ),
                        phone_number=""
                        if user.deleted_at is not None
                        else user.phone_number,
                        avatar_url=None
                        if user.deleted_at is not None
                        else user.avatar_url,
                        role=roles[conversation.id][user.id],
                        is_deleted=user.deleted_at is not None,
                    )
                    for user in members
                ],
                latest_message=latest_preview,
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
                message_request_accepted_at=conversation.message_request_accepted_at,
                cleared_through_message_id=cleared_watermarks.get(conversation.id),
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

        now = utc_now()
        if action == "accept":
            if (
                conversation.message_request_status != "pending"
                or conversation.message_requester_id == auth.user.id
            ):
                raise ConversationOperationError(
                    409, "There is no incoming message request to accept."
                )
            conversation.message_request_status = "accepted"
            conversation.message_request_accepted_at = now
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

        conversation.updated_at = now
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


async def _restored_unblock_status(
    session: AsyncSession, conversation: Conversation, blocker_id: int
) -> str:
    """Restore whether a blocked direct chat was previously accepted or pending."""
    if conversation.message_request_accepted_at is not None:
        return "accepted"
    requester_id = conversation.message_requester_id
    if requester_id is None or requester_id == blocker_id:
        return "accepted"
    saved_contact = await session.scalar(
        select(Contact.id).where(
            Contact.owner_id == blocker_id,
            Contact.contact_id == requester_id,
        )
    )
    if saved_contact is not None:
        return "accepted"
    blocker_replied = await session.scalar(
        select(Message.id)
        .where(
            Message.conversation_id == conversation.id,
            Message.sender_id == blocker_id,
        )
        .limit(1)
    )
    if blocker_replied is not None:
        return "accepted"
    return "pending"


async def unblock_conversation(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
) -> tuple[ConversationResponse, bool]:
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

        if conversation.message_request_status == "blocked":
            if conversation.message_request_blocked_by_id != auth.user.id:
                raise ConversationOperationError(
                    403,
                    "Only the user who blocked this conversation can unblock it.",
                )
            conversation.message_request_status = await _restored_unblock_status(
                session, conversation, auth.user.id
            )
            conversation.message_request_blocked_by_id = None
            conversation.updated_at = utc_now()
            await session.commit()
            result = await get_conversation(session, auth.user.id, conversation_id)
            if result is None:
                raise ConversationOperationError(404, "Conversation not found.")
            return result, True

        if conversation.message_request_status == "accepted" or (
            conversation.message_request_status == "pending"
            and conversation.message_requester_id != auth.user.id
        ):
            await session.commit()
            result = await get_conversation(session, auth.user.id, conversation_id)
            if result is None:
                raise ConversationOperationError(404, "Conversation not found.")
            return result, False

        raise ConversationOperationError(409, "This conversation is not blocked.")
    except ConversationOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise


async def clear_conversation(
    session: AsyncSession,
    auth: AuthenticationContext,
    conversation_id: int,
) -> ConversationResponse:
    """Persist per-user clear-history message-ID watermark atomically."""
    await _begin_write(session, auth)
    try:
        member = await session.scalar(
            select(ConversationMember).where(
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.user_id == auth.user.id,
                ConversationMember.left_at.is_(None),
            )
        )
        if member is None:
            raise ConversationOperationError(404, "Conversation not found.")

        latest_message_id = await session.scalar(
            select(func.max(Message.id)).where(
                Message.conversation_id == conversation_id
            )
        )
        if latest_message_id is not None and (
            member.cleared_through_message_id is None
            or latest_message_id > member.cleared_through_message_id
        ):
            member.cleared_through_message_id = latest_message_id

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
