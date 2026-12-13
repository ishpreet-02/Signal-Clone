from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from math import ceil
from secrets import compare_digest
from uuid import UUID

from sqlalchemy import desc, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.time import utc_now
from app.features.auth.models import OTPChallenge, Session
from app.features.users.models import User


class OTPRateLimitError(Exception):
    def __init__(self, detail: str, retry_after: int) -> None:
        self.detail = detail
        self.retry_after = retry_after
        super().__init__(detail)


async def revoke_session(session: AsyncSession, auth_session: Session) -> None:
    """Persist revocation of one authenticated session."""
    auth_session.revoked_at = utc_now()
    await session.commit()


class OTPVerificationFailure(StrEnum):
    UNKNOWN_CHALLENGE = "unknown_challenge"
    EXPIRED_CHALLENGE = "expired_challenge"
    CONSUMED_CHALLENGE = "consumed_challenge"
    MAX_ATTEMPTS_REACHED = "max_attempts_reached"
    INCORRECT_OTP = "incorrect_otp"


@dataclass(frozen=True)
class OTPVerificationResult:
    user: User | None = None
    account_created: bool = False
    failure: OTPVerificationFailure | None = None

    @property
    def succeeded(self) -> bool:
        return self.failure is None


async def begin_verification_transaction(session: AsyncSession) -> None:
    """Begin the short write transaction the caller later commits or rolls back."""
    if session.in_transaction():
        raise RuntimeError("OTP verification requires a new transaction.")
    await session.execute(text("BEGIN IMMEDIATE"))


async def verify_otp(
    session: AsyncSession,
    *,
    challenge_id: UUID,
    otp: str,
    settings: Settings,
) -> OTPVerificationResult:
    """Verify an OTP within a caller-owned transaction without committing it.

    Callers must first use :func:`begin_verification_transaction` and must commit
    failures that increment attempts as well as successful challenge consumption.
    """
    challenge = await session.get(OTPChallenge, challenge_id)
    if challenge is None:
        return OTPVerificationResult(failure=OTPVerificationFailure.UNKNOWN_CHALLENGE)

    now = utc_now()
    if challenge.consumed_at is not None:
        return OTPVerificationResult(failure=OTPVerificationFailure.CONSUMED_CHALLENGE)
    if challenge.expires_at <= now:
        return OTPVerificationResult(failure=OTPVerificationFailure.EXPIRED_CHALLENGE)
    if challenge.attempt_count >= settings.otp_max_attempts:
        return OTPVerificationResult(
            failure=OTPVerificationFailure.MAX_ATTEMPTS_REACHED
        )

    if not compare_digest(otp, settings.mock_otp):
        challenge.attempt_count += 1
        await session.flush()
        return OTPVerificationResult(failure=OTPVerificationFailure.INCORRECT_OTP)

    challenge.consumed_at = now
    user = await session.scalar(
        select(User).where(
            User.phone_number == challenge.phone_number,
            User.deleted_at.is_(None),
        )
    )
    account_created = user is None
    if user is None:
        user = User(phone_number=challenge.phone_number)
        session.add(user)

    await session.flush()
    return OTPVerificationResult(user=user, account_created=account_created)


async def request_otp(
    session: AsyncSession,
    *,
    phone_number: str,
    settings: Settings,
) -> OTPChallenge:
    """Create an OTP challenge while serializing per-database rate-limit checks."""
    now = utc_now()
    cooldown_start = now - timedelta(seconds=settings.otp_resend_cooldown_seconds)
    hourly_window_start = now - timedelta(hours=1)

    try:
        await session.execute(text("BEGIN IMMEDIATE"))

        latest_challenge = await session.scalar(
            select(OTPChallenge)
            .where(OTPChallenge.phone_number == phone_number)
            .order_by(desc(OTPChallenge.created_at))
            .limit(1)
        )
        if (
            latest_challenge is not None
            and latest_challenge.created_at >= cooldown_start
        ):
            retry_after = max(
                1,
                ceil((latest_challenge.created_at - cooldown_start).total_seconds()),
            )
            raise OTPRateLimitError(
                "Please wait before requesting another verification code.",
                retry_after,
            )

        request_count = await session.scalar(
            select(func.count())
            .select_from(OTPChallenge)
            .where(
                OTPChallenge.phone_number == phone_number,
                OTPChallenge.created_at >= hourly_window_start,
            )
        )
        if (
            request_count is not None
            and request_count >= settings.otp_max_requests_per_hour
        ):
            raise OTPRateLimitError(
                "Too many verification code requests. Please try again later.",
                3600,
            )

        await session.execute(
            update(OTPChallenge)
            .where(
                OTPChallenge.phone_number == phone_number,
                OTPChallenge.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )

        challenge = OTPChallenge(
            phone_number=phone_number,
            attempt_count=0,
            expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
            created_at=now,
        )
        session.add(challenge)
        await session.flush()
        await session.commit()
        return challenge
    except Exception:
        await session.rollback()
        raise
