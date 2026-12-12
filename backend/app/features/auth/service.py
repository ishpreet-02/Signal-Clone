from datetime import timedelta
from math import ceil

from sqlalchemy import desc, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.time import utc_now
from app.features.auth.models import OTPChallenge


class OTPRateLimitError(Exception):
    def __init__(self, detail: str, retry_after: int) -> None:
        self.detail = detail
        self.retry_after = retry_after
        super().__init__(detail)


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
