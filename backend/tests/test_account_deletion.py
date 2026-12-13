import asyncio
import sqlite3
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.websockets import WebSocketDisconnect

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge, Session
from app.features.auth.websocket_tickets import ticket_store
from app.features.conversations.models import Conversation, ConversationMember
from app.features.users.models import User
from app.features.users.service import UserOperationError
from app.main import app

ORIGIN = "http://frontend.test"
JWT_SECRET = "test-jwt-secret-with-at-least-32-bytes"
CSRF_SECRET = "test-csrf-secret-with-at-least-32-bytes"
PHONE_A = "+12025551101"
PHONE_B = "+12025551102"
PHONE_C = "+12025551103"


def make_settings(db_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="testing",
        database_url=f"sqlite+aiosqlite:///{db_path.as_posix()}",
        jwt_secret_key=JWT_SECRET,
        csrf_secret_key=CSRF_SECRET,
        trusted_origins=[ORIGIN],
        auth_cookie_secure=False,
    )


async def setup_schema(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture
def deletion_context(tmp_path: Path):
    db_path = tmp_path / "account_deletion.db"
    settings = make_settings(db_path)
    engine = build_engine(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    asyncio.run(setup_schema(engine))

    async def override_db():
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.message_settings = settings
    app.state.message_session_factory = factory
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, factory, db_path
    finally:
        app.dependency_overrides.clear()
        for name in ("message_session_factory", "message_settings"):
            if hasattr(app.state, name):
                delattr(app.state, name)
        asyncio.run(engine.dispose())


def login(
    client: TestClient,
    factory,
    phone: str,
    display_name: str,
) -> dict:
    async def create_challenge() -> str:
        async with factory() as session:
            challenge = OTPChallenge(
                phone_number=phone, expires_at=utc_now() + timedelta(minutes=5)
            )
            session.add(challenge)
            await session.commit()
            return str(challenge.id)

    verified = client.post(
        "/api/v1/auth/verify-otp",
        headers={"Origin": ORIGIN},
        json={"challenge_id": asyncio.run(create_challenge()), "otp": "123456"},
    )
    assert verified.status_code == 200
    payload = verified.json()
    headers = {"Origin": ORIGIN, "X-CSRF-Token": payload["csrf_token"]}
    patched = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"display_name": display_name, "avatar_url": "/avatars/avatar-01.svg"},
    )
    assert patched.status_code == 200
    return payload


def test_account_deletion_requires_auth_csrf_origin_and_valid_confirmation(
    deletion_context,
) -> None:
    client, factory, _ = deletion_context
    with TestClient(app, raise_server_exceptions=False) as anon:
        assert (
            anon.post(
                "/api/v1/users/me/delete-challenge",
                headers={"Origin": ORIGIN},
            ).status_code
            == 401
        )
        assert (
            anon.request(
                "DELETE",
                "/api/v1/users/me",
                headers={"Origin": ORIGIN},
                json={
                    "confirmation": "DELETE",
                    "challenge_id": str(uuid4()),
                    "otp": "123456",
                },
            ).status_code
            == 401
        )

    auth = login(client, factory, PHONE_A, "Aarav")
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    challenge = client.post("/api/v1/users/me/delete-challenge", headers=headers)
    assert challenge.status_code == 200
    challenge_id = challenge.json()["challenge_id"]

    # CSRF & trusted origin validation enforced.
    assert (
        client.request(
            "DELETE",
            "/api/v1/users/me",
            headers={"Origin": ORIGIN},
            json={
                "confirmation": "DELETE",
                "challenge_id": challenge_id,
                "otp": "123456",
            },
        ).status_code
        == 403
    )
    assert (
        client.request(
            "DELETE",
            "/api/v1/users/me",
            headers={
                "Origin": "https://untrusted.example",
                "X-CSRF-Token": auth["csrf_token"],
            },
            json={
                "confirmation": "DELETE",
                "challenge_id": challenge_id,
                "otp": "123456",
            },
        ).status_code
        == 403
    )

    # Wrong confirmation word rejected.
    bad_word = client.request(
        "DELETE",
        "/api/v1/users/me",
        headers=headers,
        json={"confirmation": "NOPE", "challenge_id": challenge_id, "otp": "123456"},
    )
    assert bad_word.status_code == 422

    # Wrong OTP fails and leaves account usable.
    wrong_otp = client.request(
        "DELETE",
        "/api/v1/users/me",
        headers=headers,
        json={
            "confirmation": "DELETE",
            "challenge_id": challenge_id,
            "otp": "000000",
        },
    )
    assert wrong_otp.status_code == 400
    assert client.get("/api/v1/users/me").status_code == 200


def test_account_deletion_tombstones_sessions_ws_admin_and_history(
    deletion_context,
) -> None:
    client_a, factory, db_path = deletion_context
    with (
        TestClient(app, raise_server_exceptions=False) as client_a_second_session,
        TestClient(app, raise_server_exceptions=False) as client_b,
        TestClient(app, raise_server_exceptions=False) as client_c,
    ):
        auth_a = login(client_a, factory, PHONE_A, "Aarav")
        auth_a2 = login(client_a_second_session, factory, PHONE_A, "Aarav")
        auth_b = login(client_b, factory, PHONE_B, "Riya")
        auth_c = login(client_c, factory, PHONE_C, "Aditya")
        user_a = auth_a["user"]["id"]
        user_b = auth_b["user"]["id"]
        user_c = auth_c["user"]["id"]

        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        assert (
            client_a.post(
                "/api/v1/contacts",
                headers=headers_a,
                json={"contact_user_id": user_b},
            ).status_code
            == 200
        )
        assert (
            client_a.post(
                "/api/v1/contacts",
                headers=headers_a,
                json={"contact_user_id": user_c},
            ).status_code
            == 200
        )
        assert (
            client_b.post(
                "/api/v1/contacts",
                headers=headers_b,
                json={"contact_user_id": user_a},
            ).status_code
            == 200
        )

        direct = client_a.post(
            "/api/v1/conversations/direct",
            headers=headers_a,
            json={"participant_user_id": user_b},
        )
        assert direct.status_code in {200, 201}
        direct_id = direct.json()["id"]
        assert (
            client_a.post(
                f"/api/v1/conversations/{direct_id}/messages",
                headers=headers_a,
                json={"client_message_id": str(uuid4()), "content": "Before delete"},
            ).status_code
            == 201
        )

        # User A is sole admin of group with User B then User C.
        group = client_a.post(
            "/api/v1/conversations/groups",
            headers=headers_a,
            json={"name": "Weekend Plans", "member_ids": [user_b, user_c]},
        )
        assert group.status_code == 201
        group_id = group.json()["id"]
        assert (
            client_a.post(
                f"/api/v1/conversations/{group_id}/messages",
                headers=headers_a,
                json={"client_message_id": str(uuid4()), "content": "Group msg"},
            ).status_code
            == 201
        )

        # Issue an unused ticket + maintain active WS connections for A and B.
        unused_ticket = client_a.post(
            "/api/v1/auth/ws-ticket", headers=headers_a
        ).json()["ticket"]
        ws_ticket_a = client_a.post("/api/v1/auth/ws-ticket", headers=headers_a).json()[
            "ticket"
        ]
        ws_ticket_b = client_b.post("/api/v1/auth/ws-ticket", headers=headers_b).json()[
            "ticket"
        ]

        challenge = client_a.post(
            "/api/v1/users/me/delete-challenge", headers=headers_a
        )
        assert challenge.status_code == 200
        challenge_id = challenge.json()["challenge_id"]

        with (
            client_a.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_a,
            client_b.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_b,
        ):
            ws_a.send_json({"type": "auth", "ticket": ws_ticket_a})
            ws_b.send_json({"type": "auth", "ticket": ws_ticket_b})
            assert ws_a.receive_json() == {"type": "authenticated"}
            assert ws_b.receive_json() == {"type": "authenticated"}

            deleted = client_a.request(
                "DELETE",
                "/api/v1/users/me",
                headers=headers_a,
                json={
                    "confirmation": "DELETE",
                    "challenge_id": challenge_id,
                    "otp": "123456",
                },
            )
            assert deleted.status_code == 204
            assert deleted.headers["cache-control"] == "no-store"

            # Deleted user's WebSocket closes with 4401.
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    ws_a.receive_json()
            assert closed.value.code == 4401

        # Unused WS ticket issued prior to deletion is invalidated.
        assert asyncio.run(ticket_store.consume(unused_ticket)) is None

        # All sessions for deleted user are rejected immediately.
        assert client_a.get("/api/v1/users/me").status_code == 401
        assert client_a_second_session.get("/api/v1/users/me").status_code == 401

        # Deleted user cannot be found by old phone number, nor can contacts list them.
        assert (
            client_b.get(
                f"/api/v1/users/search?phone_number={PHONE_A.replace('+', '%2B')}"
            ).status_code
            == 404
        )
        assert client_b.get("/api/v1/contacts").json() == []

        # User B retains shared direct & group histories labeled Deleted account.
        direct_msgs = client_b.get(
            f"/api/v1/conversations/{direct_id}/messages"
        ).json()["messages"]
        assert [m["content"] for m in direct_msgs] == ["Before delete"]
        assert direct_msgs[0]["sender_name"] == "Deleted account"
        assert direct_msgs[0]["sender_avatar_url"] is None

        # Direct messaging a tombstone fails cleanly.
        assert (
            client_b.post(
                f"/api/v1/conversations/{direct_id}/messages",
                headers=headers_b,
                json={"client_message_id": str(uuid4()), "content": "Hello?"},
            ).status_code
            == 409
        )

        # Group remains usable: A left, earliest active member was promoted to admin.
        group_detail = client_b.get(f"/api/v1/conversations/{group_id}").json()
        assert group_detail["member_count"] == 2
        roles = {p["id"]: p["role"] for p in group_detail["participants"]}
        assert user_a not in roles
        assert "admin" in roles.values()
        group_msgs = client_b.get(f"/api/v1/conversations/{group_id}/messages").json()[
            "messages"
        ]
        assert [m["content"] for m in group_msgs] == ["Group msg"]
        assert group_msgs[0]["sender_name"] == "Deleted account"

        # Foreign-key integrity check passes on SQLite.
        conn = sqlite3.connect(db_path)
        try:
            assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            row = conn.execute(
                "SELECT phone_number, display_name, avatar_url, deleted_at "
                "FROM users WHERE id = ?",
                (user_a,),
            ).fetchone()
            assert row[0] == f"del:{user_a}"
            assert row[1] == "Deleted account"
            assert row[2] is None
            assert row[3] is not None
        finally:
            conn.close()

        # Re-registering the released phone creates a brand-new isolated account.
        assert auth_a2["user"]["id"] == user_a
        re_auth = login(client_a, factory, PHONE_A, "Fresh Aarav")
        assert re_auth["user"]["id"] != user_a
        assert client_a.get("/api/v1/conversations").json() == []


def test_account_deletion_rolls_back_atomically_on_failure(
    deletion_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory, _ = deletion_context
    auth = login(client, factory, PHONE_A, "Aarav")
    user_a = auth["user"]["id"]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    challenge_id = client.post(
        "/api/v1/users/me/delete-challenge", headers=headers
    ).json()["challenge_id"]

    async def fail_during_delete(*args, **kwargs):
        raise UserOperationError(500, "Simulated failure")

    monkeypatch.setattr("app.features.users.router.delete_account", fail_during_delete)
    failed = client.request(
        "DELETE",
        "/api/v1/users/me",
        headers=headers,
        json={
            "confirmation": "DELETE",
            "challenge_id": challenge_id,
            "otp": "123456",
        },
    )
    assert failed.status_code == 500
    assert failed.headers["cache-control"] == "no-store"

    # Verify session and user profile remain intact in SQLite.
    assert client.get("/api/v1/users/me").status_code == 200

    async def verify_intact() -> None:
        async with factory() as session:
            user = await session.get(User, user_a)
            assert user is not None
            assert user.deleted_at is None
            assert user.phone_number == PHONE_A
            sessions = (
                await session.scalars(select(Session).where(Session.user_id == user_a))
            ).all()
            assert sessions and all(s.revoked_at is None for s in sessions)
            groups = (
                await session.scalars(
                    select(ConversationMember).where(
                        ConversationMember.user_id == user_a
                    )
                )
            ).all()
            assert groups == []
            convs = (await session.scalars(select(Conversation))).all()
            assert convs == []

    asyncio.run(verify_intact())
