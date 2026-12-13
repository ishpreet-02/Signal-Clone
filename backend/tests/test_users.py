import asyncio
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.security import decode_token
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge, Session
from app.features.users.models import User
from app.main import app

ORIGIN = "http://localhost:3000"
PHONE = "+12025550103"
AVATAR = "/avatars/avatar-01.svg"


@pytest.fixture
def profile_context(tmp_path) -> Iterator[tuple]:
    engine = build_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'profiles.db').as_posix()}"
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        jwt_secret_key="test-only-jwt-key-with-at-least-32-bytes",
        csrf_secret_key="test-only-csrf-key-with-at-least-32-bytes",
        mock_otp="123456",
    )

    async def initialize():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def database():
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    asyncio.run(initialize())
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, factory, settings
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_settings, None)
        asyncio.run(engine.dispose())


def login(client, factory):
    async def create_challenge():
        async with factory() as session:
            challenge = OTPChallenge(
                phone_number=PHONE, expires_at=utc_now() + timedelta(minutes=5)
            )
            session.add(challenge)
            await session.commit()
            return str(challenge.id)

    response = client.post(
        "/api/v1/auth/verify-otp",
        headers={"Origin": ORIGIN},
        json={"challenge_id": asyncio.run(create_challenge()), "otp": "123456"},
    )
    assert response.status_code == 200
    return response.json()


def test_profile_get_requires_authentication(profile_context):
    client, _, settings = profile_context
    response = client.get("/api/v1/users/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    client.cookies.set(settings.auth_cookie_name, "invalid")
    response = client.get("/api/v1/users/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_incomplete_profile_and_revoked_session(profile_context):
    client, factory, settings = profile_context
    initial = login(client, factory)
    response = client.get("/api/v1/users/me")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    profile = response.json()
    assert profile["id"] == initial["user"]["id"]
    assert profile["phone_number"] == PHONE
    assert profile["display_name"] is None
    assert profile["avatar_url"] is None
    assert profile["profile_complete"] is False
    assert profile["created_at"].endswith("Z")
    assert profile["updated_at"].endswith("Z")
    claims = decode_token(client.cookies[settings.auth_cookie_name], settings)

    async def revoke():
        async with factory() as session:
            record = await session.get(Session, claims.session_id)
            record.revoked_at = utc_now()
            await session.commit()

    asyncio.run(revoke())
    response = client.get("/api/v1/users/me")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_profile_update_persists_and_auth_reports_completion(profile_context):
    client, factory, _ = profile_context
    initial = login(client, factory)
    headers = {"Origin": ORIGIN, "X-CSRF-Token": initial["csrf_token"]}
    response = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"display_name": "  Demo User  ", "avatar_url": AVATAR},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["display_name"] == "Demo User"
    assert response.json()["avatar_url"] == AVATAR
    assert response.json()["profile_complete"] is True
    assert response.json()["updated_at"].endswith("Z")

    async def inspect():
        async with factory() as session:
            user = await session.get(User, initial["user"]["id"])
            assert user.display_name == "Demo User"
            assert user.avatar_url == AVATAR

    asyncio.run(inspect())
    response = client.patch(
        "/api/v1/users/me", headers=headers, json={"avatar_url": None}
    )
    assert response.status_code == 200
    assert response.json()["avatar_url"] is None
    assert response.json()["display_name"] == "Demo User"
    response = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"avatar_url": "/avatars/avatar-08.svg"},
    )
    assert response.status_code == 200
    assert response.json()["display_name"] == "Demo User"
    assert (
        client.get("/api/v1/users/me").json()["avatar_url"] == "/avatars/avatar-08.svg"
    )
    for portrait in ("/avatars/avatar-01.webp", "/avatars/avatar-23.webp"):
        response = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"avatar_url": portrait},
        )
        assert response.status_code == 200
        assert response.json()["avatar_url"] == portrait
        assert client.get("/api/v1/users/me").json()["avatar_url"] == portrait
    assert login(client, factory)["profile_complete"] is True


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"display_name": ""},
        {"display_name": "  "},
        {"display_name": None},
        {"display_name": "a" * 101},
        {"avatar_url": "https://example.test/image.svg"},
        {"avatar_url": "javascript:alert(1)"},
        {"avatar_url": "/avatars/avatar-09.svg"},
        {"avatar_url": "/avatars/avatar-14.webp"},
        {"avatar_url": "/avatars/avatar-24.webp"},
        {"avatar_url": "/avatars/avatar-25.webp"},
        {"id": 1},
        {"phone_number": "+12025550104"},
    ],
)
def test_invalid_updates_are_rejected(profile_context, payload):
    client, factory, _ = profile_context
    auth = login(client, factory)
    response = client.patch(
        "/api/v1/users/me",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]},
        json=payload,
    )
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/api/v1/users/me").json()["profile_complete"] is False


def test_profile_write_requires_csrf_and_trusted_origin(profile_context):
    client, factory, _ = profile_context
    auth = login(client, factory)
    payload = {"display_name": "Demo User"}
    for headers in (
        {"Origin": ORIGIN},
        {"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
        {"Origin": "https://untrusted.example", "X-CSRF-Token": auth["csrf_token"]},
    ):
        response = client.patch("/api/v1/users/me", headers=headers, json=payload)
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
    assert client.get("/api/v1/users/me").json()["display_name"] is None


def test_profile_updates_cannot_target_another_user(profile_context):
    client, factory, _ = profile_context
    auth = login(client, factory)

    async def add_other_user():
        async with factory() as session:
            other = User(phone_number="+12025550104", display_name="Other")
            session.add(other)
            await session.commit()
            return other.id

    other_id = asyncio.run(add_other_user())
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    response = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"id": other_id, "display_name": "Changed"},
    )
    assert response.status_code == 422
    assert client.get(f"/api/v1/users/{other_id}").status_code == 404

    async def inspect():
        async with factory() as session:
            other = await session.get(User, other_id)
            assert other.display_name == "Other"

    asyncio.run(inspect())
