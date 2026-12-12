import asyncio
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, timedelta

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.security import create_token, csrf_token_for_session, decode_token
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.auth.models import OTPChallenge, Session
from app.features.auth.router import router
from app.features.users.models import User

ORIGIN = "http://localhost:3000"
PHONE = "+12025550101"
TEST_KEY = "test-only-signing-key-with-at-least-32-bytes"
TEST_CSRF_KEY = "test-only-csrf-key-with-at-least-32-bytes"


@pytest.fixture
def auth_context(tmp_path) -> Iterator[tuple]:
    engine = build_engine(f"sqlite+aiosqlite:///{(tmp_path / 'auth.db').as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        jwt_secret_key=TEST_KEY,
        csrf_secret_key=TEST_CSRF_KEY,
        mock_otp="123456",
    )

    async def initialize() -> None:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def database():
        async with factory() as session:
            yield session

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_settings] = lambda: settings

    @app.get("/test-auth")
    async def test_auth(
        auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    ):
        return {"user_id": auth.user.id}

    @app.post("/test-protected")
    async def test_protected(
        auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    ):
        return {"user_id": auth.user.id}

    asyncio.run(initialize())
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, factory, settings
    asyncio.run(engine.dispose())


def challenge(factory, phone=PHONE):
    async def create():
        async with factory() as session:
            record = OTPChallenge(
                phone_number=phone, expires_at=utc_now() + timedelta(minutes=5)
            )
            session.add(record)
            await session.commit()
            return record.id

    return asyncio.run(create())


def verify(client, challenge_id, otp="123456", origin=ORIGIN):
    return client.post(
        "/api/v1/auth/verify-otp",
        headers={"Origin": origin},
        json={"challenge_id": str(challenge_id), "otp": otp},
    )


def test_login_cookie_claims_and_authentication(auth_context):
    client, factory, settings = auth_context
    challenge_id = challenge(factory)
    response = verify(client, challenge_id)
    assert response.status_code == 200
    assert response.json()["is_new_user"] is True
    assert response.json()["profile_complete"] is False
    assert "access_token" not in response.json()
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "path=/" in cookie and "max-age=604800" in cookie
    assert "domain=" not in cookie and "secure" not in cookie
    claims = decode_token(client.cookies[settings.auth_cookie_name], settings)
    payload = jwt.decode(
        client.cookies[settings.auth_cookie_name], TEST_KEY, algorithms=["HS256"]
    )
    assert set(payload) == {"sub", "sid", "iat", "exp"}
    assert claims.user_id == response.json()["user"]["id"]
    assert client.get("/test-auth").json() == {"user_id": claims.user_id}

    async def inspect():
        async with factory() as session:
            record = await session.get(Session, claims.session_id)
            assert record is not None and record.user_id == claims.user_id
            expires_timestamp = int(record.expires_at.replace(tzinfo=UTC).timestamp())
            assert expires_timestamp == payload["exp"]

    asyncio.run(inspect())
    assert verify(client, challenge_id).status_code == 400


def test_incorrect_attempts_and_invalid_origin(auth_context):
    client, factory, _ = auth_context
    challenge_id = challenge(factory)
    assert (
        verify(client, challenge_id, origin="https://invalid.example").status_code
        == 403
    )
    assert verify(client, challenge_id, otp="000000").status_code == 400

    async def inspect():
        async with factory() as session:
            record = await session.get(OTPChallenge, challenge_id)
            assert record.attempt_count == 1
            assert record.consumed_at is None

    asyncio.run(inspect())


def test_invalid_revoked_expired_and_mismatched_credentials(auth_context):
    client, factory, settings = auth_context
    assert client.get("/test-auth").status_code == 401
    client.cookies.set(settings.auth_cookie_name, "invalid")
    assert client.get("/test-auth").status_code == 401
    client.cookies.clear()
    assert verify(client, challenge(factory)).status_code == 200
    token = client.cookies[settings.auth_cookie_name]
    claims = decode_token(token, settings)
    assert client.get("/test-auth").status_code == 200

    async def change_session(*, revoked=False, expired=False):
        async with factory() as session:
            record = await session.get(Session, claims.session_id)
            record.revoked_at = utc_now() if revoked else None
            if expired:
                record.expires_at = utc_now() - timedelta(seconds=1)
            await session.commit()

    now = utc_now().replace(microsecond=0)
    client.cookies.clear()
    client.cookies.set(
        settings.auth_cookie_name,
        create_token(
            user_id=claims.user_id + 1,
            session_id=claims.session_id,
            issued_at=now,
            expires_at=now + timedelta(minutes=1),
            settings=settings,
        ),
    )
    assert client.get("/test-auth").status_code == 401
    client.cookies.clear()
    client.cookies.set(
        settings.auth_cookie_name,
        create_token(
            user_id=claims.user_id,
            session_id=claims.session_id,
            issued_at=now - timedelta(minutes=2),
            expires_at=now - timedelta(minutes=1),
            settings=settings,
        ),
    )
    assert client.get("/test-auth").status_code == 401
    client.cookies.clear()
    client.cookies.set(settings.auth_cookie_name, token)
    assert client.get("/test-auth").status_code == 200
    asyncio.run(change_session(revoked=True))
    assert client.get("/test-auth").status_code == 401
    asyncio.run(change_session())
    assert client.get("/test-auth").status_code == 200
    asyncio.run(change_session(expired=True))
    assert client.get("/test-auth").status_code == 401


def test_session_failure_rolls_back_verification(auth_context, monkeypatch):
    client, factory, _ = auth_context
    challenge_id = challenge(factory)

    def fail(**kwargs):
        raise RuntimeError("failure")

    monkeypatch.setattr("app.features.auth.router.create_token", fail)
    assert verify(client, challenge_id).status_code == 500

    async def inspect():
        async with factory() as session:
            record = await session.get(OTPChallenge, challenge_id)
            assert record.consumed_at is None
            assert await session.scalar(select(func.count()).select_from(User)) == 0
            assert await session.scalar(select(func.count()).select_from(Session)) == 0

    asyncio.run(inspect())


def test_secure_cookie_in_production(auth_context):
    client, factory, settings = auth_context
    settings.app_env = "production"
    settings.auth_cookie_secure = True
    response = verify(client, challenge(factory))
    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_missing_key_and_insecure_production_fail_closed(auth_context):
    client, factory, settings = auth_context
    challenge_id = challenge(factory)
    settings.jwt_secret_key = ""
    assert verify(client, challenge_id).status_code == 503
    settings.jwt_secret_key = TEST_KEY
    settings.app_env = "production"
    assert verify(client, challenge_id).status_code == 503


def test_existing_user_profile_and_browser_session_replacement(auth_context):
    client, factory, settings = auth_context
    assert verify(client, challenge(factory)).status_code == 200
    old_claims = decode_token(client.cookies[settings.auth_cookie_name], settings)

    async def set_profile():
        async with factory() as session:
            user = await session.get(User, old_claims.user_id)
            user.display_name = "Asha"
            user.avatar_url = "https://example.test/avatar.png"
            await session.commit()

    asyncio.run(set_profile())
    response = verify(client, challenge(factory))
    assert response.status_code == 200
    assert response.json()["is_new_user"] is False
    assert response.json()["profile_complete"] is True
    assert response.json()["user"]["display_name"] == "Asha"
    assert response.json()["user"]["avatar_url"] == "https://example.test/avatar.png"

    async def check_revocation():
        async with factory() as session:
            old_session = await session.get(Session, old_claims.session_id)
            assert old_session.revoked_at is not None
            assert await session.scalar(select(func.count()).select_from(User)) == 1

    asyncio.run(check_revocation())


def test_concurrent_verifications_create_one_session(auth_context):
    client, factory, _ = auth_context
    challenge_id = challenge(factory)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: verify(client, challenge_id), range(2)))
    assert sorted(response.status_code for response in results) == [200, 400]

    async def check_count():
        async with factory() as session:
            assert await session.scalar(select(func.count()).select_from(Session)) == 1

    asyncio.run(check_count())


def test_csrf_retrieval_and_session_bound_write(auth_context):
    client, factory, settings = auth_context
    missing_auth = client.get("/api/v1/auth/csrf")
    assert missing_auth.status_code == 401
    assert missing_auth.headers["cache-control"] == "no-store"
    assert client.post("/test-protected").status_code == 401

    login = verify(client, challenge(factory))
    assert login.status_code == 200
    first_token = login.json()["csrf_token"]
    assert "access_token" not in login.json()
    retrieval = client.get("/api/v1/auth/csrf")
    assert retrieval.status_code == 200
    assert retrieval.headers["cache-control"] == "no-store"
    assert retrieval.json()["csrf_token"] == first_token
    assert client.get("/api/v1/auth/csrf").json()["csrf_token"] == first_token

    headers = {"Origin": ORIGIN, "X-CSRF-Token": first_token}
    assert client.post("/test-protected", headers=headers).status_code == 200
    assert client.post("/test-protected", headers={"Origin": ORIGIN}).status_code == 403
    assert (
        client.post(
            "/test-protected", headers={"Origin": ORIGIN, "X-CSRF-Token": "invalid"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/test-protected", headers={"X-CSRF-Token": first_token}
        ).status_code
        == 403
    )
    for origin in ("null", "https://untrusted.example"):
        assert (
            client.post(
                "/test-protected",
                headers={"Origin": origin, "X-CSRF-Token": first_token},
            ).status_code
            == 403
        )

    first_claims = decode_token(client.cookies[settings.auth_cookie_name], settings)
    client.cookies.clear()
    second_login = verify(client, challenge(factory))
    assert second_login.status_code == 200
    second_token = second_login.json()["csrf_token"]
    second_claims = decode_token(client.cookies[settings.auth_cookie_name], settings)
    assert first_claims.session_id != second_claims.session_id
    assert first_token == csrf_token_for_session(first_claims.session_id, settings)
    assert second_token != first_token
    assert client.post("/test-protected", headers=headers).status_code == 403
    assert (
        client.post(
            "/test-protected", headers={"Origin": ORIGIN, "X-CSRF-Token": second_token}
        ).status_code
        == 200
    )


@pytest.mark.parametrize("state", ["revoked", "expired"])
def test_inactive_sessions_cannot_retrieve_or_use_csrf(auth_context, state):
    client, factory, settings = auth_context
    login = verify(client, challenge(factory))
    csrf_token = login.json()["csrf_token"]
    claims = decode_token(client.cookies[settings.auth_cookie_name], settings)

    async def deactivate():
        async with factory() as session:
            record = await session.get(Session, claims.session_id)
            if state == "revoked":
                record.revoked_at = utc_now()
            else:
                record.expires_at = utc_now() - timedelta(seconds=1)
            await session.commit()

    asyncio.run(deactivate())
    assert client.get("/api/v1/auth/csrf").status_code == 401
    assert (
        client.post(
            "/test-protected", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_token}
        ).status_code
        == 401
    )


@pytest.mark.parametrize("key", ["", "short", TEST_KEY])
def test_invalid_csrf_secret_fails_without_consuming_challenge(auth_context, key):
    client, factory, settings = auth_context
    challenge_id = challenge(factory)
    settings.csrf_secret_key = key
    assert verify(client, challenge_id).status_code == 503

    async def inspect():
        async with factory() as session:
            record = await session.get(OTPChallenge, challenge_id)
            assert record.consumed_at is None
            assert await session.scalar(select(func.count()).select_from(User)) == 0
            assert await session.scalar(select(func.count()).select_from(Session)) == 0

    asyncio.run(inspect())


def test_csrf_configuration_failure_on_active_session(auth_context):
    client, factory, settings = auth_context
    login = verify(client, challenge(factory))
    assert login.status_code == 200
    csrf_token = login.json()["csrf_token"]
    settings.csrf_secret_key = ""
    response = client.get("/api/v1/auth/csrf")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert (
        client.post(
            "/test-protected",
            headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_token},
        ).status_code
        == 503
    )


def test_csrf_generation_failure_rolls_back_login(auth_context, monkeypatch):
    client, factory, _ = auth_context
    challenge_id = challenge(factory)

    def fail(*args, **kwargs):
        raise RuntimeError("token generation failed")

    monkeypatch.setattr("app.features.auth.router.csrf_token_for_session", fail)
    assert verify(client, challenge_id).status_code == 500

    async def inspect():
        async with factory() as session:
            record = await session.get(OTPChallenge, challenge_id)
            assert record.consumed_at is None
            assert await session.scalar(select(func.count()).select_from(User)) == 0
            assert await session.scalar(select(func.count()).select_from(Session)) == 0

    asyncio.run(inspect())


def test_logout_revokes_only_current_session_and_clears_cookie(auth_context):
    client, factory, settings = auth_context
    first_login = verify(client, challenge(factory))
    assert first_login.status_code == 200
    first_token = client.cookies[settings.auth_cookie_name]
    first_claims = decode_token(first_token, settings)

    client.cookies.clear()
    second_login = verify(client, challenge(factory))
    assert second_login.status_code == 200
    second_token = client.cookies[settings.auth_cookie_name]
    second_claims = decode_token(second_token, settings)
    headers = {"Origin": ORIGIN, "X-CSRF-Token": second_login.json()["csrf_token"]}
    response = client.post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"].lower()
    assert "max-age=0" in cookie and "path=/" in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "domain=" not in cookie and "secure" not in cookie
    assert settings.auth_cookie_name not in client.cookies

    async def inspect():
        async with factory() as session:
            first = await session.get(Session, first_claims.session_id)
            second = await session.get(Session, second_claims.session_id)
            assert first.revoked_at is None
            assert second.revoked_at is not None
            assert await session.get(User, first_claims.user_id) is not None

    asyncio.run(inspect())
    client.cookies.clear()
    client.cookies.set(settings.auth_cookie_name, second_token)
    assert client.get("/test-auth").status_code == 401
    assert client.get("/api/v1/auth/csrf").status_code == 401
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 401
    client.cookies.clear()
    client.cookies.set(settings.auth_cookie_name, first_token)
    assert client.get("/test-auth").status_code == 200
    assert client.get("/api/v1/auth/csrf").status_code == 200


def test_logout_authorization_failures_preserve_session(auth_context):
    client, factory, settings = auth_context
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
    client.cookies.set(settings.auth_cookie_name, "invalid")
    assert client.post("/api/v1/auth/logout").status_code == 401
    client.cookies.clear()
    login = verify(client, challenge(factory))
    csrf_token = login.json()["csrf_token"]
    claims = decode_token(client.cookies[settings.auth_cookie_name], settings)
    for headers in (
        {"Origin": ORIGIN},
        {"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
        {"Origin": "https://untrusted.example", "X-CSRF-Token": csrf_token},
    ):
        response = client.post("/api/v1/auth/logout", headers=headers)
        assert response.status_code == 403
        assert response.headers["cache-control"] == "no-store"
        assert "set-cookie" not in response.headers

    async def inspect():
        async with factory() as session:
            record = await session.get(Session, claims.session_id)
            assert record.revoked_at is None

    asyncio.run(inspect())
    assert client.get("/test-auth").status_code == 200


def test_logout_commit_failure_preserves_session_and_cookie(auth_context, monkeypatch):
    client, factory, settings = auth_context
    login = verify(client, challenge(factory))
    claims = decode_token(client.cookies[settings.auth_cookie_name], settings)

    async def fail_commit(self):
        raise RuntimeError("database failure")

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSession, "commit", fail_commit)
        response = client.post(
            "/api/v1/auth/logout",
            headers={"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]},
        )
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert client.get("/test-auth").status_code == 200

    async def inspect():
        async with factory() as session:
            record = await session.get(Session, claims.session_id)
            assert record.revoked_at is None

    asyncio.run(inspect())


def test_logout_clears_secure_cookie_with_matching_attributes(auth_context):
    client, factory, settings = auth_context
    settings.app_env = "production"
    settings.auth_cookie_secure = True
    login = verify(client, challenge(factory))
    assert login.status_code == 200
    token = client.cookies[settings.auth_cookie_name]
    response = client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": login.json()["csrf_token"],
            "Cookie": f"{settings.auth_cookie_name}={token}",
        },
    )
    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie
    assert "samesite=lax" in cookie and "path=/" in cookie
    assert "max-age=0" in cookie and "domain=" not in cookie
