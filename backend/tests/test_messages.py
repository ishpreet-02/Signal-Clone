import asyncio
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.websockets import WebSocketDisconnect

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge, Session
from app.features.auth.websocket_tickets import TicketRateLimitError, TicketStore
from app.features.conversations.models import Conversation, ConversationMember
from app.features.messages.models import Message, MessageReceipt
from app.features.users.models import User
from app.main import app

ORIGIN = "http://localhost:3000"
PHONE_A = "+12025550103"
PHONE_B = "+12025550104"
PHONE_C = "+12025550105"


@pytest.fixture
def messages_context(
    tmp_path,
) -> Iterator[tuple[TestClient, async_sessionmaker, Settings]]:
    engine = build_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'messages.db').as_posix()}"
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
    app.state.message_session_factory = factory
    app.state.message_settings = settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, factory, settings
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_settings, None)
        for name in ("message_session_factory", "message_settings"):
            if hasattr(app.state, name):
                delattr(app.state, name)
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


async def create_direct(factory: async_sessionmaker) -> tuple[int, int, int, int]:
    async with factory() as session:
        user_a = await session.scalar(select(User).where(User.phone_number == PHONE_A))
        if user_a is None:
            user_a = User(phone_number=PHONE_A, display_name="Ari")
            session.add(user_a)
        user_b = User(phone_number=PHONE_B, display_name="Bea")
        user_c = User(phone_number=PHONE_C, display_name="Cal")
        session.add_all([user_b, user_c])
        await session.flush()
        key = ":".join(str(user_id) for user_id in sorted((user_a.id, user_b.id)))
        conversation = Conversation(
            type="direct", direct_key=key, created_by_id=user_a.id
        )
        session.add(conversation)
        await session.flush()
        session.add_all(
            [
                ConversationMember(conversation_id=conversation.id, user_id=user_a.id),
                ConversationMember(conversation_id=conversation.id, user_id=user_b.id),
            ]
        )
        await session.commit()
        return user_a.id, user_b.id, user_c.id, conversation.id


def test_message_persistence_idempotency_receipts_and_preview(messages_context) -> None:
    client, factory, _ = messages_context
    auth = login(client, factory, PHONE_A)
    user_a, user_b, user_c, conversation_id = asyncio.run(create_direct(factory))
    identifier = str(uuid4())
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=headers,
        json={"client_message_id": identifier, "content": "  Hello there!  "},
    )
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    saved = response.json()
    assert saved["sender_id"] == user_a
    assert saved["content"] == "Hello there!"
    assert saved["client_message_id"] == identifier
    assert saved["created_at"].endswith("Z")

    duplicate = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=headers,
        json={"client_message_id": identifier, "content": "Hello there!"},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == saved["id"]
    conflict = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=headers,
        json={"client_message_id": identifier, "content": "different"},
    )
    assert conflict.status_code == 409

    async def create_another_direct() -> int:
        async with factory() as session:
            key = ":".join(str(value) for value in sorted((user_a, user_c)))
            other = Conversation(type="direct", direct_key=key, created_by_id=user_a)
            session.add(other)
            await session.flush()
            session.add_all(
                [
                    ConversationMember(conversation_id=other.id, user_id=user_a),
                    ConversationMember(conversation_id=other.id, user_id=user_c),
                ]
            )
            await session.commit()
            return other.id

    other_id = asyncio.run(create_another_direct())
    wrong_conversation = client.post(
        f"/api/v1/conversations/{other_id}/messages",
        headers=headers,
        json={"client_message_id": identifier, "content": "Hello there!"},
    )
    assert wrong_conversation.status_code == 409

    async def persisted() -> tuple[int, int, datetime | None, bool, bool]:
        async with factory() as session:
            count = await session.scalar(select(func.count()).select_from(Message))
            receipt = await session.scalar(select(MessageReceipt))
            conversation = await session.get(Conversation, conversation_id)
            assert receipt is not None
            assert conversation is not None
            return (
                count or 0,
                receipt.user_id,
                conversation.updated_at,
                receipt.delivered_at is not None,
                receipt.read_at is not None,
            )

    count, receipt_user_id, activity, delivered, read = asyncio.run(persisted())
    assert count == 1
    assert receipt_user_id == user_b
    assert activity is not None
    assert delivered is False
    assert read is False
    conversations = client.get("/api/v1/conversations")
    assert conversations.status_code == 200
    assert conversations.json()[0]["latest_message"] == "Hello there!"


def test_message_request_accept_persists_and_allows_recipient_reply(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        path = f"/api/v1/conversations/{conversation_id}"
        message_path = f"{path}/messages"
        request_path = f"{path}/request/accept"
        request_headers = {
            "Origin": ORIGIN,
            "X-CSRF-Token": auth_a["csrf_token"],
        }
        first = client_a.post(
            message_path,
            headers=request_headers,
            json={"client_message_id": str(uuid4()), "content": "Hello, Bea."},
        )
        assert first.status_code == 201

        incoming = client_b.get(path)
        assert incoming.status_code == 200
        assert incoming.json()["message_request_status"] == "pending"
        assert incoming.json()["message_request_direction"] == "incoming"
        assert incoming.json()["message_request_blocked_by_me"] is False
        with TestClient(app, raise_server_exceptions=False) as anonymous:
            assert anonymous.post(request_path).status_code == 401
        requester_cannot_accept = client_a.post(
            request_path,
            headers=request_headers,
        )
        assert requester_cannot_accept.status_code == 409
        denied_reply = client_b.post(
            message_path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Reply"},
        )
        assert denied_reply.status_code == 403

        missing_csrf = client_b.post(request_path, headers={"Origin": ORIGIN})
        assert missing_csrf.status_code == 403
        untrusted_origin = client_b.post(
            request_path,
            headers={
                "Origin": "https://untrusted.example",
                "X-CSRF-Token": auth_b["csrf_token"],
            },
        )
        assert untrusted_origin.status_code == 403
        accepted = client_b.post(
            request_path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
        )
        assert accepted.status_code == 200
        assert accepted.json()["message_request_status"] == "accepted"
        assert accepted.json()["message_request_direction"] == "incoming"

        reply = client_b.post(
            message_path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Accepted."},
        )
        assert reply.status_code == 201
        refreshed = client_b.get(path)
        assert refreshed.json()["message_request_status"] == "accepted"
        assert refreshed.json()["participants"]

    async def persisted() -> tuple[str | None, int | None, int]:
        async with factory() as session:
            conversation = await session.get(Conversation, conversation_id)
            count = await session.scalar(select(func.count()).select_from(Message))
            assert conversation is not None
            return (
                conversation.message_request_status,
                conversation.message_requester_id,
                count or 0,
            )

    state, requester_id, message_count = asyncio.run(persisted())
    assert state == "accepted"
    assert requester_id == user_a
    assert message_count == 2
    assert user_a != user_b


def test_message_request_block_persists_and_rejects_future_messages(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        path = f"/api/v1/conversations/{conversation_id}"
        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        first = client_a.post(
            f"{path}/messages",
            headers=headers_a,
            json={"client_message_id": str(uuid4()), "content": "Request"},
        )
        assert first.status_code == 201
        blocked = client_b.post(f"{path}/request/block", headers=headers_b)
        assert blocked.status_code == 200
        assert blocked.json()["message_request_status"] == "blocked"
        assert blocked.json()["message_request_blocked_by_me"] is True
        rejected = client_a.post(
            f"{path}/messages",
            headers=headers_a,
            json={"client_message_id": str(uuid4()), "content": "Follow-up"},
        )
        assert rejected.status_code == 403
        repeated_block = client_b.post(f"{path}/request/block", headers=headers_b)
        assert repeated_block.status_code == 200

    async def persisted() -> tuple[str | None, int | None, int]:
        async with factory() as session:
            conversation = await session.get(Conversation, conversation_id)
            count = await session.scalar(select(func.count()).select_from(Message))
            assert conversation is not None
            return (
                conversation.message_request_status,
                conversation.message_request_blocked_by_id,
                count or 0,
            )

    state, blocked_by_id, message_count = asyncio.run(persisted())
    assert state == "blocked"
    assert blocked_by_id == user_b
    assert message_count == 1
    assert user_a != user_b


def test_receipt_failure_rolls_back_message_and_activity(messages_context) -> None:
    client, factory, _ = messages_context
    auth = login(client, factory, PHONE_A)
    _, _, _, conversation_id = asyncio.run(create_direct(factory))

    async def install_trigger() -> datetime:
        async with factory() as session:
            conversation = await session.get(Conversation, conversation_id)
            assert conversation is not None
            before = conversation.updated_at
            await session.execute(
                text(
                    "CREATE TRIGGER reject_receipt BEFORE INSERT ON message_receipts "
                    "BEGIN SELECT RAISE(ABORT, 'test rollback'); END"
                )
            )
            await session.commit()
            return before

    before_activity = asyncio.run(install_trigger())
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "rollback"},
    )
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"

    async def inspect() -> tuple[int, datetime]:
        async with factory() as session:
            count = await session.scalar(select(func.count()).select_from(Message))
            conversation = await session.get(Conversation, conversation_id)
            assert conversation is not None
            return count or 0, conversation.updated_at

    count, activity = asyncio.run(inspect())
    assert count == 0
    assert activity == before_activity


def test_message_csrf_membership_validation_and_cursor_paging(messages_context) -> None:
    client, factory, _ = messages_context
    auth = login(client, factory, PHONE_A)
    _, _, user_c, conversation_id = asyncio.run(create_direct(factory))
    path = f"/api/v1/conversations/{conversation_id}/messages"
    assert (
        client.post(
            path, json={"client_message_id": str(uuid4()), "content": "x"}
        ).status_code
        == 403
    )
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    user_a_id = auth["user"]["id"]

    async def create_group() -> int:
        async with factory() as session:
            user_a = await session.get(User, user_a_id)
            user_b = await session.scalar(
                select(User).where(User.phone_number == PHONE_B)
            )
            assert user_a is not None and user_b is not None
            group = Conversation(
                type="group", name="Test group", created_by_id=user_a_id
            )
            session.add(group)
            await session.flush()
            session.add_all(
                [
                    ConversationMember(conversation_id=group.id, user_id=user_a_id),
                    ConversationMember(conversation_id=group.id, user_id=user_b.id),
                ]
            )
            await session.commit()
            return group.id

    group_id = asyncio.run(create_group())
    group_post = client.post(
        f"/api/v1/conversations/{group_id}/messages",
        headers=headers,
        json={"client_message_id": str(uuid4()), "content": "not supported"},
    )
    assert group_post.status_code == 404
    assert (
        client.post(
            path,
            headers={**headers, "Origin": "https://bad.example"},
            json={"client_message_id": str(uuid4()), "content": "x"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            path,
            headers=headers,
            json={"client_message_id": str(uuid4()), "content": "  "},
        ).status_code
        == 422
    )
    assert (
        client.post(
            path, headers=headers, json={"client_message_id": "bad", "content": "x"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            path,
            headers=headers,
            json={"client_message_id": str(uuid4()), "content": "x" * 10001},
        ).status_code
        == 422
    )
    with TestClient(app, raise_server_exceptions=False) as unauthenticated:
        assert unauthenticated.get(path).status_code == 401

    ids = []
    for content in ("one", "two", "three"):
        response = client.post(
            path,
            headers=headers,
            json={"client_message_id": str(uuid4()), "content": content},
        )
        assert response.status_code == 201
        ids.append(response.json()["id"])
    latest = client.get(f"{path}?limit=2")
    assert [row["content"] for row in latest.json()["messages"]] == ["two", "three"]
    assert latest.json()["has_more"] is True
    older = client.get(f"{path}?before_id={ids[1]}&limit=2")
    assert [row["content"] for row in older.json()["messages"]] == ["one"]
    sync = client.get(f"{path}?after_id={ids[0]}&limit=2")
    assert [row["content"] for row in sync.json()["messages"]] == ["two", "three"]
    app.state.message_session_factory = factory
    with TestClient(app, raise_server_exceptions=False) as unrelated:
        auth_c = login(unrelated, factory, PHONE_C)
        assert unrelated.get(path).status_code == 404
        assert (
            unrelated.post(
                path,
                headers={"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]},
                json={"client_message_id": str(uuid4()), "content": "no"},
            ).status_code
            == 404
        )


def test_concurrent_same_identifier_creates_one_record(messages_context) -> None:
    client, factory, _ = messages_context
    auth = login(client, factory, PHONE_A)
    _, _, _, conversation_id = asyncio.run(create_direct(factory))
    identifier = str(uuid4())
    cookie = client.cookies.get("signal_session")
    request_headers = {
        "Origin": ORIGIN,
        "X-CSRF-Token": auth["csrf_token"],
        "Cookie": f"signal_session={cookie}",
    }

    def submit() -> int:
        with TestClient(app, raise_server_exceptions=False) as concurrent_client:
            return concurrent_client.post(
                f"/api/v1/conversations/{conversation_id}/messages",
                headers=request_headers,
                json={"client_message_id": identifier, "content": "concurrent"},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _: submit(), range(2)))
    assert statuses == [201, 201]

    async def count_messages() -> int:
        async with factory() as session:
            return await session.scalar(select(func.count()).select_from(Message)) or 0

    assert asyncio.run(count_messages()) == 1


def test_websocket_ticket_auth_replay_and_participant_broadcast(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    client_b = TestClient(app, raise_server_exceptions=False)
    auth_b = login(client_b, factory, PHONE_B)
    assert (
        client_b.post("/api/v1/auth/ws-ticket", headers={"Origin": ORIGIN}).status_code
        == 403
    )
    assert (
        client_b.post(
            "/api/v1/auth/ws-ticket",
            headers={
                "Origin": "https://bad.example",
                "X-CSRF-Token": auth_b["csrf_token"],
            },
        ).status_code
        == 403
    )
    ticket_response = client_b.post(
        "/api/v1/auth/ws-ticket",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
    )
    assert ticket_response.status_code == 200
    assert ticket_response.headers["cache-control"] == "no-store"
    ticket = ticket_response.json()["ticket"]
    with client_b.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
        websocket.send_json({"type": "auth", "ticket": ticket})
        assert websocket.receive_json() == {"type": "authenticated"}
        client_message_id = str(uuid4())
        response = client_a.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
            json={"client_message_id": client_message_id, "content": "live"},
        )
        assert response.status_code == 201
        event = websocket.receive_json()
        assert event["type"] == "message.created"
        assert event["data"]["id"] == response.json()["id"]
        assert event["data"]["sender_id"] == user_a
        assert event["data"]["conversation_id"] == conversation_id

        async def revoke_user_session() -> None:
            async with factory() as session:
                record = await session.scalar(
                    select(Session).where(Session.user_id == user_b)
                )
                assert record is not None
                record.revoked_at = utc_now()
                await session.commit()

        asyncio.run(revoke_user_session())
        websocket.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as invalidated:
            websocket.receive_json()
        assert invalidated.value.code == 4401

    with pytest.raises(WebSocketDisconnect) as rejected:
        with client_b.websocket_connect("/ws", headers={"Origin": ORIGIN}) as replay:
            replay.send_json({"type": "auth", "ticket": ticket})
            replay.receive_json()
    assert rejected.value.code == 4401
    assert user_b != user_a


def test_websocket_rejects_untrusted_origin_and_revoked_session(
    messages_context,
) -> None:
    client, factory, _ = messages_context
    auth = login(client, factory, PHONE_A)
    ticket_response = client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]},
    )
    ticket = ticket_response.json()["ticket"]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"Origin": "https://bad.example"}):
            pass

    async def revoke() -> None:
        async with factory() as session:
            record = await session.scalar(
                select(Session).where(Session.user_id == auth["user"]["id"])
            )
            assert record is not None
            record.revoked_at = utc_now()
            await session.commit()

    asyncio.run(revoke())
    with pytest.raises(WebSocketDisconnect) as rejected:
        with client.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
            websocket.send_json({"type": "auth", "ticket": ticket})
            websocket.receive_json()
    assert rejected.value.code == 4401


def test_websocket_authentication_timeout_closes_connection(
    messages_context, monkeypatch
) -> None:
    client, factory, _ = messages_context
    login(client, factory, PHONE_A)
    from app.features.messages import realtime

    monkeypatch.setattr(realtime, "AUTH_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(WebSocketDisconnect) as rejected:
        with client.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
            websocket.receive_json()
    assert rejected.value.code == 4401


def test_websocket_ticket_is_single_use_and_rate_limited() -> None:
    store = TicketStore()
    session_id = uuid4()

    async def exercise() -> None:
        now = [100.0]
        expiring_store = TicketStore(clock=lambda: now[0])
        expiring_ticket = await expiring_store.issue(2, uuid4())
        now[0] += 31
        assert await expiring_store.consume(expiring_ticket) is None

        ticket = await store.issue(1, session_id)
        assert len(ticket) >= 40
        consumed = await store.consume(ticket)
        assert consumed is not None and consumed.session_id == session_id
        assert await store.consume(ticket) is None
        for _ in range(4):
            await store.issue(1, session_id)
        with pytest.raises(TicketRateLimitError):
            await store.issue(1, session_id)

    asyncio.run(exercise())
