import asyncio
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine
from app.features.auth.models import OTPChallenge, Session
from app.features.auth.schemas import OTPVerificationRequest
from app.features.auth.service import (
    OTPVerificationFailure,
    begin_verification_transaction,
    verify_otp,
)
from app.features.users.models import User

PHONE_NUMBER = "+919876543210"
OTP = "123456"


async def create_context(
    database_path: Path,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession], Settings]:
    engine = build_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{database_path.as_posix()}",
        mock_otp=OTP,
        otp_max_attempts=3,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, session_factory, settings


async def create_challenge(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    phone_number: str = PHONE_NUMBER,
    attempt_count: int = 0,
    expires_at_offset: timedelta = timedelta(minutes=5),
    consumed: bool = False,
) -> UUID:
    now = utc_now()
    async with session_factory() as session:
        challenge = OTPChallenge(
            phone_number=phone_number,
            attempt_count=attempt_count,
            expires_at=now + expires_at_offset,
            consumed_at=now if consumed else None,
            created_at=now,
        )
        session.add(challenge)
        await session.flush()
        challenge_id = challenge.id
        await session.commit()
        return challenge_id


async def verify_and_commit(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    challenge_id: UUID,
    otp: str = OTP,
):
    async with session_factory() as session:
        await begin_verification_transaction(session)
        result = await verify_otp(
            session,
            challenge_id=challenge_id,
            otp=otp,
            settings=settings,
        )
        await session.commit()
        return result


@pytest.mark.parametrize("otp", ["12345", "1234567", "12a456", 123456])
def test_verification_schema_rejects_malformed_otp(otp: object) -> None:
    with pytest.raises(ValidationError):
        OTPVerificationRequest(
            challenge_id="b7dc4312-31e3-4c79-922c-4d625048b4aa",
            otp=otp,
        )


def test_correct_otp_creates_a_new_user(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "new-user.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            result = await verify_and_commit(session_factory, settings, challenge_id)

            assert result.succeeded
            assert result.account_created
            assert result.user is not None
            assert result.user.phone_number == PHONE_NUMBER

            async with session_factory() as session:
                persisted_challenge = await session.get(OTPChallenge, challenge_id)
                assert persisted_challenge is not None
                assert persisted_challenge.consumed_at is not None
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_correct_otp_retrieves_existing_user_and_preserves_profile(
    tmp_path,
) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "existing-user.db"
        )
        try:
            async with session_factory() as session:
                user = User(
                    phone_number=PHONE_NUMBER,
                    display_name="Asha",
                    avatar_url="https://example.test/asha.png",
                )
                session.add(user)
                await session.commit()
                user_id = user.id

            challenge_id = await create_challenge(session_factory)
            result = await verify_and_commit(session_factory, settings, challenge_id)

            assert result.succeeded
            assert not result.account_created
            assert result.user is not None
            assert result.user.id == user_id
            assert result.user.display_name == "Asha"
            assert result.user.avatar_url == "https://example.test/asha.png"
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_unknown_expired_and_superseded_challenges_are_rejected(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "failures.db"
        )
        try:
            unknown_result = await verify_and_commit(
                session_factory,
                settings,
                UUID("b7dc4312-31e3-4c79-922c-4d625048b4aa"),
            )
            expired_id = await create_challenge(
                session_factory,
                expires_at_offset=timedelta(seconds=-1),
            )
            consumed_id = await create_challenge(session_factory, consumed=True)

            assert unknown_result.failure is OTPVerificationFailure.UNKNOWN_CHALLENGE
            expired_result = await verify_and_commit(
                session_factory,
                settings,
                expired_id,
            )
            consumed_result = await verify_and_commit(
                session_factory,
                settings,
                consumed_id,
            )

            assert expired_result.failure is OTPVerificationFailure.EXPIRED_CHALLENGE
            assert consumed_result.failure is OTPVerificationFailure.CONSUMED_CHALLENGE
            assert expired_result.user is None
            assert not expired_result.account_created
            assert consumed_result.user is None
            assert not consumed_result.account_created
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_consumed_challenge_cannot_be_reused(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "single-use.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            assert (
                await verify_and_commit(session_factory, settings, challenge_id)
            ).succeeded
            retry = await verify_and_commit(session_factory, settings, challenge_id)
            assert retry.failure is OTPVerificationFailure.CONSUMED_CHALLENGE
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_incorrect_otp_persists_attempts_and_maximum_is_enforced(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "attempts.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            for expected_attempt in range(1, settings.otp_max_attempts + 1):
                result = await verify_and_commit(
                    session_factory,
                    settings,
                    challenge_id,
                    otp="000000",
                )
                assert result.failure is OTPVerificationFailure.INCORRECT_OTP
                async with session_factory() as session:
                    challenge = await session.get(OTPChallenge, challenge_id)
                    assert challenge is not None
                    assert challenge.attempt_count == expected_attempt

            exhausted = await verify_and_commit(session_factory, settings, challenge_id)
            assert exhausted.failure is OTPVerificationFailure.MAX_ATTEMPTS_REACHED
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_concurrent_verification_has_one_success_and_no_duplicate_user(
    tmp_path,
) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "concurrent-success.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            results = await asyncio.gather(
                verify_and_commit(session_factory, settings, challenge_id),
                verify_and_commit(session_factory, settings, challenge_id),
            )
            assert sum(result.succeeded for result in results) == 1
            assert (
                sum(
                    result.failure is OTPVerificationFailure.CONSUMED_CHALLENGE
                    for result in results
                )
                == 1
            )

            async with session_factory() as session:
                user_count = await session.scalar(
                    select(func.count()).select_from(User)
                )
                assert user_count == 1
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_concurrent_incorrect_attempts_do_not_lose_increments(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "concurrent-failures.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            results = await asyncio.gather(
                verify_and_commit(
                    session_factory, settings, challenge_id, otp="000000"
                ),
                verify_and_commit(
                    session_factory, settings, challenge_id, otp="000000"
                ),
            )
            assert all(
                result.failure is OTPVerificationFailure.INCORRECT_OTP
                for result in results
            )

            async with session_factory() as session:
                challenge = await session.get(OTPChallenge, challenge_id)
                assert challenge is not None
                assert challenge.attempt_count == 2
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_two_challenges_for_one_phone_do_not_create_duplicate_users(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "duplicate-users.db"
        )
        try:
            first_id = await create_challenge(session_factory)
            second_id = await create_challenge(session_factory)
            results = await asyncio.gather(
                verify_and_commit(session_factory, settings, first_id),
                verify_and_commit(session_factory, settings, second_id),
            )

            assert all(result.succeeded for result in results)
            assert sum(result.account_created for result in results) == 1
            async with session_factory() as session:
                user_count = await session.scalar(
                    select(func.count()).select_from(User)
                )
                assert user_count == 1
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_rolling_back_success_restores_challenge_and_user(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "rollback.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            async with session_factory() as session:
                await begin_verification_transaction(session)
                result = await verify_otp(
                    session,
                    challenge_id=challenge_id,
                    otp=OTP,
                    settings=settings,
                )
                assert result.succeeded
                await session.rollback()

            async with session_factory() as session:
                challenge = await session.get(OTPChallenge, challenge_id)
                user_count = await session.scalar(
                    select(func.count()).select_from(User)
                )
                assert challenge is not None
                assert challenge.consumed_at is None
                assert user_count == 0
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_verification_does_not_create_authenticated_session(tmp_path) -> None:
    async def run_test() -> None:
        engine, session_factory, settings = await create_context(
            tmp_path / "no-session.db"
        )
        try:
            challenge_id = await create_challenge(session_factory)
            result = await verify_and_commit(session_factory, settings, challenge_id)
            assert result.succeeded

            async with session_factory() as session:
                session_count = await session.scalar(
                    select(func.count()).select_from(Session)
                )
                assert session_count == 0
        finally:
            await engine.dispose()

    asyncio.run(run_test())
