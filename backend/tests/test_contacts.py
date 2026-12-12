import asyncio
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import OTPChallenge, Session
from app.features.contacts.models import Contact
from app.features.contacts.service import ContactOperationError, add_contact
from app.features.users.models import User
from app.main import app

ORIGIN = "http://localhost:3000"
PHONE_A = "+12025550103"
PHONE_B = "+12025550104"


@pytest.fixture
def contacts_context(tmp_path) -> Iterator[tuple[TestClient, async_sessionmaker]]:
    engine = build_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'contacts.db').as_posix()}"
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        jwt_secret_key="test-only-jwt-key-with-at-least-32-bytes",
        csrf_secret_key="test-only-csrf-key-with-at-least-32-bytes",
        mock_otp="123456",
    )

    async def initialize() -> None:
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
            yield client, factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_settings, None)
        asyncio.run(engine.dispose())


def login(client: TestClient, factory: async_sessionmaker, phone: str) -> dict:
    async def create_challenge() -> str:
        async with factory() as session:
            challenge = OTPChallenge(
                phone_number=phone, expires_at=utc_now() + timedelta(minutes=5)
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


def test_contact_search_add_duplicate_and_owner_isolation(contacts_context) -> None:
    client, factory = contacts_context
    auth = login(client, factory, PHONE_A)

    async def create_target() -> int:
        async with factory() as session:
            target = User(phone_number=PHONE_B, display_name="Bea Example")
            session.add(target)
            await session.commit()
            return target.id

    target_id = asyncio.run(create_target())
    found = client.get("/api/v1/users/search", params={"phone_number": PHONE_B})
    assert found.status_code == 200
    assert found.headers["cache-control"] == "no-store"
    assert found.json() == {
        "id": target_id,
        "phone_number": PHONE_B,
        "display_name": "Bea Example",
        "avatar_url": None,
    }
    assert (
        client.get("/api/v1/users/search", params={"phone_number": PHONE_A}).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/users/search", params={"phone_number": "+1 202 555 0104"}
        ).status_code
        == 422
    )

    payload = {"contact_user_id": target_id}
    csrf_headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    assert client.post("/api/v1/contacts", json=payload).status_code == 403
    assert (
        client.post(
            "/api/v1/contacts",
            headers={"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
            json=payload,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/contacts",
            headers={**csrf_headers, "Origin": "https://untrusted.example"},
            json=payload,
        ).status_code
        == 403
    )
    added = client.post("/api/v1/contacts", headers=csrf_headers, json=payload)
    assert added.status_code == 200
    assert added.headers["cache-control"] == "no-store"
    assert added.json()["id"] == target_id
    assert (
        client.post("/api/v1/contacts", headers=csrf_headers, json=payload).status_code
        == 409
    )
    self_add = client.post(
        "/api/v1/contacts",
        headers=csrf_headers,
        json={"contact_user_id": auth["user"]["id"]},
    )
    assert self_add.status_code == 409

    contacts = client.get("/api/v1/contacts", params={"search": "bea"})
    assert contacts.status_code == 200
    assert contacts.headers["cache-control"] == "no-store"
    assert [item["id"] for item in contacts.json()] == [target_id]
    assert client.get("/api/v1/contacts", params={"search": "not a match"}).json() == []

    async def inspect_relationships() -> None:
        async with factory() as session:
            rows = (await session.scalars(select(Contact))).all()
            assert len(rows) == 1
            assert rows[0].owner_id == auth["user"]["id"]
            assert rows[0].contact_id == target_id

    asyncio.run(inspect_relationships())


def test_concurrent_duplicate_contact_addition_is_serialized(tmp_path) -> None:
    async def run() -> None:
        engine = build_engine(
            f"sqlite+aiosqlite:///{(tmp_path / 'concurrent-contacts.db').as_posix()}"
        )
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            async with factory() as session:
                owner = User(phone_number=PHONE_A, display_name="Owner")
                target = User(phone_number=PHONE_B, display_name="Target")
                session.add_all([owner, target])
                await session.flush()
                auth_session = Session(
                    user_id=owner.id,
                    expires_at=utc_now() + timedelta(days=1),
                )
                session.add(auth_session)
                await session.commit()
                auth = AuthenticationContext(user=owner, session=auth_session)
                target_id = target.id

            async def add():
                async with factory() as session:
                    try:
                        return await add_contact(session, auth, target_id)
                    except ContactOperationError as error:
                        return error

            first, second = await asyncio.gather(add(), add())
            assert (
                sum(
                    isinstance(result, ContactOperationError)
                    for result in (first, second)
                )
                == 1
            )
            assert (
                sum(
                    isinstance(result, ContactOperationError) is False
                    for result in (first, second)
                )
                == 1
            )
            async with factory() as session:
                rows = (await session.scalars(select(Contact))).all()
                assert len(rows) == 1
                assert rows[0].owner_id == auth.user.id
                assert rows[0].contact_id == target_id
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_contacts_and_search_require_authentication(contacts_context) -> None:
    client, _ = contacts_context
    for response in (
        client.get("/api/v1/contacts"),
        client.get("/api/v1/users/search", params={"phone_number": PHONE_B}),
        client.post("/api/v1/contacts", json={"contact_user_id": 2}),
    ):
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"
