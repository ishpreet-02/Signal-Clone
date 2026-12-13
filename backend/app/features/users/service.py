from dataclasses import dataclass
from datetime import timedelta
from secrets import compare_digest

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.time import utc_now
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import OTPChallenge, Session
from app.features.contacts.models import Contact
from app.features.conversations.models import Conversation, ConversationMember
from app.features.users.models import User
from app.features.users.schemas import (
    AccountDeleteRequest,
    DeleteAccountChallengeResponse,
    ProfileResponse,
    ProfileUpdate,
)


class UserOperationError(Exception):
    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.detail = detail
        self.headers = headers or {}
        super().__init__(detail)


@dataclass(frozen=True)
class AccountDeletionOutcome:
    deleted_user_id: int
    affected_conversations: tuple[tuple[int, tuple[int, ...]], ...]


def is_profile_complete(user: User) -> bool:
    return bool(
        user.deleted_at is None and user.display_name and user.display_name.strip()
    )


def profile_response(user: User) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        phone_number=user.phone_number,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        profile_complete=is_profile_complete(user),
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


async def _begin_write(session: AsyncSession, auth: AuthenticationContext) -> User:
    session_id = auth.session.id
    user_id = auth.user.id
    await session.commit()
    await session.execute(text("BEGIN IMMEDIATE"))
    current = await session.scalar(
        select(Session)
        .where(Session.id == session_id)
        .execution_options(populate_existing=True)
    )
    user = await session.scalar(
        select(User).where(User.id == user_id).execution_options(populate_existing=True)
    )
    if (
        current is None
        or current.user_id != user_id
        or current.revoked_at is not None
        or current.expires_at <= utc_now()
        or user is None
        or user.deleted_at is not None
    ):
        await session.rollback()
        raise UserOperationError(401, "Unauthorized.")
    return user


async def update_profile(
    session: AsyncSession, user: User, update_data: ProfileUpdate
) -> ProfileResponse:
    for field, value in update_data.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    await session.flush()
    result = profile_response(user)
    await session.commit()
    return result


async def create_delete_challenge(
    session: AsyncSession,
    auth: AuthenticationContext,
    settings: Settings,
) -> DeleteAccountChallengeResponse:
    user = await _begin_write(session, auth)
    try:
        now = utc_now()
        hourly_window_start = now - timedelta(hours=1)
        request_count = await session.scalar(
            select(func.count())
            .select_from(OTPChallenge)
            .where(
                OTPChallenge.phone_number == user.phone_number,
                OTPChallenge.created_at >= hourly_window_start,
            )
        )
        if (
            request_count is not None
            and request_count >= settings.otp_max_requests_per_hour
        ):
            raise UserOperationError(
                429,
                "Too many verification code requests. Please try again later.",
                headers={"Retry-After": "3600"},
            )
        challenge = OTPChallenge(
            phone_number=user.phone_number,
            expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
        )
        session.add(challenge)
        await session.flush()
        result = DeleteAccountChallengeResponse(
            challenge_id=challenge.id,
            expires_in=settings.otp_expire_minutes * 60,
        )
        await session.commit()
        return result
    except UserOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise


async def delete_account(
    session: AsyncSession,
    auth: AuthenticationContext,
    payload: AccountDeleteRequest,
    settings: Settings,
) -> AccountDeletionOutcome:
    user = await _begin_write(session, auth)
    user_id = user.id
    old_phone = user.phone_number
    now = utc_now()
    try:
        challenge = await session.get(OTPChallenge, payload.challenge_id)
        if challenge is None or challenge.phone_number != old_phone:
            raise UserOperationError(400, "Verification failed.")
        if challenge.consumed_at is not None or challenge.expires_at <= now:
            raise UserOperationError(400, "Verification code is invalid or expired.")
        if challenge.attempt_count >= settings.otp_max_attempts:
            raise UserOperationError(
                429,
                "Too many failed verification attempts. Request a new code.",
            )
        if not compare_digest(payload.otp, settings.mock_otp):
            challenge.attempt_count += 1
            await session.commit()
            raise UserOperationError(400, "Verification failed.")

        # Consume current and open OTP challenges for this phone number.
        challenge.consumed_at = now
        await session.execute(
            update(OTPChallenge)
            .where(
                OTPChallenge.phone_number == old_phone,
                OTPChallenge.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )

        # Remove directional contact rows in both directions.
        await session.execute(
            delete(Contact).where(
                or_(Contact.owner_id == user_id, Contact.contact_id == user_id)
            )
        )

        # Revoke all sessions owned by the deleted account.
        await session.execute(
            update(Session)
            .where(Session.user_id == user_id, Session.revoked_at.is_(None))
            .values(revoked_at=now)
        )

        affected_conversations: list[tuple[int, tuple[int, ...]]] = []

        # Leave all active groups and deterministically promote an admin if sole admin.
        group_rows = (
            await session.execute(
                select(Conversation, ConversationMember)
                .join(
                    ConversationMember,
                    ConversationMember.conversation_id == Conversation.id,
                )
                .where(
                    Conversation.type == "group",
                    ConversationMember.user_id == user_id,
                    ConversationMember.left_at.is_(None),
                )
            )
        ).all()
        for conversation, membership in group_rows:
            membership.left_at = now
            conversation.updated_at = now
            remaining = (
                await session.scalars(
                    select(ConversationMember)
                    .join(User, User.id == ConversationMember.user_id)
                    .where(
                        ConversationMember.conversation_id == conversation.id,
                        ConversationMember.user_id != user_id,
                        ConversationMember.left_at.is_(None),
                        User.deleted_at.is_(None),
                    )
                    .order_by(
                        ConversationMember.joined_at.asc(),
                        ConversationMember.user_id.asc(),
                    )
                )
            ).all()
            if remaining:
                if membership.role == "admin" and not any(
                    member.role == "admin" for member in remaining
                ):
                    remaining[0].role = "admin"
                affected_conversations.append(
                    (conversation.id, tuple(member.user_id for member in remaining))
                )

        # Notify remaining direct conversation peers so UI renders tombstone cleanly.
        direct_peers = (
            await session.execute(
                select(ConversationMember.conversation_id, ConversationMember.user_id)
                .join(
                    Conversation, Conversation.id == ConversationMember.conversation_id
                )
                .join(User, User.id == ConversationMember.user_id)
                .where(
                    Conversation.type == "direct",
                    ConversationMember.conversation_id.in_(
                        select(ConversationMember.conversation_id).where(
                            ConversationMember.user_id == user_id,
                            ConversationMember.left_at.is_(None),
                        )
                    ),
                    ConversationMember.user_id != user_id,
                    ConversationMember.left_at.is_(None),
                    User.deleted_at.is_(None),
                )
            )
        ).all()
        for conversation_id, peer_id in direct_peers:
            affected_conversations.append((conversation_id, (peer_id,)))

        # Anonymize user identity and release phone number without breaking FKs.
        user.phone_number = f"del:{user_id}"
        user.display_name = "Deleted account"
        user.avatar_url = None
        user.last_seen_at = None
        user.deleted_at = now
        user.updated_at = now

        await session.commit()
        return AccountDeletionOutcome(
            deleted_user_id=user_id,
            affected_conversations=tuple(affected_conversations),
        )
    except UserOperationError:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise
