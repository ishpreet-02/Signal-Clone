import asyncio
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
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
from app.features.contacts.models import Contact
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


def receive_expected_event(
    websocket,
    expected_type: str,
    *,
    allowed_presence_user_ids: set[int] | None = None,
    max_events: int = 4,
) -> dict:
    allowed_users = allowed_presence_user_ids or set()
    for _ in range(max_events):
        event = websocket.receive_json()
        if event.get("type") == expected_type:
            return event
        if (
            event.get("type") == "presence.updated"
            and event.get("data", {}).get("user_id") in allowed_users
        ):
            continue
        raise AssertionError(f"Unexpected event before {expected_type}: {event!r}")
    raise AssertionError(f"Did not receive {expected_type} within {max_events} events")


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
    by_id = {row["id"]: row for row in conversations.json()}
    assert [row["id"] for row in conversations.json()] == [other_id, conversation_id]
    assert by_id[conversation_id]["latest_message"] == "Hello there!"
    assert by_id[conversation_id]["unread_count"] == 0
    assert by_id[other_id]["latest_message"] is None
    assert by_id[other_id]["unread_count"] == 0

    with TestClient(app, raise_server_exceptions=False) as client_b:
        login(client_b, factory, PHONE_B)
        recipient_conversations = client_b.get("/api/v1/conversations")
        assert recipient_conversations.status_code == 200
        assert recipient_conversations.json()[0]["id"] == conversation_id
        assert recipient_conversations.json()[0]["latest_message"] == "Hello there!"
        assert recipient_conversations.json()[0]["unread_count"] == 1


def test_receipts_are_authorized_monotonic_and_private_until_acceptance(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    _, user_b, user_c, conversation_id = asyncio.run(create_direct(factory))
    path = f"/api/v1/conversations/{conversation_id}"
    message = client_a.post(
        f"{path}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "Request message"},
    ).json()
    client_b = TestClient(app, raise_server_exceptions=False)
    auth_b = login(client_b, factory, PHONE_B)
    headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
    assert client_b.get("/api/v1/conversations").json()[0]["unread_count"] == 1
    receipt_path = f"{path}/receipts"
    assert (
        client_b.post(
            receipt_path,
            headers={"Origin": ORIGIN},
            json={"status": "delivered", "message_ids": [message["id"]]},
        ).status_code
        == 403
    )
    assert (
        client_b.post(
            receipt_path,
            headers={**headers_b, "Origin": "https://bad.example"},
            json={"status": "delivered", "message_ids": [message["id"]]},
        ).status_code
        == 403
    )
    assert (
        client_b.post(
            receipt_path,
            headers=headers_b,
            json={"status": "delivered", "message_ids": [message["id"], message["id"]]},
        ).status_code
        == 422
    )
    delivered = client_b.post(
        receipt_path,
        headers=headers_b,
        json={"status": "delivered", "message_ids": [message["id"]]},
    )
    assert delivered.status_code == 200
    delivered_at = delivered.json()["receipts"][0]["delivered_at"]
    assert delivered_at is not None
    assert (
        client_a.get(f"{path}/messages").json()["messages"][0]["status"] == "delivered"
    )
    assert (
        client_b.post(
            receipt_path,
            headers=headers_b,
            json={"status": "read", "message_ids": [message["id"]]},
        ).status_code
        == 403
    )
    accepted = client_b.post(f"{path}/request/accept", headers=headers_b)
    assert accepted.status_code == 200
    read = client_b.post(
        receipt_path,
        headers=headers_b,
        json={"status": "read", "message_ids": [message["id"]]},
    )
    assert read.status_code == 200
    read_at = read.json()["receipts"][0]["read_at"]
    assert read_at is not None
    assert read.json()["receipts"][0]["delivered_at"] == delivered_at
    assert datetime.fromisoformat(
        read_at.replace("Z", "+00:00")
    ) >= datetime.fromisoformat(delivered_at.replace("Z", "+00:00"))
    cookie = client_b.cookies.get("signal_session")

    def acknowledge(status: str) -> int:
        with TestClient(app, raise_server_exceptions=False) as concurrent_client:
            response = concurrent_client.post(
                receipt_path,
                headers={
                    "Origin": ORIGIN,
                    "X-CSRF-Token": auth_b["csrf_token"],
                    "Cookie": f"signal_session={cookie}",
                },
                json={"status": status, "message_ids": [message["id"]]},
            )
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(acknowledge, ("delivered", "read")))
    assert statuses == [200, 200]
    repeated = client_b.post(
        receipt_path,
        headers=headers_b,
        json={"status": "delivered", "message_ids": [message["id"]]},
    )
    assert repeated.json()["receipts"][0]["read_at"] == read_at
    assert client_a.get(f"{path}/messages").json()["messages"][0]["status"] == "read"
    assert client_a.get("/api/v1/conversations").json()[0]["unread_count"] == 0
    duplicate_send = client_a.post(
        f"{path}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        json={
            "client_message_id": message["client_message_id"],
            "content": message["content"],
        },
    )
    assert duplicate_send.status_code == 201
    assert duplicate_send.json()["status"] == "read"
    assert (
        client_a.post(
            receipt_path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
            json={"status": "read", "message_ids": [message["id"]]},
        ).status_code
        == 404
    )
    client_c = TestClient(app, raise_server_exceptions=False)
    auth_c = login(client_c, factory, PHONE_C)
    assert (
        client_c.post(
            receipt_path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]},
            json={"status": "read", "message_ids": [message["id"]]},
        ).status_code
        == 404
    )
    assert user_b != user_c
    assert client_b.post(f"{path}/request/block", headers=headers_b).status_code == 200
    assert (
        client_b.post(
            receipt_path,
            headers=headers_b,
            json={"status": "delivered", "message_ids": [message["id"]]},
        ).status_code
        == 403
    )


def test_receipt_updates_broadcast_only_after_persistence(messages_context) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    _, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    path = f"/api/v1/conversations/{conversation_id}"
    message = client_a.post(
        f"{path}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "Receipt event"},
    ).json()
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        assert (
            client_b.post(f"{path}/request/accept", headers=headers_b).status_code
            == 200
        )
        ticket = client_a.post(
            "/api/v1/auth/ws-ticket",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        ).json()["ticket"]

        async def receipt_timestamps() -> tuple[datetime | None, datetime | None]:
            async with factory() as session:
                receipt = await session.scalar(
                    select(MessageReceipt).where(
                        MessageReceipt.message_id == message["id"]
                    )
                )
                assert receipt is not None
                return receipt.delivered_at, receipt.read_at

        with client_a.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
            websocket.send_json({"type": "auth", "ticket": ticket})
            assert websocket.receive_json() == {"type": "authenticated"}
            delivered = client_b.post(
                f"{path}/receipts",
                headers=headers_b,
                json={"status": "delivered", "message_ids": [message["id"]]},
            )
            assert delivered.status_code == 200
            delivered_event = websocket.receive_json()
            assert delivered_event["type"] == "receipt.updated"
            assert delivered_event["data"]["delivered_at"] is not None
            assert asyncio.run(receipt_timestamps())[0] is not None
            read = client_b.post(
                f"{path}/receipts",
                headers=headers_b,
                json={"status": "read", "message_ids": [message["id"]]},
            )
            assert read.status_code == 200
            read_event = websocket.receive_json()
            assert read_event["type"] == "receipt.updated"
            assert read_event["data"]["read_at"] is not None
            assert asyncio.run(receipt_timestamps())[1] is not None
        assert user_b != auth_a["user"]["id"]


def test_typing_presence_and_multiple_connections_follow_authorized_membership(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    path = f"/api/v1/conversations/{conversation_id}"
    initial = client_a.post(
        f"{path}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "Hello"},
    )
    assert initial.status_code == 201

    def issue_ticket(client: TestClient, csrf_token: str) -> str:
        response = client.post(
            "/api/v1/auth/ws-ticket",
            headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_token},
        )
        assert response.status_code == 200
        return response.json()["ticket"]

    with TestClient(app, raise_server_exceptions=False) as client_b1:
        auth_b1 = login(client_b1, factory, PHONE_B)
        acceptance = client_b1.post(
            f"{path}/request/accept",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b1["csrf_token"]},
        )
        assert acceptance.status_code == 200
        with client_a.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_a:
            ws_a.send_json(
                {
                    "type": "auth",
                    "ticket": issue_ticket(client_a, auth_a["csrf_token"]),
                }
            )
            assert ws_a.receive_json() == {"type": "authenticated"}
            ws_a.send_json(
                {"type": "presence.subscribe", "conversation_id": conversation_id}
            )
            assert ws_a.receive_json() == {
                "type": "presence.updated",
                "data": {
                    "user_id": user_b,
                    "online": False,
                    "last_seen_at": None,
                },
            }
            with TestClient(app, raise_server_exceptions=False) as client_b2:
                auth_b2 = login(client_b2, factory, PHONE_B)
                first_context = client_b1.websocket_connect(
                    "/ws", headers={"Origin": ORIGIN}
                )
                ws_b1 = first_context.__enter__()
                ws_b1.send_json(
                    {
                        "type": "auth",
                        "ticket": issue_ticket(client_b1, auth_b1["csrf_token"]),
                    }
                )
                assert ws_b1.receive_json() == {"type": "authenticated"}
                assert ws_a.receive_json() == {
                    "type": "presence.updated",
                    "data": {"user_id": user_b, "online": True, "last_seen_at": None},
                }

                second_context = client_b2.websocket_connect(
                    "/ws", headers={"Origin": ORIGIN}
                )
                ws_b2 = second_context.__enter__()
                ws_b2.send_json(
                    {
                        "type": "auth",
                        "ticket": issue_ticket(client_b2, auth_b2["csrf_token"]),
                    }
                )
                assert ws_b2.receive_json() == {"type": "authenticated"}
                first_context.__exit__(None, None, None)
                ws_b2.send_json({"type": "ping"})
                assert ws_b2.receive_json() == {"type": "pong"}

                ws_b2.send_json(
                    {"type": "typing.start", "conversation_id": conversation_id}
                )
                typing = ws_a.receive_json()
                assert typing["type"] == "typing.updated"
                assert typing["data"]["user_id"] == user_b
                assert typing["data"]["is_typing"] is True
                second_context.__exit__(None, None, None)
                stopped = ws_a.receive_json()
                assert stopped["type"] == "typing.updated"
                assert stopped["data"]["is_typing"] is False
                offline = ws_a.receive_json()
                assert offline["type"] == "presence.updated"
                assert offline["data"]["user_id"] == user_b
                assert offline["data"]["online"] is False

    async def last_seen() -> datetime | None:
        async with factory() as session:
            user = await session.get(User, user_b)
            assert user is not None
            return user.last_seen_at

    assert asyncio.run(last_seen()) is not None
    assert user_a != user_b


def test_pending_message_request_cannot_broadcast_typing_or_presence(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    _, _, _, conversation_id = asyncio.run(create_direct(factory))
    first_message = client_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "Request"},
    )
    assert first_message.status_code == 201
    client_b = TestClient(app, raise_server_exceptions=False)
    auth_b = login(client_b, factory, PHONE_B)
    ticket_response = client_b.post(
        "/api/v1/auth/ws-ticket",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
    )
    assert ticket_response.status_code == 200
    with pytest.raises(WebSocketDisconnect) as rejected:
        with client_b.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
            websocket.send_json(
                {"type": "auth", "ticket": ticket_response.json()["ticket"]}
            )
            assert websocket.receive_json() == {"type": "authenticated"}
            websocket.send_json(
                {"type": "typing.start", "conversation_id": conversation_id}
            )
            websocket.receive_json()
    assert rejected.value.code == 1008


def test_typing_rate_limit_is_per_authenticated_connection() -> None:
    from app.features.messages.realtime import ActiveConnection, ConnectionManager

    manager = ConnectionManager()
    connection = ActiveConnection(websocket=None, user_id=1, session_id=uuid4())
    assert manager.allow_typing_event(connection) is True
    assert manager.allow_typing_event(connection) is False


def test_typing_state_expires_and_broadcasts_stop(monkeypatch) -> None:
    from app.features.messages import realtime

    class FakeWebSocket:
        def __init__(self) -> None:
            self.events: list[dict] = []

        async def send_json(self, event: dict) -> None:
            self.events.append(event)

    async def exercise() -> list[dict]:
        manager = realtime.ConnectionManager()
        sender_socket = FakeWebSocket()
        recipient_socket = FakeWebSocket()
        sender = realtime.ActiveConnection(sender_socket, 1, uuid4())
        recipient = realtime.ActiveConnection(recipient_socket, 2, uuid4())
        assert (await manager.register(sender))[0]
        assert (await manager.register(recipient))[0]
        await manager.typing_event(sender, 1, (2,), True)
        await asyncio.sleep(0.04)
        return recipient_socket.events

    monkeypatch.setattr(realtime, "TYPING_TTL_SECONDS", 0.01)
    events = asyncio.run(exercise())
    assert [event["data"]["is_typing"] for event in events] == [True, False]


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
        accepted_at = accepted.json()["message_request_accepted_at"]
        assert accepted_at is not None

        reply = client_b.post(
            message_path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Accepted."},
        )
        assert reply.status_code == 201
        refreshed = client_b.get(path)
        assert refreshed.json()["message_request_status"] == "accepted"
        assert refreshed.json()["message_request_accepted_at"] == accepted_at
        assert refreshed.json()["participants"]

    async def persisted() -> tuple[str | None, int | None, datetime | None, int]:
        async with factory() as session:
            conversation = await session.get(Conversation, conversation_id)
            count = await session.scalar(select(func.count()).select_from(Message))
            assert conversation is not None
            return (
                conversation.message_request_status,
                conversation.message_requester_id,
                conversation.message_request_accepted_at,
                count or 0,
            )

    state, requester_id, accepted_at, message_count = asyncio.run(persisted())
    assert state == "accepted"
    assert requester_id == user_a
    assert accepted_at is not None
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
        ticket_response = client_b.post(
            "/api/v1/auth/ws-ticket",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
        )
        assert ticket_response.status_code == 200
        with client_b.websocket_connect("/ws", headers={"Origin": ORIGIN}) as websocket:
            websocket.send_json(
                {"type": "auth", "ticket": ticket_response.json()["ticket"]}
            )
            assert websocket.receive_json() == {"type": "authenticated"}
            first = client_a.post(
                f"{path}/messages",
                headers=headers_a,
                json={"client_message_id": str(uuid4()), "content": "Request"},
            )
            assert first.status_code == 201
            message_event = websocket.receive_json()
            assert message_event["type"] == "message.created"
            assert message_event["data"]["id"] == first.json()["id"]
            blocked = client_b.post(f"{path}/request/block", headers=headers_b)
            assert blocked.status_code == 200
            assert blocked.json()["message_request_status"] == "blocked"
            assert blocked.json()["message_request_blocked_by_me"] is True
            request_event = websocket.receive_json()
            assert request_event == {
                "type": "conversation.updated",
                "data": {"conversation_id": conversation_id},
            }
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


def test_saved_recipient_contact_skips_pending_request(messages_context) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))

    async def save_sender_as_contact() -> None:
        async with factory() as session:
            session.add(Contact(owner_id=user_b, contact_id=user_a))
            await session.commit()

    asyncio.run(save_sender_as_contact())
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        response = client_a.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Hello, contact."},
        )
        assert response.status_code == 201
        conversation = client_b.get(f"/api/v1/conversations/{conversation_id}")
        assert conversation.status_code == 200
        assert conversation.json()["message_request_status"] == "accepted"
        assert conversation.json()["message_request_accepted_at"] is None
        reply = client_b.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Hi."},
        )
        assert reply.status_code == 201


def test_concurrent_accept_and_reply_preserve_authorization(messages_context) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    _, _, _, conversation_id = asyncio.run(create_direct(factory))
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        initial = client_a.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Please accept."},
        )
        assert initial.status_code == 201
        cookie_b = client_b.cookies.get("signal_session")
        barrier = Barrier(2)

        def accept() -> int:
            with TestClient(app, raise_server_exceptions=False) as worker:
                barrier.wait(timeout=5)
                return worker.post(
                    f"/api/v1/conversations/{conversation_id}/request/accept",
                    headers={
                        "Origin": ORIGIN,
                        "X-CSRF-Token": auth_b["csrf_token"],
                        "Cookie": f"signal_session={cookie_b}",
                    },
                ).status_code

        def reply() -> int:
            with TestClient(app, raise_server_exceptions=False) as worker:
                barrier.wait(timeout=5)
                return worker.post(
                    f"/api/v1/conversations/{conversation_id}/messages",
                    headers={
                        "Origin": ORIGIN,
                        "X-CSRF-Token": auth_b["csrf_token"],
                        "Cookie": f"signal_session={cookie_b}",
                    },
                    json={"client_message_id": str(uuid4()), "content": "Reply."},
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            accept_future = executor.submit(accept)
            reply_future = executor.submit(reply)
            accept_status = accept_future.result()
            reply_status = reply_future.result()
        assert accept_status == 200
        assert reply_status in {201, 403}

    async def persisted() -> tuple[str | None, datetime | None, int]:
        async with factory() as session:
            conversation = await session.get(Conversation, conversation_id)
            count = await session.scalar(select(func.count()).select_from(Message))
            assert conversation is not None
            return (
                conversation.message_request_status,
                conversation.message_request_accepted_at,
                count or 0,
            )

    state, accepted_at, message_count = asyncio.run(persisted())
    assert state == "accepted"
    assert accepted_at is not None
    assert message_count == (2 if reply_status == 201 else 1)


def test_concurrent_block_and_message_leave_blocked(messages_context) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        initial = client_a.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
            json={"client_message_id": str(uuid4()), "content": "Initial request."},
        )
        assert initial.status_code == 201
        cookie_a = client_a.cookies.get("signal_session")
        cookie_b = client_b.cookies.get("signal_session")
        barrier = Barrier(2)

        def block() -> int:
            with TestClient(app, raise_server_exceptions=False) as worker:
                barrier.wait(timeout=5)
                return worker.post(
                    f"/api/v1/conversations/{conversation_id}/request/block",
                    headers={
                        "Origin": ORIGIN,
                        "X-CSRF-Token": auth_b["csrf_token"],
                        "Cookie": f"signal_session={cookie_b}",
                    },
                ).status_code

        def follow_up() -> int:
            with TestClient(app, raise_server_exceptions=False) as worker:
                barrier.wait(timeout=5)
                return worker.post(
                    f"/api/v1/conversations/{conversation_id}/messages",
                    headers={
                        "Origin": ORIGIN,
                        "X-CSRF-Token": auth_a["csrf_token"],
                        "Cookie": f"signal_session={cookie_a}",
                    },
                    json={"client_message_id": str(uuid4()), "content": "Follow-up."},
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            block_future = executor.submit(block)
            message_future = executor.submit(follow_up)
            block_status = block_future.result()
            message_status = message_future.result()
        assert block_status == 200
        assert message_status in {201, 403}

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
    assert message_count == (2 if message_status == 201 else 1)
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

    async def inspect() -> tuple[int, datetime, str | None, int | None]:
        async with factory() as session:
            count = await session.scalar(select(func.count()).select_from(Message))
            conversation = await session.get(Conversation, conversation_id)
            assert conversation is not None
            return (
                count or 0,
                conversation.updated_at,
                conversation.message_request_status,
                conversation.message_requester_id,
            )

    count, activity, request_status, requester_id = asyncio.run(inspect())
    assert count == 0
    assert activity == before_activity
    assert request_status is None
    assert requester_id is None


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
    assert group_post.status_code == 201
    assert group_post.json()["content"] == "not supported"
    assert client.get(f"/api/v1/conversations/{group_id}/messages").status_code == 200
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


def test_group_history_receipts_and_unread_respect_membership_time(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a_id = auth_a["user"]["id"]

    async def prepare() -> tuple[int, int, int, int]:
        async with factory() as session:
            users = [
                await session.scalar(select(User).where(User.phone_number == phone))
                for phone in (PHONE_B, PHONE_C, "+12025550106")
            ]
            for index, user in enumerate(users):
                if user is None:
                    user = User(
                        phone_number=(PHONE_B, PHONE_C, "+12025550106")[index],
                        display_name=("Bea", "Cal", "Drew")[index],
                    )
                    session.add(user)
                    users[index] = user
            await session.flush()
            session.add_all(
                Contact(owner_id=user_a_id, contact_id=user.id) for user in users
            )
            await session.commit()
            return users[0].id, users[1].id, users[2].id, user_a_id

    user_b_id, user_c_id, user_d_id, _ = asyncio.run(prepare())
    headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
    group_response = client_a.post(
        "/api/v1/conversations/groups",
        headers=headers_a,
        json={"name": "Messages", "member_ids": [user_b_id]},
    )
    assert group_response.status_code == 201
    conversation_id = group_response.json()["id"]
    first = client_a.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=headers_a,
        json={"client_message_id": str(uuid4()), "content": "Before Cal joined"},
    )
    assert first.status_code == 201
    first_id = first.json()["id"]
    added = client_a.post(
        f"/api/v1/conversations/{conversation_id}/members",
        headers=headers_a,
        json={"member_ids": [user_c_id]},
    )
    assert added.status_code == 200

    with TestClient(app, raise_server_exceptions=False) as client_c:
        auth_c = login(client_c, factory, PHONE_C)
        page_c = client_c.get(f"/api/v1/conversations/{conversation_id}/messages")
        assert page_c.status_code == 200
        assert page_c.json()["messages"] == []
        conversation_c = client_c.get(f"/api/v1/conversations/{conversation_id}")
        assert conversation_c.json()["unread_count"] == 0
        headers_c = {"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]}

        second = client_a.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=headers_a,
            json={"client_message_id": str(uuid4()), "content": "After Cal joined"},
        )
        assert second.status_code == 201
        second_id = second.json()["id"]
        assert (
            client_c.get(f"/api/v1/conversations/{conversation_id}/messages").json()[
                "messages"
            ][0]["id"]
            == second_id
        )
        assert (
            client_c.post(
                f"/api/v1/conversations/{conversation_id}/receipts",
                headers=headers_c,
                json={"status": "read", "message_ids": [second_id]},
            ).status_code
            == 200
        )

    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        unread_b = client_b.get(f"/api/v1/conversations/{conversation_id}")
        assert unread_b.json()["unread_count"] == 2
        assert (
            client_b.post(
                f"/api/v1/conversations/{conversation_id}/receipts",
                headers=headers_b,
                json={"status": "read", "message_ids": [first_id, second_id]},
            ).status_code
            == 200
        )

    messages_a = client_a.get(
        f"/api/v1/conversations/{conversation_id}/messages"
    ).json()["messages"]
    outgoing_second = next(
        message for message in messages_a if message["id"] == second_id
    )
    assert outgoing_second["status"] == "read"
    assert (
        client_a.get(f"/api/v1/conversations/{conversation_id}").json()["unread_count"]
        == 0
    )

    with TestClient(app, raise_server_exceptions=False) as client_d:
        login(client_d, factory, "+12025550106")
        assert (
            client_d.get(
                f"/api/v1/conversations/{conversation_id}/messages"
            ).status_code
            == 404
        )


def test_group_websocket_message_typing_and_removed_member_access(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)

    async def create_contact() -> int:
        async with factory() as session:
            user = User(phone_number=PHONE_B, display_name="Bea")
            session.add(user)
            await session.flush()
            session.add(Contact(owner_id=auth_a["user"]["id"], contact_id=user.id))
            await session.commit()
            return user.id

    user_b_id = asyncio.run(create_contact())
    headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
    group = client_a.post(
        "/api/v1/conversations/groups",
        headers=headers_a,
        json={"name": "Live group", "member_ids": [user_b_id]},
    ).json()
    conversation_id = group["id"]
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        ticket_a = client_a.post("/api/v1/auth/ws-ticket", headers=headers_a).json()[
            "ticket"
        ]
        ticket_b = client_b.post("/api/v1/auth/ws-ticket", headers=headers_b).json()[
            "ticket"
        ]
        with client_a.websocket_connect("/ws", headers={"Origin": ORIGIN}) as socket_a:
            socket_a.send_json({"type": "auth", "ticket": ticket_a})
            assert socket_a.receive_json() == {"type": "authenticated"}
            with client_b.websocket_connect(
                "/ws", headers={"Origin": ORIGIN}
            ) as socket_b:
                socket_b.send_json({"type": "auth", "ticket": ticket_b})
                assert socket_b.receive_json() == {"type": "authenticated"}
                socket_a.send_json(
                    {"type": "typing.start", "conversation_id": conversation_id}
                )
                typing = socket_b.receive_json()
                assert typing["type"] == "typing.updated"
                assert typing["data"]["user_id"] == auth_a["user"]["id"]
                sent = client_a.post(
                    f"/api/v1/conversations/{conversation_id}/messages",
                    headers=headers_a,
                    json={"client_message_id": str(uuid4()), "content": "Live"},
                )
                assert sent.status_code == 201
                delivered = socket_b.receive_json()
                assert delivered["type"] == "message.created"
                assert delivered["data"]["id"] == sent.json()["id"]
                removed = client_a.delete(
                    f"/api/v1/conversations/{conversation_id}/members/{user_b_id}",
                    headers=headers_a,
                )
                assert removed.status_code == 200
                stopped = socket_b.receive_json()
                assert stopped["type"] == "typing.updated"
                assert stopped["data"]["is_typing"] is False
                assert socket_b.receive_json() == {
                    "type": "conversation.updated",
                    "data": {"conversation_id": conversation_id},
                }
                socket_b.send_json(
                    {"type": "typing.start", "conversation_id": conversation_id}
                )
                with pytest.raises(WebSocketDisconnect) as rejected:
                    socket_b.receive_json()
                assert rejected.value.code == 1008
        assert (
            client_b.get(
                f"/api/v1/conversations/{conversation_id}/messages"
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
        acceptance = client_b.post(
            f"/api/v1/conversations/{conversation_id}/request/accept",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
        )
        assert acceptance.status_code == 200
        assert acceptance.json()["message_request_accepted_at"] is not None
        state_event = websocket.receive_json()
        assert state_event == {
            "type": "conversation.updated",
            "data": {"conversation_id": conversation_id},
        }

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


def test_unblock_pending_request_restores_pending_and_enforces_authorization(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    with (
        TestClient(app, raise_server_exceptions=False) as client_b,
        TestClient(app, raise_server_exceptions=False) as client_c,
    ):
        auth_b = login(client_b, factory, PHONE_B)
        auth_c = login(client_c, factory, PHONE_C)
        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        headers_c = {"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]}
        path = f"/api/v1/conversations/{conversation_id}"

        first = client_a.post(
            f"{path}/messages",
            headers=headers_a,
            json={"client_message_id": str(uuid4()), "content": "Initial request"},
        )
        assert first.status_code == 201
        blocked = client_b.post(f"{path}/request/block", headers=headers_b)
        assert blocked.status_code == 200
        assert blocked.json()["message_request_status"] == "blocked"

        assert (
            client_b.post(f"{path}/unblock", headers={"Origin": ORIGIN}).status_code
            == 403
        )
        assert (
            client_b.post(
                f"{path}/unblock",
                headers={
                    "Origin": "https://untrusted.example",
                    "X-CSRF-Token": auth_b["csrf_token"],
                },
            ).status_code
            == 403
        )
        assert client_a.post(f"{path}/unblock", headers=headers_a).status_code == 403
        assert client_c.post(f"{path}/unblock", headers=headers_c).status_code == 404

        ticket = client_a.post("/api/v1/auth/ws-ticket", headers=headers_a).json()[
            "ticket"
        ]
        with client_a.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_a:
            ws_a.send_json({"type": "auth", "ticket": ticket})
            assert ws_a.receive_json() == {"type": "authenticated"}

            unblocked = client_b.post(f"{path}/unblock", headers=headers_b)
            assert unblocked.status_code == 200
            assert unblocked.headers["cache-control"] == "no-store"
            assert unblocked.json()["message_request_status"] == "pending"
            assert unblocked.json()["message_request_blocked_by_me"] is False
            assert ws_a.receive_json() == {
                "type": "conversation.updated",
                "data": {"conversation_id": conversation_id},
            }

        repeated = client_b.post(f"{path}/unblock", headers=headers_b)
        assert repeated.status_code == 200
        assert repeated.json()["message_request_status"] == "pending"

        # Recipient still cannot reply until accepting the restored pending request.
        still_pending = client_b.post(
            f"{path}/messages",
            headers=headers_b,
            json={"client_message_id": str(uuid4()), "content": "Premature reply"},
        )
        assert still_pending.status_code == 403

        accepted = client_b.post(f"{path}/request/accept", headers=headers_b)
        assert accepted.status_code == 200
        assert accepted.json()["message_request_status"] == "accepted"

        reply = client_b.post(
            f"{path}/messages",
            headers=headers_b,
            json={"client_message_id": str(uuid4()), "content": "Now accepted"},
        )
        assert reply.status_code == 201
        history = client_a.get(f"{path}/messages").json()["messages"]
        assert [m["content"] for m in history] == ["Initial request", "Now accepted"]
        assert user_a != user_b


def test_unblock_accepted_conversation_restores_messaging_and_keeps_groups_unaffected(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    with TestClient(app, raise_server_exceptions=False) as client_b:
        auth_b = login(client_b, factory, PHONE_B)
        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        path = f"/api/v1/conversations/{conversation_id}"

        assert (
            client_a.post(
                f"{path}/messages",
                headers=headers_a,
                json={"client_message_id": str(uuid4()), "content": "Hi"},
            ).status_code
            == 201
        )
        assert (
            client_b.post(f"{path}/request/accept", headers=headers_b).status_code
            == 200
        )
        assert (
            client_a.post(f"{path}/request/block", headers=headers_a).status_code == 200
        )

        # Blocked participant cannot unblock; blocker restores 'accepted'.
        assert client_b.post(f"{path}/unblock", headers=headers_b).status_code == 403
        unblocked = client_a.post(f"{path}/unblock", headers=headers_a)
        assert unblocked.status_code == 200
        assert unblocked.json()["message_request_status"] == "accepted"
        assert unblocked.json()["message_request_blocked_by_me"] is False

        assert (
            client_b.post(
                f"{path}/messages",
                headers=headers_b,
                json={"client_message_id": str(uuid4()), "content": "Back online"},
            ).status_code
            == 201
        )

        # Groups are unaffected and return 404 from /unblock.
        asyncio.run(create_contact_and_group_setup(factory, user_a, user_b))
        group = client_a.post(
            "/api/v1/conversations/groups",
            headers=headers_a,
            json={"name": "Test Group", "member_ids": [user_b]},
        )
        assert group.status_code == 201
        group_id = group.json()["id"]
        assert (
            client_a.post(
                f"/api/v1/conversations/{group_id}/unblock", headers=headers_a
            ).status_code
            == 404
        )


async def create_contact_and_group_setup(
    factory: async_sessionmaker, owner_id: int, contact_id: int
) -> None:
    async with factory() as session:
        session.add(Contact(owner_id=owner_id, contact_id=contact_id))
        await session.commit()


def test_clear_direct_conversation_persists_per_user_and_keeps_new_messages(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a, user_b, _, conversation_id = asyncio.run(create_direct(factory))
    with (
        TestClient(app, raise_server_exceptions=False) as client_b,
        TestClient(app, raise_server_exceptions=False) as client_c,
    ):
        auth_b = login(client_b, factory, PHONE_B)
        auth_c = login(client_c, factory, PHONE_C)
        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        headers_c = {"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]}
        path = f"/api/v1/conversations/{conversation_id}"

        m1 = client_a.post(
            f"{path}/messages",
            headers=headers_a,
            json={"client_message_id": str(uuid4()), "content": "Msg one"},
        )
        assert m1.status_code == 201
        assert (
            client_b.post(f"{path}/request/accept", headers=headers_b).status_code
            == 200
        )
        m2 = client_b.post(
            f"{path}/messages",
            headers=headers_b,
            json={"client_message_id": str(uuid4()), "content": "Msg two"},
        )
        m3 = client_b.post(
            f"{path}/messages",
            headers=headers_b,
            json={"client_message_id": str(uuid4()), "content": "Msg three"},
        )
        assert m2.status_code == 201 and m3.status_code == 201

        assert (
            client_a.post(f"{path}/clear", headers={"Origin": ORIGIN}).status_code
            == 403
        )
        assert (
            client_a.post(
                f"{path}/clear",
                headers={
                    "Origin": "https://untrusted.example",
                    "X-CSRF-Token": auth_a["csrf_token"],
                },
            ).status_code
            == 403
        )
        assert client_c.post(f"{path}/clear", headers=headers_c).status_code == 404

        ticket_a = client_a.post("/api/v1/auth/ws-ticket", headers=headers_a).json()[
            "ticket"
        ]
        ticket_b = client_b.post("/api/v1/auth/ws-ticket", headers=headers_b).json()[
            "ticket"
        ]
        with (
            client_a.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_a,
            client_b.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_b,
        ):
            ws_a.send_json({"type": "auth", "ticket": ticket_a})
            ws_b.send_json({"type": "auth", "ticket": ticket_b})
            assert ws_a.receive_json() == {"type": "authenticated"}
            assert ws_b.receive_json() == {"type": "authenticated"}

            cleared = client_a.post(f"{path}/clear", headers=headers_a)
            assert cleared.status_code == 200
            assert cleared.headers["cache-control"] == "no-store"
            assert cleared.json()["latest_message"] is None
            assert cleared.json()["unread_count"] == 0
            assert cleared.json()["cleared_through_message_id"] == m3.json()["id"]

            ws_event = receive_expected_event(
                ws_a,
                "conversation.updated",
                allowed_presence_user_ids={user_b},
            )
            assert ws_event == {
                "type": "conversation.updated",
                "data": {"conversation_id": conversation_id},
            }

            # New incoming message appears for user A while old messages stay hidden.
            m4 = client_b.post(
                f"{path}/messages",
                headers=headers_b,
                json={"client_message_id": str(uuid4()), "content": "After clear"},
            )
            assert m4.status_code == 201
            ws_b_event = receive_expected_event(
                ws_b,
                "message.created",
                allowed_presence_user_ids={user_a},
            )
            assert ws_b_event["data"]["id"] == m4.json()["id"]
            ws_a_event = receive_expected_event(
                ws_a,
                "message.created",
                allowed_presence_user_ids={user_b},
            )
            assert ws_a_event["data"]["id"] == m4.json()["id"]

        # Repeated clear is safe and history/pagination stay bounded by watermark.
        assert [
            m["content"] for m in client_a.get(f"{path}/messages").json()["messages"]
        ] == ["After clear"]
        assert [
            m["content"]
            for m in client_a.get(f"{path}/messages?after_id=0").json()["messages"]
        ] == ["After clear"]
        assert (
            client_a.get(f"{path}/messages?before_id={m4.json()['id']}").json()[
                "messages"
            ]
            == []
        )

        convs_a = {c["id"]: c for c in client_a.get("/api/v1/conversations").json()}
        assert conversation_id in convs_a
        assert convs_a[conversation_id]["latest_message"] == "After clear"
        assert convs_a[conversation_id]["unread_count"] == 1

        # User B retains all 4 original messages and full preview.
        msgs_b = [
            m["content"] for m in client_b.get(f"{path}/messages").json()["messages"]
        ]
        assert msgs_b == ["Msg one", "Msg two", "Msg three", "After clear"]

        # Clear again cleanly, then verify empty state persists and new sends work.
        repeated = client_a.post(f"{path}/clear", headers=headers_a)
        assert repeated.status_code == 200
        assert repeated.json()["latest_message"] is None
        assert repeated.json()["unread_count"] == 0
        repeated_again = client_a.post(f"{path}/clear", headers=headers_a)
        assert repeated_again.status_code == 200
        assert client_a.get(f"{path}/messages").json()["messages"] == []

        m5 = client_a.post(
            f"{path}/messages",
            headers=headers_a,
            json={"client_message_id": str(uuid4()), "content": "Fresh start"},
        )
        assert m5.status_code == 201
        assert [
            m["content"] for m in client_a.get(f"{path}/messages").json()["messages"]
        ] == ["Fresh start"]
        assert user_a != user_b


def test_clear_group_conversation_isolates_per_member_history(
    messages_context,
) -> None:
    client_a, factory, _ = messages_context
    auth_a = login(client_a, factory, PHONE_A)
    user_a = auth_a["user"]["id"]
    with (
        TestClient(app, raise_server_exceptions=False) as client_b,
        TestClient(app, raise_server_exceptions=False) as client_c,
    ):
        auth_b = login(client_b, factory, PHONE_B)
        auth_c = login(client_c, factory, PHONE_C)
        user_b = auth_b["user"]["id"]
        user_c = auth_c["user"]["id"]
        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        headers_c = {"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]}

        asyncio.run(create_contact_and_group_setup(factory, user_a, user_b))
        asyncio.run(create_contact_and_group_setup(factory, user_a, user_c))
        group = client_a.post(
            "/api/v1/conversations/groups",
            headers=headers_a,
            json={"name": "Clear Test Group", "member_ids": [user_b, user_c]},
        )
        assert group.status_code == 201
        group_id = group.json()["id"]
        path = f"/api/v1/conversations/{group_id}"

        assert (
            client_a.post(
                f"{path}/messages",
                headers=headers_a,
                json={"client_message_id": str(uuid4()), "content": "Group one"},
            ).status_code
            == 201
        )
        assert (
            client_c.post(
                f"{path}/messages",
                headers=headers_c,
                json={"client_message_id": str(uuid4()), "content": "Group two"},
            ).status_code
            == 201
        )

        cleared_b = client_b.post(f"{path}/clear", headers=headers_b)
        assert cleared_b.status_code == 200
        assert cleared_b.json()["latest_message"] is None
        assert cleared_b.json()["unread_count"] == 0
        assert client_b.get(f"{path}/messages").json()["messages"] == []

        # A and C still retain full group history and previews.
        assert [
            m["content"] for m in client_a.get(f"{path}/messages").json()["messages"]
        ] == ["Group one", "Group two"]
        assert [
            m["content"] for m in client_c.get(f"{path}/messages").json()["messages"]
        ] == ["Group one", "Group two"]

        # New message from C appears for B cleanly without restoring earlier messages.
        assert (
            client_c.post(
                f"{path}/messages",
                headers=headers_c,
                json={"client_message_id": str(uuid4()), "content": "Group three"},
            ).status_code
            == 201
        )
        assert [
            m["content"] for m in client_b.get(f"{path}/messages").json()["messages"]
        ] == ["Group three"]
        convs_b = {c["id"]: c for c in client_b.get("/api/v1/conversations").json()}
        assert convs_b[group_id]["latest_message"] == "Group three"
        assert convs_b[group_id]["unread_count"] == 1
        assert [
            m["content"] for m in client_a.get(f"{path}/messages").json()["messages"]
        ] == ["Group one", "Group two", "Group three"]
