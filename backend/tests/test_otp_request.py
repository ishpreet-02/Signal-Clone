import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge, Session
from app.features.auth.service import OTPRateLimitError, request_otp
from app.features.users.models import User
from app.main import app

TRUSTED_ORIGIN = "http://localhost:3000"
PHONE_NUMBER = "+919876543210"


@pytest.fixture
def otp_client(tmp_path) -> AsyncIterator[TestClient]:
    database_path = tmp_path / "otp-request.db"
    engine = build_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{database_path.as_posix()}",
        trusted_origins=[TRUSTED_ORIGIN],
        otp_expire_minutes=5,
        otp_max_attempts=5,
        otp_resend_cooldown_seconds=30,
        otp_max_requests_per_hour=10,
    )

    async def create_schema() -> None:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    asyncio.run(create_schema())
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.otp_test_session_factory = session_factory
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        delattr(app.state, "otp_test_session_factory")
        asyncio.run(engine.dispose())


def test_valid_phone_number_creates_challenge(otp_client: TestClient) -> None:
    response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers={"Origin": TRUSTED_ORIGIN},
        json={"phone_number": f"  {PHONE_NUMBER}  "},
    )

    assert response.status_code == 200
    assert response.json()["expires_in"] == 300
    assert response.json()["resend_after"] == 30
    assert response.json()["message"] == "Verification code requested."
    assert response.headers["Cache-Control"] == "no-store"
    assert "otp" not in response.json()


def test_challenge_expiration_and_attempt_count_are_correct(
    otp_client: TestClient,
) -> None:
    response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers={"Origin": TRUSTED_ORIGIN},
        json={"phone_number": PHONE_NUMBER},
    )
    challenge_id = response.json()["challenge_id"]

    async def verify_challenge() -> None:
        async with app.state.otp_test_session_factory() as session:
            challenge = await session.get(OTPChallenge, UUID(challenge_id))

            assert challenge is not None
            assert challenge.attempt_count == 0
            assert challenge.expires_at - challenge.created_at == timedelta(minutes=5)

    assert response.status_code == 200
    assert challenge_id
    asyncio.run(verify_challenge())


@pytest.mark.parametrize(
    "phone_number",
    ["919876543210", "+019876543210", "+91abc", "+1", "+1234567890123456"],
)
def test_invalid_phone_numbers_are_rejected(
    otp_client: TestClient, phone_number: str
) -> None:
    response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers={"Origin": TRUSTED_ORIGIN},
        json={"phone_number": phone_number},
    )

    assert response.status_code == 422
    assert response.headers["Cache-Control"] == "no-store"


def test_missing_origin_is_rejected(otp_client: TestClient) -> None:
    response = otp_client.post(
        "/api/v1/auth/request-otp", json={"phone_number": PHONE_NUMBER}
    )

    assert response.status_code == 403
    assert response.headers["Cache-Control"] == "no-store"


def test_untrusted_origin_is_rejected(otp_client: TestClient) -> None:
    response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers={"Origin": "https://untrusted.example"},
        json={"phone_number": PHONE_NUMBER},
    )

    assert response.status_code == 403
    assert response.headers["Cache-Control"] == "no-store"


def test_resend_cooldown_is_enforced(otp_client: TestClient) -> None:
    headers = {"Origin": TRUSTED_ORIGIN}
    first_response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers=headers,
        json={"phone_number": PHONE_NUMBER},
    )
    second_response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers=headers,
        json={"phone_number": PHONE_NUMBER},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 429
    assert second_response.headers["Retry-After"] == "30"
    assert second_response.headers["Cache-Control"] == "no-store"


def test_hourly_request_limit_is_enforced(tmp_path) -> None:
    async def run_test() -> None:
        database_path = tmp_path / "hourly-limit.db"
        engine = build_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{database_path.as_posix()}",
            otp_max_requests_per_hour=2,
        )
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await request_otp(session, phone_number=PHONE_NUMBER, settings=settings)
                await session.execute(
                    update(OTPChallenge).values(
                        created_at=utc_now() - timedelta(minutes=2)
                    )
                )
                await session.commit()
                await request_otp(session, phone_number=PHONE_NUMBER, settings=settings)
                await session.execute(
                    update(OTPChallenge).values(
                        created_at=utc_now() - timedelta(minutes=2)
                    )
                )
                await session.commit()

                with pytest.raises(OTPRateLimitError) as error:
                    await request_otp(
                        session,
                        phone_number=PHONE_NUMBER,
                        settings=settings,
                    )

                assert error.value.retry_after == 3600
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_replacement_challenge_invalidates_previous_one(tmp_path) -> None:
    async def run_test() -> None:
        database_path = tmp_path / "replacement.db"
        engine = build_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{database_path.as_posix()}"
        )
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                first_challenge = await request_otp(
                    session, phone_number=PHONE_NUMBER, settings=settings
                )
                await session.execute(
                    update(OTPChallenge)
                    .where(OTPChallenge.id == first_challenge.id)
                    .values(created_at=utc_now() - timedelta(minutes=2))
                )
                await session.commit()

                second_challenge = await request_otp(
                    session, phone_number=PHONE_NUMBER, settings=settings
                )
                previous_challenge = await session.get(OTPChallenge, first_challenge.id)

                assert second_challenge.id != first_challenge.id
                assert previous_challenge is not None
                assert previous_challenge.consumed_at is not None
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_concurrent_requests_cannot_bypass_cooldown(tmp_path) -> None:
    async def run_test() -> None:
        database_path = tmp_path / "concurrency.db"
        engine = build_engine(f"sqlite+aiosqlite:///{database_path.as_posix()}")
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{database_path.as_posix()}"
        )
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async def issue_request() -> OTPChallenge | OTPRateLimitError:
                async with session_factory() as session:
                    try:
                        return await request_otp(
                            session,
                            phone_number=PHONE_NUMBER,
                            settings=settings,
                        )
                    except OTPRateLimitError as error:
                        return error

            results = await asyncio.gather(issue_request(), issue_request())

            assert sum(isinstance(result, OTPChallenge) for result in results) == 1
            assert sum(isinstance(result, OTPRateLimitError) for result in results) == 1
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_request_does_not_create_user_or_session(otp_client: TestClient) -> None:
    response = otp_client.post(
        "/api/v1/auth/request-otp",
        headers={"Origin": TRUSTED_ORIGIN},
        json={"phone_number": PHONE_NUMBER},
    )

    assert response.status_code == 200

    async def verify_no_authenticated_records() -> None:
        async with app.state.otp_test_session_factory() as session:
            user_count = await session.scalar(select(func.count()).select_from(User))
            session_count = await session.scalar(
                select(func.count()).select_from(Session)
            )

            assert user_count == 0
            assert session_count == 0

    assert "otp" not in response.json()
    asyncio.run(verify_no_authenticated_records())
