import asyncio
from collections.abc import Iterator
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import OTPChallenge, Session
from app.features.conversations.models import Conversation, ConversationMember
from app.features.conversations.service import create_or_get_direct_conversation
from app.features.messages.models import Message, MessageReceipt
from app.features.users.models import User
from app.main import app

ORIGIN = "http://localhost:3000"
PHONE_A = "+12025550103"
PHONE_B = "+12025550104"
PHONE_C = "+12025550105"


@pytest.fixture
def conversations_context(tmp_path) -> Iterator[tuple[TestClient, async_sessionmaker]]:
    engine = build_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'conversations.db').as_posix()}"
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


async def add_user(factory: async_sessionmaker, phone: str, name: str) -> int:
    async with factory() as session:
        user = User(phone_number=phone, display_name=name)
        session.add(user)
        await session.commit()
        return user.id


def test_direct_creation_reuse_and_member_authorization(conversations_context) -> None:
    client_a, factory = conversations_context
    auth_a = login(client_a, factory, PHONE_A)
    user_b_id = asyncio.run(add_user(factory, PHONE_B, "Bea Example"))
    csrf_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}

    missing_csrf = client_a.post(
        "/api/v1/conversations/direct",
        headers={"Origin": ORIGIN},
        json={"participant_user_id": user_b_id},
    )
    assert missing_csrf.status_code == 403
    untrusted = client_a.post(
        "/api/v1/conversations/direct",
        headers={
            "Origin": "https://untrusted.example",
            "X-CSRF-Token": auth_a["csrf_token"],
        },
        json={"participant_user_id": user_b_id},
    )
    assert untrusted.status_code == 403
    invalid_csrf = client_a.post(
        "/api/v1/conversations/direct",
        headers={"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
        json={"participant_user_id": user_b_id},
    )
    assert invalid_csrf.status_code == 403
    assert (
        client_a.post(
            "/api/v1/conversations/direct",
            headers=csrf_a,
            json={"participant_user_id": auth_a["user"]["id"]},
        ).status_code
        == 409
    )
    assert (
        client_a.post(
            "/api/v1/conversations/direct",
            headers=csrf_a,
            json={"participant_user_id": 99999},
        ).status_code
        == 404
    )

    created = client_a.post(
        "/api/v1/conversations/direct",
        headers=csrf_a,
        json={"participant_user_id": user_b_id},
    )
    assert created.status_code == 200
    assert created.headers["cache-control"] == "no-store"
    conversation_id = created.json()["id"]
    assert created.json()["type"] == "direct"
    assert created.json()["display_name"] == "Bea Example"
    assert created.json()["latest_message"] is None
    assert created.json()["unread_count"] == 0

    repeated = client_a.post(
        "/api/v1/conversations/direct",
        headers=csrf_a,
        json={"participant_user_id": user_b_id},
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == conversation_id

    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        reversed_result = client_b.post(
            "/api/v1/conversations/direct",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
            json={"participant_user_id": auth_a["user"]["id"]},
        )
        assert reversed_result.status_code == 200
        assert reversed_result.json()["id"] == conversation_id
        assert (
            client_b.get(f"/api/v1/conversations/{conversation_id}").status_code == 200
        )

    user_c_id = asyncio.run(add_user(factory, PHONE_C, "Casey Example"))
    with TestClient(app, raise_server_exceptions=False) as client_c:
        login(client_c, factory, PHONE_C)
        denied = client_c.get(f"/api/v1/conversations/{conversation_id}")
        assert denied.status_code == 404
        assert denied.headers["cache-control"] == "no-store"

    async def inspect() -> None:
        async with factory() as session:
            conversation = await session.get(Conversation, conversation_id)
            assert conversation is not None
            assert conversation.direct_key == ":".join(
                str(value) for value in sorted((auth_a["user"]["id"], user_b_id))
            )
            members = (
                await session.scalars(
                    select(ConversationMember).where(
                        ConversationMember.conversation_id == conversation_id
                    )
                )
            ).all()
            assert {member.user_id for member in members} == {
                auth_a["user"]["id"],
                user_b_id,
            }
            assert user_c_id not in {member.user_id for member in members}

    asyncio.run(inspect())


def test_conversation_preview_unread_and_activity_order(conversations_context) -> None:
    client, factory = conversations_context
    auth = login(client, factory, PHONE_A)
    user_b_id = asyncio.run(add_user(factory, PHONE_B, "Bea Example"))
    user_c_id = asyncio.run(add_user(factory, PHONE_C, "Casey Example"))
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    bob_id = client.post(
        "/api/v1/conversations/direct",
        headers=headers,
        json={"participant_user_id": user_b_id},
    ).json()["id"]
    casey_id = client.post(
        "/api/v1/conversations/direct",
        headers=headers,
        json={"participant_user_id": user_c_id},
    ).json()["id"]
    time_read = utc_now() + timedelta(seconds=1)
    time_unread = utc_now() + timedelta(seconds=2)
    time_latest = utc_now() + timedelta(seconds=3)

    async def insert_messages() -> None:
        async with factory() as session:
            session.add_all(
                [
                    Message(
                        conversation_id=bob_id,
                        sender_id=user_b_id,
                        client_message_id=uuid4(),
                        content="Already read",
                        created_at=time_read,
                    ),
                    Message(
                        conversation_id=bob_id,
                        sender_id=user_b_id,
                        client_message_id=uuid4(),
                        content="Latest unread preview",
                        created_at=time_unread,
                    ),
                    Message(
                        conversation_id=casey_id,
                        sender_id=auth["user"]["id"],
                        client_message_id=uuid4(),
                        content="My outgoing preview",
                        created_at=time_latest,
                    ),
                ]
            )
            await session.flush()
            messages = (
                await session.scalars(
                    select(Message).where(Message.conversation_id == bob_id)
                )
            ).all()
            session.add(
                MessageReceipt(
                    message_id=messages[0].id,
                    user_id=auth["user"]["id"],
                    delivered_at=time_read,
                    read_at=time_read,
                )
            )
            session.add(
                MessageReceipt(
                    message_id=messages[1].id,
                    user_id=auth["user"]["id"],
                    delivered_at=time_unread,
                )
            )
            await session.commit()

    asyncio.run(insert_messages())
    result = client.get("/api/v1/conversations")
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    rows = result.json()
    assert [row["id"] for row in rows] == [casey_id, bob_id]
    bob = rows[1]
    assert bob["display_name"] == "Bea Example"
    assert bob["latest_message"] == "Latest unread preview"
    assert bob["latest_message_sender_id"] == user_b_id
    assert bob["unread_count"] == 1
    casey = rows[0]
    assert casey["latest_message"] == "My outgoing preview"
    assert casey["unread_count"] == 0
    assert client.get(f"/api/v1/conversations/{bob_id}").json() == bob


def test_direct_creation_rolls_back_conversation_and_memberships(
    conversations_context,
) -> None:
    client, factory = conversations_context
    auth = login(client, factory, PHONE_A)
    user_b_id = asyncio.run(add_user(factory, PHONE_B, "Bea Example"))

    async def install_failure_trigger() -> None:
        async with factory() as session:
            await session.execute(
                text(
                    "CREATE TRIGGER reject_members BEFORE INSERT "
                    "ON conversation_members "
                    "BEGIN SELECT RAISE(ABORT, 'forced test failure'); END"
                )
            )
            await session.commit()

    asyncio.run(install_failure_trigger())
    response = client.post(
        "/api/v1/conversations/direct",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]},
        json={"participant_user_id": user_b_id},
    )
    assert response.status_code == 409

    async def inspect_rollback() -> None:
        async with factory() as session:
            assert (
                await session.scalar(select(func.count()).select_from(Conversation))
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count()).select_from(ConversationMember)
                )
                == 0
            )

    asyncio.run(inspect_rollback())


def test_concurrent_direct_creation_uses_one_conversation(tmp_path) -> None:
    async def run() -> None:
        engine = build_engine(
            f"sqlite+aiosqlite:///{(tmp_path / 'concurrent-direct.db').as_posix()}"
        )
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            async with factory() as session:
                owner = User(phone_number=PHONE_A, display_name="Owner")
                participant = User(phone_number=PHONE_B, display_name="Participant")
                session.add_all([owner, participant])
                await session.flush()
                auth_session = Session(
                    user_id=owner.id,
                    expires_at=utc_now() + timedelta(days=1),
                )
                session.add(auth_session)
                await session.commit()
                auth = AuthenticationContext(user=owner, session=auth_session)
                participant_id = participant.id

            async def create():
                async with factory() as session:
                    return await create_or_get_direct_conversation(
                        session, auth, participant_id
                    )

            first, second = await asyncio.gather(create(), create())
            assert first.id == second.id
            async with factory() as session:
                assert (
                    await session.scalar(select(func.count()).select_from(Conversation))
                    == 1
                )
                assert (
                    await session.scalar(
                        select(func.count()).select_from(ConversationMember)
                    )
                    == 2
                )
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_group_membership_roles_admin_rules_and_rejoin(conversations_context) -> None:
    client, factory = conversations_context
    auth_a = login(client, factory, PHONE_A)
    user_b_id = asyncio.run(add_user(factory, PHONE_B, "Bea Example"))
    user_c_id = asyncio.run(add_user(factory, PHONE_C, "Casey Example"))
    headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
    for user_id in (user_b_id, user_c_id):
        added = client.post(
            "/api/v1/contacts",
            headers=headers_a,
            json={"contact_user_id": user_id},
        )
        assert added.status_code == 200

    created = client.post(
        "/api/v1/conversations/groups",
        headers=headers_a,
        json={
            "name": "  Study group  ",
            "member_ids": [user_b_id, user_b_id],
            "avatar_url": "/avatars/avatar-01.svg",
        },
    )
    assert created.status_code == 201
    group = created.json()
    assert group["display_name"] == "Study group"
    assert group["avatar_url"] == "/avatars/avatar-01.svg"
    assert group["current_user_role"] == "admin"
    assert group["created_by_id"] == auth_a["user"]["id"]
    assert group["member_count"] == 2
    assert {
        member["role"]
        for member in group["participants"]
        if member["id"] == auth_a["user"]["id"]
    } == {"admin"}
    assert {
        member["role"] for member in group["participants"] if member["id"] == user_b_id
    } == {"member"}
    group_id = group["id"]
    assert (
        client.get(f"/api/v1/conversations/{group_id}/members").json()
        == group["participants"]
    )
    assert (
        client.post(
            "/api/v1/conversations/groups",
            headers={"Origin": ORIGIN},
            json={"name": "Missing CSRF", "member_ids": [user_b_id]},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/conversations/groups",
            headers=headers_a,
            json={"name": "   ", "member_ids": [user_b_id]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/conversations/groups",
            headers=headers_a,
            json={"name": "Missing member", "member_ids": [999999]},
        ).status_code
        == 404
    )

    async def fail_membership_insert() -> None:
        async with factory() as session:
            await session.execute(
                text(
                    "CREATE TRIGGER fail_group_member BEFORE INSERT ON "
                    "conversation_members BEGIN SELECT RAISE(ABORT, 'injected'); END"
                )
            )
            await session.commit()

    asyncio.run(fail_membership_insert())
    failed_atomic_create = client.post(
        "/api/v1/conversations/groups",
        headers=headers_a,
        json={"name": "Must rollback", "member_ids": [user_b_id]},
    )
    assert failed_atomic_create.status_code == 500

    async def remove_insert_trigger_and_count_groups() -> int:
        async with factory() as session:
            await session.execute(text("DROP TRIGGER fail_group_member"))
            count = await session.scalar(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.type == "group")
            )
            await session.commit()
            return count or 0

    assert asyncio.run(remove_insert_trigger_and_count_groups()) == 1
    with TestClient(app, raise_server_exceptions=False) as unauthenticated:
        assert (
            unauthenticated.post(
                "/api/v1/conversations/groups",
                headers={"Origin": ORIGIN, "X-CSRF-Token": "invalid"},
                json={"name": "No session", "member_ids": [user_b_id]},
            ).status_code
            == 401
        )

    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        assert (
            client_b.patch(
                f"/api/v1/conversations/{group_id}",
                headers=headers_b,
                json={"name": "Renamed by member"},
            ).status_code
            == 403
        )
        assert (
            client_b.post(
                f"/api/v1/conversations/{group_id}/members",
                headers=headers_b,
                json={"member_ids": [user_c_id]},
            ).status_code
            == 403
        )

    updated = client.patch(
        f"/api/v1/conversations/{group_id}",
        headers=headers_a,
        json={"name": "Study group II"},
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Study group II"
    assert (
        client.post(
            f"/api/v1/conversations/{group_id}/members",
            headers=headers_a,
            json={"member_ids": [user_b_id]},
        ).status_code
        == 409
    )
    added_member = client.post(
        f"/api/v1/conversations/{group_id}/members",
        headers=headers_a,
        json={"member_ids": [user_c_id, user_c_id]},
    )
    assert added_member.status_code == 200
    assert {member["id"] for member in added_member.json()["participants"]} == {
        auth_a["user"]["id"],
        user_b_id,
        user_c_id,
    }

    async def get_group_member_joined_at() -> datetime:
        async with factory() as session:
            joined = await session.scalar(
                select(ConversationMember.joined_at).where(
                    ConversationMember.conversation_id == group_id,
                    ConversationMember.user_id == user_c_id,
                )
            )
            assert joined is not None
            return joined

    first_joined_at = asyncio.run(get_group_member_joined_at())

    removed = client.delete(
        f"/api/v1/conversations/{group_id}/members/{user_c_id}",
        headers=headers_a,
    )
    assert removed.status_code == 200
    assert user_c_id not in {member["id"] for member in removed.json()["participants"]}
    rejoined = client.post(
        f"/api/v1/conversations/{group_id}/members",
        headers=headers_a,
        json={"member_ids": [user_c_id]},
    )
    assert rejoined.status_code == 200

    joined_again = asyncio.run(get_group_member_joined_at())
    assert joined_again > first_joined_at
    assert (
        client.delete(
            f"/api/v1/conversations/{group_id}/members/{user_c_id}",
            headers=headers_a,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/conversations/{group_id}/leave", headers=headers_a
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/v1/conversations/{group_id}/members/{user_b_id}",
            headers=headers_a,
        ).status_code
        == 200
    )
    left = client.post(f"/api/v1/conversations/{group_id}/leave", headers=headers_a)
    assert left.status_code == 204
    assert left.content == b""
    assert client.get(f"/api/v1/conversations/{group_id}").status_code == 404

    async def verify_retained_history() -> None:
        async with factory() as session:
            retained = await session.get(Conversation, group_id)
            assert retained is not None
            members = (
                await session.scalars(
                    select(ConversationMember).where(
                        ConversationMember.conversation_id == group_id
                    )
                )
            ).all()
            assert all(member.left_at is not None for member in members)
            assert {member.user_id for member in members} == {
                auth_a["user"]["id"],
                user_b_id,
                user_c_id,
            }

    asyncio.run(verify_retained_history())
