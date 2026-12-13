import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge
from app.features.contacts.models import Contact
from app.features.conversations.models import Conversation, ConversationMember
from app.features.messages.models import Message, MessageReceipt
from app.main import app

ORIGIN = "http://localhost:3000"
PHONE_A = "+12025554101"
PHONE_B = "+12025554102"
PHONE_C = "+12025554103"
PHONE_D = "+12025554104"
PHONE_E = "+12025554105"


@pytest.fixture
def read_all_context(tmp_path):
    engine = build_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'read_all.db').as_posix()}"
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        jwt_secret_key="test-read-all-jwt-key-at-least-32-bytes",
        csrf_secret_key="test-read-all-csrf-key-at-least-32-bytes",
        mock_otp="123456",
        trusted_origins=[ORIGIN],
    )

    async def init_db() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def override_db():
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    asyncio.run(init_db())
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.message_session_factory = factory
    app.state.message_settings = settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, factory, settings
    finally:
        app.dependency_overrides.clear()
        for attr in ("message_session_factory", "message_settings"):
            if hasattr(app.state, attr):
                delattr(app.state, attr)
        asyncio.run(engine.dispose())


def login(client: TestClient, factory, phone: str, display_name: str) -> dict:
    async def make_challenge() -> str:
        async with factory() as session:
            ch = OTPChallenge(
                phone_number=phone, expires_at=utc_now() + timedelta(minutes=5)
            )
            session.add(ch)
            await session.commit()
            return str(ch.id)

    res = client.post(
        "/api/v1/auth/verify-otp",
        headers={"Origin": ORIGIN},
        json={"challenge_id": asyncio.run(make_challenge()), "otp": "123456"},
    )
    assert res.status_code == 200
    payload = res.json()
    assert (
        client.patch(
            "/api/v1/users/me",
            headers={"Origin": ORIGIN, "X-CSRF-Token": payload["csrf_token"]},
            json={"display_name": display_name},
        ).status_code
        == 200
    )
    return payload


def receive_expected_event(
    websocket,
    expected_type: str,
    *,
    allowed_presence_user_ids: set[int] | None = None,
    max_events: int = 8,
) -> dict:
    allowed = allowed_presence_user_ids or set()
    for _ in range(max_events):
        event = websocket.receive_json()
        if event.get("type") == expected_type:
            return event
        if (
            event.get("type") == "presence.updated"
            and event.get("data", {}).get("user_id") in allowed
        ):
            continue
        raise AssertionError(f"Unexpected WS event before {expected_type}: {event!r}")
    raise AssertionError(f"Missing WS event {expected_type}")


def test_read_all_auth_and_csrf_enforced(read_all_context) -> None:
    client, factory, _ = read_all_context
    assert (
        client.post(
            "/api/v1/conversations/read-all", headers={"Origin": ORIGIN}
        ).status_code
        == 401
    )
    auth = login(client, factory, PHONE_A, "Aarav")
    assert (
        client.post(
            "/api/v1/conversations/read-all", headers={"Origin": ORIGIN}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/conversations/read-all",
            headers={"Origin": "https://evil.test", "X-CSRF-Token": auth["csrf_token"]},
        ).status_code
        == 403
    )


def test_read_all_marks_direct_and_group_preserves_requests_and_syncs_ws(
    read_all_context,
) -> None:
    client, factory, settings = read_all_context
    cookie_name = settings.auth_cookie_name

    # Login five users and collect session cookies
    auth_a = login(client, factory, PHONE_A, "Aarav")
    cookie_a = client.cookies[cookie_name]
    client.cookies.clear()

    auth_b = login(client, factory, PHONE_B, "Riya")
    cookie_b = client.cookies[cookie_name]
    client.cookies.clear()

    auth_c = login(client, factory, PHONE_C, "Kabir")
    client.cookies.clear()

    auth_d = login(client, factory, PHONE_D, "Arjun")
    client.cookies.clear()

    auth_e = login(client, factory, PHONE_E, "Meera")
    client.cookies.clear()

    user_a = auth_a["user"]["id"]
    user_b = auth_b["user"]["id"]
    user_c = auth_c["user"]["id"]
    user_d = auth_d["user"]["id"]
    user_e = auth_e["user"]["id"]

    async def seed_chats() -> dict[str, int]:
        base = utc_now() - timedelta(minutes=60)
        async with factory() as session:
            session.add_all(
                [
                    Contact(owner_id=user_a, contact_id=user_b),
                    Contact(owner_id=user_b, contact_id=user_a),
                    Contact(owner_id=user_a, contact_id=user_c),
                    Contact(owner_id=user_c, contact_id=user_a),
                ]
            )
            direct_ab = Conversation(
                type="direct",
                direct_key=f"{min(user_a, user_b)}:{max(user_a, user_b)}",
                created_by_id=user_a,
                message_request_status="accepted",
                message_requester_id=user_a,
                message_request_accepted_at=base,
            )
            direct_ac = Conversation(
                type="direct",
                direct_key=f"{min(user_a, user_c)}:{max(user_a, user_c)}",
                created_by_id=user_a,
                message_request_status="accepted",
                message_requester_id=user_a,
                message_request_accepted_at=base,
            )
            # Incoming pending request from D -> A (must NOT be marked read!)
            pending_da = Conversation(
                type="direct",
                direct_key=f"{min(user_a, user_d)}:{max(user_a, user_d)}",
                created_by_id=user_d,
                message_request_status="pending",
                message_requester_id=user_d,
            )
            # Blocked incoming conversation E -> A (must stay blocked/unread)
            blocked_ea = Conversation(
                type="direct",
                direct_key=f"{min(user_a, user_e)}:{max(user_a, user_e)}",
                created_by_id=user_e,
                message_request_status="blocked",
                message_requester_id=user_e,
                message_request_blocked_by_id=user_a,
            )
            group_chat = Conversation(
                type="group",
                name="Team",
                created_by_id=user_b,
            )
            rejoined_group = Conversation(
                type="group",
                name="Rejoined",
                created_by_id=user_b,
            )
            session.add_all(
                [
                    direct_ab,
                    direct_ac,
                    pending_da,
                    blocked_ea,
                    group_chat,
                    rejoined_group,
                ]
            )
            await session.flush()

            session.add_all(
                [
                    ConversationMember(
                        conversation_id=direct_ab.id, user_id=user_a, role="member"
                    ),
                    ConversationMember(
                        conversation_id=direct_ab.id, user_id=user_b, role="member"
                    ),
                    ConversationMember(
                        conversation_id=direct_ac.id, user_id=user_a, role="member"
                    ),
                    ConversationMember(
                        conversation_id=direct_ac.id, user_id=user_c, role="member"
                    ),
                    ConversationMember(
                        conversation_id=pending_da.id, user_id=user_d, role="member"
                    ),
                    ConversationMember(
                        conversation_id=pending_da.id, user_id=user_a, role="member"
                    ),
                    ConversationMember(
                        conversation_id=blocked_ea.id, user_id=user_e, role="member"
                    ),
                    ConversationMember(
                        conversation_id=blocked_ea.id, user_id=user_a, role="member"
                    ),
                    ConversationMember(
                        conversation_id=group_chat.id,
                        user_id=user_b,
                        role="admin",
                        joined_at=base,
                    ),
                    ConversationMember(
                        conversation_id=group_chat.id,
                        user_id=user_a,
                        role="member",
                        joined_at=base,
                    ),
                    ConversationMember(
                        conversation_id=group_chat.id,
                        user_id=user_c,
                        role="member",
                        joined_at=base,
                    ),
                    ConversationMember(
                        conversation_id=rejoined_group.id,
                        user_id=user_b,
                        role="admin",
                        joined_at=base,
                    ),
                    # User A rejoined 5 minutes ago -> older pre_join msg is excluded!
                    ConversationMember(
                        conversation_id=rejoined_group.id,
                        user_id=user_a,
                        role="member",
                        joined_at=base + timedelta(minutes=40),
                    ),
                ]
            )

            # Pre-read message in direct_ab (keep original read_at)
            existing_read_time = base + timedelta(minutes=1)
            msg_ab_old = Message(
                conversation_id=direct_ab.id,
                sender_id=user_b,
                client_message_id=uuid4(),
                content="Old already read",
                created_at=base + timedelta(minutes=1),
            )
            msg_ab_new = Message(
                conversation_id=direct_ab.id,
                sender_id=user_b,
                client_message_id=uuid4(),
                content="Unread from B",
                created_at=base + timedelta(minutes=10),
            )
            # Outgoing from A to B (unread by B -> B's count stays untouched)
            msg_ab_from_a = Message(
                conversation_id=direct_ab.id,
                sender_id=user_a,
                client_message_id=uuid4(),
                content="Unread by B",
                created_at=base + timedelta(minutes=11),
            )
            msg_ac_new = Message(
                conversation_id=direct_ac.id,
                sender_id=user_c,
                client_message_id=uuid4(),
                content="Unread from C",
                created_at=base + timedelta(minutes=12),
            )
            msg_pending = Message(
                conversation_id=pending_da.id,
                sender_id=user_d,
                client_message_id=uuid4(),
                content="Pending request msg",
                created_at=base + timedelta(minutes=13),
            )
            msg_blocked = Message(
                conversation_id=blocked_ea.id,
                sender_id=user_e,
                client_message_id=uuid4(),
                content="Blocked msg",
                created_at=base + timedelta(minutes=14),
            )
            msg_group = Message(
                conversation_id=group_chat.id,
                sender_id=user_b,
                client_message_id=uuid4(),
                content="Group unread",
                created_at=base + timedelta(minutes=15),
            )
            msg_rejoin_before = Message(
                conversation_id=rejoined_group.id,
                sender_id=user_b,
                client_message_id=uuid4(),
                content="Before A joined",
                created_at=base + timedelta(minutes=20),
            )
            msg_rejoin_after = Message(
                conversation_id=rejoined_group.id,
                sender_id=user_b,
                client_message_id=uuid4(),
                content="After A joined",
                created_at=base + timedelta(minutes=45),
            )
            session.add_all(
                [
                    msg_ab_old,
                    msg_ab_new,
                    msg_ab_from_a,
                    msg_ac_new,
                    msg_pending,
                    msg_blocked,
                    msg_group,
                    msg_rejoin_before,
                    msg_rejoin_after,
                ]
            )
            await session.flush()

            session.add_all(
                [
                    MessageReceipt(
                        message_id=msg_ab_old.id,
                        user_id=user_a,
                        delivered_at=existing_read_time,
                        read_at=existing_read_time,
                    ),
                    MessageReceipt(message_id=msg_ab_new.id, user_id=user_a),
                    MessageReceipt(message_id=msg_ab_from_a.id, user_id=user_b),
                    MessageReceipt(message_id=msg_ac_new.id, user_id=user_a),
                    MessageReceipt(message_id=msg_pending.id, user_id=user_a),
                    MessageReceipt(message_id=msg_blocked.id, user_id=user_a),
                    MessageReceipt(message_id=msg_group.id, user_id=user_a),
                    MessageReceipt(message_id=msg_group.id, user_id=user_c),
                    MessageReceipt(message_id=msg_rejoin_before.id, user_id=user_a),
                    MessageReceipt(message_id=msg_rejoin_after.id, user_id=user_a),
                ]
            )
            await session.commit()
            return {
                "ab": direct_ab.id,
                "ac": direct_ac.id,
                "da": pending_da.id,
                "ea": blocked_ea.id,
                "grp": group_chat.id,
                "rejoin": rejoined_group.id,
                "msg_ab_old": msg_ab_old.id,
                "msg_ab_new": msg_ab_new.id,
                "msg_rejoin_before": msg_rejoin_before.id,
                "msg_blocked": msg_blocked.id,
                "existing_read_ts": int(existing_read_time.timestamp()),
            }

    ids = asyncio.run(seed_chats())

    # Open WS as User B (sender in AB and Group) to verify receipt.updated broadcast
    client.cookies.set(cookie_name, cookie_b)
    ticket_b = client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
    ).json()["ticket"]

    with client.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_b:
        ws_b.send_json({"type": "auth", "ticket": ticket_b})
        assert ws_b.receive_json()["type"] == "authenticated"

        # Now call Read All as User A
        client.cookies.clear()
        client.cookies.set(cookie_name, cookie_a)
        res = client.post(
            "/api/v1/conversations/read-all",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
        )
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"
        body = res.json()
        assert set(body["marked_conversation_ids"]) == {
            ids["ab"],
            ids["ac"],
            ids["grp"],
            ids["rejoin"],
        }
        assert body["updated_receipt_count"] == 4
        assert body["excluded_unread_count"] == 1
        assert body["read_at"] is not None

        # User B receives receipt.updated events for AB, Group, and Rejoined Group
        received_msgs = set()
        for _ in range(3):
            ev = receive_expected_event(
                ws_b, "receipt.updated", allowed_presence_user_ids={user_a}
            )
            assert ev["data"]["user_id"] == user_a
            assert ev["data"]["read_at"] is not None
            received_msgs.add(ev["data"]["message_id"])
        assert ids["msg_ab_new"] in received_msgs
        assert ids["msg_rejoin_before"] not in received_msgs

    # Verify User A's conversations list persisted across fresh requests / re-login
    client.cookies.clear()
    relogin_a = login(client, factory, PHONE_A, "Aarav")
    convs_a = {c["id"]: c for c in client.get("/api/v1/conversations").json()}
    assert convs_a[ids["ab"]]["unread_count"] == 0
    assert convs_a[ids["ac"]]["unread_count"] == 0
    assert convs_a[ids["grp"]]["unread_count"] == 0
    assert convs_a[ids["rejoin"]]["unread_count"] == 0
    assert convs_a[ids["da"]]["unread_count"] == 1
    assert convs_a[ids["da"]]["message_request_status"] == "pending"
    assert convs_a[ids["ea"]]["message_request_status"] == "blocked"

    # Verify DB: pre-existing read_at preserved, pre-join & blocked untouched
    async def check_db() -> None:
        async with factory() as session:
            old_r = await session.scalar(
                select(MessageReceipt).where(
                    MessageReceipt.message_id == ids["msg_ab_old"],
                    MessageReceipt.user_id == user_a,
                )
            )
            assert int(old_r.read_at.timestamp()) == ids["existing_read_ts"]
            prejoin_r = await session.scalar(
                select(MessageReceipt).where(
                    MessageReceipt.message_id == ids["msg_rejoin_before"],
                    MessageReceipt.user_id == user_a,
                )
            )
            assert prejoin_r.read_at is None
            blocked_r = await session.scalar(
                select(MessageReceipt).where(
                    MessageReceipt.message_id == ids["msg_blocked"],
                    MessageReceipt.user_id == user_a,
                )
            )
            assert blocked_r.read_at is None

    asyncio.run(check_db())

    # Repeated Read All is safe and idempotent
    repeat_res = client.post(
        "/api/v1/conversations/read-all",
        headers={"Origin": ORIGIN, "X-CSRF-Token": relogin_a["csrf_token"]},
    )
    assert repeat_res.status_code == 200
    assert repeat_res.json()["marked_conversation_ids"] == []
    assert repeat_res.json()["updated_receipt_count"] == 0
    assert repeat_res.json()["excluded_unread_count"] == 1

    # Other participants' unread counts are untouched (B and C still have 1 unread)
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_b)
    convs_b = {c["id"]: c for c in client.get("/api/v1/conversations").json()}
    assert convs_b[ids["ab"]]["unread_count"] == 1

    # New message arriving AFTER Read All stays unread for User A
    send_res = client.post(
        f"/api/v1/conversations/{ids['ab']}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "Brand new after read-all"},
    )
    assert send_res.status_code == 201

    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_a)
    convs_a_after = {c["id"]: c for c in client.get("/api/v1/conversations").json()}
    assert convs_a_after[ids["ab"]]["unread_count"] == 1


def test_read_all_respects_cleared_conversation_watermark(read_all_context) -> None:
    client, factory, settings = read_all_context
    cookie_name = settings.auth_cookie_name
    auth_a = login(client, factory, PHONE_A, "Aarav")
    cookie_a = client.cookies[cookie_name]
    client.cookies.clear()
    auth_b = login(client, factory, PHONE_B, "Riya")
    cookie_b = client.cookies[cookie_name]
    client.cookies.clear()

    user_a = auth_a["user"]["id"]
    user_b = auth_b["user"]["id"]

    async def seed() -> tuple[int, int]:
        async with factory() as session:
            session.add_all(
                [
                    Contact(owner_id=user_a, contact_id=user_b),
                    Contact(owner_id=user_b, contact_id=user_a),
                ]
            )
            conv = Conversation(
                type="direct",
                direct_key=f"{min(user_a, user_b)}:{max(user_a, user_b)}",
                created_by_id=user_a,
                message_request_status="accepted",
                message_requester_id=user_a,
                message_request_accepted_at=utc_now(),
            )
            session.add(conv)
            await session.flush()
            msg = Message(
                conversation_id=conv.id,
                sender_id=user_b,
                client_message_id=uuid4(),
                content="Cleared before read all",
            )
            session.add(msg)
            await session.flush()
            session.add_all(
                [
                    ConversationMember(
                        conversation_id=conv.id,
                        user_id=user_a,
                        role="member",
                        cleared_through_message_id=msg.id,
                    ),
                    ConversationMember(
                        conversation_id=conv.id,
                        user_id=user_b,
                        role="member",
                    ),
                ]
            )
            session.add(MessageReceipt(message_id=msg.id, user_id=user_a))
            await session.commit()
            return conv.id, msg.id

    conv_id, cleared_msg_id = asyncio.run(seed())
    client.cookies.set(cookie_name, cookie_a)
    res = client.post(
        "/api/v1/conversations/read-all",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
    )
    assert res.status_code == 200
    assert res.json()["marked_conversation_ids"] == []
    assert res.json()["updated_receipt_count"] == 0

    async def check_cleared_receipt() -> None:
        async with factory() as session:
            r = await session.scalar(
                select(MessageReceipt).where(
                    MessageReceipt.message_id == cleared_msg_id,
                    MessageReceipt.user_id == user_a,
                )
            )
            assert r.read_at is None

    asyncio.run(check_cleared_receipt())

    # Send a new message post-clear -> Read All DOES mark the post-clear message read
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_b)
    client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]},
        json={"client_message_id": str(uuid4()), "content": "Visible post-clear"},
    )
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_a)
    res2 = client.post(
        "/api/v1/conversations/read-all",
        headers={"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]},
    )
    assert res2.status_code == 200
    assert res2.json()["marked_conversation_ids"] == [conv_id]
    assert res2.json()["updated_receipt_count"] == 1
