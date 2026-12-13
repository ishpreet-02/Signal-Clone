import asyncio
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from alembic import command
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge, Session
from app.features.contacts.models import Contact
from app.features.conversations.models import Conversation
from app.features.messages.models import Message, MessageReceipt
from app.features.users.models import User
from app.main import app
from app.seed import (
    CONTACT_PAIRS,
    DEMO_USERS,
    DIRECT_CONVERSATIONS,
    GROUP_CONVERSATIONS,
    MESSAGES,
    SeedConflictError,
    SeedMigrationError,
    seed_database,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
ORIGIN = "http://localhost:3000"


def _alembic_config(db_path: Path) -> Config:
    cfg = Config((BACKEND_DIR / "alembic.ini").as_posix())
    cfg.set_main_option("script_location", (BACKEND_DIR / "alembic").as_posix())
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture
def migrated_seed_db(tmp_path: Path) -> Iterator[tuple[Path, async_sessionmaker]]:
    db_path = tmp_path / "seed_test.db"
    command.upgrade(_alembic_config(db_path), "head")
    engine = build_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield db_path, factory
    finally:
        asyncio.run(engine.dispose())


def test_seed_requires_migrated_schema(tmp_path: Path) -> None:
    empty_db = tmp_path / "empty.db"
    engine = build_engine(f"sqlite+aiosqlite:///{empty_db.as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        with pytest.raises(SeedMigrationError, match="alembic upgrade head"):
            asyncio.run(seed_database(factory))
    finally:
        asyncio.run(engine.dispose())


def test_seed_populates_demo_data_and_is_idempotent(migrated_seed_db) -> None:
    db_path, factory = migrated_seed_db
    anchor = datetime(2026, 12, 13, 12, 0, 0)

    first = asyncio.run(seed_database(factory, now=anchor))
    assert first.users.inserted == len(DEMO_USERS)
    assert first.users.reused == 0
    assert first.contacts.inserted == len(CONTACT_PAIRS)
    assert first.direct_conversations.inserted == len(DIRECT_CONVERSATIONS)
    assert first.group_conversations.inserted == len(GROUP_CONVERSATIONS)
    assert first.messages.inserted == len(MESSAGES)
    assert first.receipts.inserted > 0

    second = asyncio.run(seed_database(factory, now=datetime(2026, 12, 13, 14, 0, 0)))
    assert second.users.inserted == 0
    assert second.users.reused == len(DEMO_USERS)
    assert second.contacts.inserted == 0
    assert second.contacts.reused == len(CONTACT_PAIRS)
    assert second.direct_conversations.inserted == 0
    assert second.direct_conversations.reused == len(DIRECT_CONVERSATIONS)
    assert second.group_conversations.inserted == 0
    assert second.group_conversations.reused == len(GROUP_CONVERSATIONS)
    assert second.memberships.inserted == 0
    assert second.messages.inserted == 0
    assert second.messages.reused == len(MESSAGES)
    assert second.receipts.inserted == 0
    assert second.receipts.reused == first.receipts.inserted

    async def verify_db_state() -> None:
        async with factory() as session:
            assert await session.scalar(select(func.count(User.id))) == len(DEMO_USERS)
            assert await session.scalar(select(func.count(Contact.id))) == len(
                CONTACT_PAIRS
            )
            assert await session.scalar(select(func.count(Session.id))) == 0
            assert await session.scalar(select(func.count(OTPChallenge.id))) == 0
            assert await session.scalar(select(func.count(Message.id))) == len(MESSAGES)

            invalid_self_contacts = await session.scalar(
                select(func.count(Contact.id)).where(
                    Contact.owner_id == Contact.contact_id
                )
            )
            assert invalid_self_contacts == 0

            # Sender never receives their own receipt; read_at >= delivered_at.
            self_receipts = await session.scalar(
                select(func.count(MessageReceipt.id))
                .join(Message, Message.id == MessageReceipt.message_id)
                .where(MessageReceipt.user_id == Message.sender_id)
            )
            assert self_receipts == 0

            invalid_receipt_order = await session.scalar(
                select(func.count(MessageReceipt.id)).where(
                    MessageReceipt.read_at.is_not(None),
                    (
                        MessageReceipt.delivered_at.is_(None)
                        | (MessageReceipt.read_at < MessageReceipt.delivered_at)
                    ),
                )
            )
            assert invalid_receipt_order == 0

            # Pending/blocked direct chats never get marked read during seeding.
            bad_request_reads = await session.scalar(
                select(func.count(MessageReceipt.id))
                .join(Message, Message.id == MessageReceipt.message_id)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.type == "direct",
                    Conversation.message_request_status.in_(("pending", "blocked")),
                    MessageReceipt.read_at.is_not(None),
                )
            )
            assert bad_request_reads == 0

            # Seeded message timestamps remain anchored to initial run.
            earliest = await session.scalar(select(func.min(Message.created_at)))
            latest = await session.scalar(select(func.max(Message.created_at)))
            assert earliest < anchor
            assert latest < anchor

    asyncio.run(verify_db_state())

    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_seed_preserves_existing_unrelated_records(migrated_seed_db) -> None:
    _, factory = migrated_seed_db

    async def insert_existing() -> int:
        async with factory() as session:
            user = User(
                phone_number="+15559990001",
                display_name="Existing User",
                avatar_url="/avatars/avatar-08.svg",
            )
            session.add(user)
            await session.commit()
            return user.id

    existing_id = asyncio.run(insert_existing())
    summary = asyncio.run(seed_database(factory))
    assert summary.users.inserted == len(DEMO_USERS)

    async def verify_preserved() -> None:
        async with factory() as session:
            user = await session.get(User, existing_id)
            assert user is not None
            assert user.display_name == "Existing User"
            assert await session.scalar(select(func.count(User.id))) == (
                len(DEMO_USERS) + 1
            )

    asyncio.run(verify_preserved())


def test_seed_fails_safely_on_profile_conflict(migrated_seed_db) -> None:
    _, factory = migrated_seed_db

    async def insert_conflict() -> None:
        async with factory() as session:
            session.add(
                User(
                    phone_number="+12025550101",
                    display_name="Custom Real User",
                    avatar_url="/avatars/avatar-04.svg",
                )
            )
            await session.commit()

    asyncio.run(insert_conflict())
    with pytest.raises(SeedConflictError, match="conflicts with demo account"):
        asyncio.run(seed_database(factory))

    async def verify_no_partial_seed() -> None:
        async with factory() as session:
            assert await session.scalar(select(func.count(User.id))) == 1
            assert await session.scalar(select(func.count(Conversation.id))) == 0
            assert await session.scalar(select(func.count(Message.id))) == 0

    asyncio.run(verify_no_partial_seed())


def test_seed_completes_and_reuses_incomplete_demo_account(migrated_seed_db) -> None:
    db_path, factory = migrated_seed_db
    base = datetime(2026, 12, 13, 12, 0, 0)

    async def insert_incomplete_aditya() -> tuple[int, datetime]:
        async with factory() as session:
            unrelated = User(
                phone_number="+15559990002",
                display_name="Other Test User",
                avatar_url="/avatars/avatar-07.svg",
            )
            incomplete = User(
                phone_number="+12025550103",
                display_name=None,
                avatar_url=None,
                created_at=base - timedelta(hours=3),
                updated_at=base - timedelta(hours=3),
            )
            session.add_all([unrelated, incomplete])
            await session.flush()
            session.add(
                OTPChallenge(
                    phone_number="+12025550103",
                    expires_at=utc_now() + timedelta(minutes=5),
                    consumed_at=utc_now(),
                )
            )
            session.add(
                Session(
                    user_id=incomplete.id,
                    expires_at=utc_now() + timedelta(days=1),
                )
            )
            await session.commit()
            return incomplete.id, incomplete.created_at

    existing_id, original_created_at = asyncio.run(insert_incomplete_aditya())
    first = asyncio.run(seed_database(factory, now=base))
    assert first.users.inserted == len(DEMO_USERS) - 1
    assert first.users.reused == 1
    assert first.contacts.inserted == len(CONTACT_PAIRS)
    assert first.direct_conversations.inserted == len(DIRECT_CONVERSATIONS)
    assert first.group_conversations.inserted == len(GROUP_CONVERSATIONS)
    assert first.messages.inserted == len(MESSAGES)

    second = asyncio.run(seed_database(factory, now=base + timedelta(hours=1)))
    assert second.users.inserted == 0
    assert second.users.reused == len(DEMO_USERS)
    assert second.messages.inserted == 0
    assert second.messages.reused == len(MESSAGES)

    async def verify_reused_user() -> None:
        async with factory() as session:
            aditya = await session.scalar(
                select(User).where(User.phone_number == "+12025550103")
            )
            assert aditya is not None
            assert aditya.id == existing_id
            assert aditya.display_name == "Aditya Singh"
            assert aditya.avatar_url == "/avatars/avatar-03.webp"
            assert aditya.created_at == original_created_at
            assert await session.scalar(select(func.count(Session.id))) == 1
            assert await session.scalar(select(func.count(OTPChallenge.id))) == 1
            assert await session.scalar(select(func.count(User.id))) == (
                len(DEMO_USERS) + 1
            )

    asyncio.run(verify_reused_user())

    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_seed_rejects_incomplete_demo_account_with_existing_contacts(
    migrated_seed_db,
) -> None:
    _, factory = migrated_seed_db

    async def insert_conflicting_incomplete() -> None:
        async with factory() as session:
            other = User(
                phone_number="+15559990003",
                display_name="Real Contact",
                avatar_url="/avatars/avatar-08.svg",
            )
            incomplete = User(
                phone_number="+12025550103",
                display_name=None,
                avatar_url=None,
            )
            session.add_all([other, incomplete])
            await session.flush()
            session.add(Contact(owner_id=incomplete.id, contact_id=other.id))
            await session.commit()

    asyncio.run(insert_conflicting_incomplete())
    with pytest.raises(SeedConflictError, match="existing contact or conversation"):
        asyncio.run(seed_database(factory))

    async def verify_rolled_back() -> None:
        async with factory() as session:
            aditya = await session.scalar(
                select(User).where(User.phone_number == "+12025550103")
            )
            assert aditya is not None
            assert aditya.display_name is None
            assert await session.scalar(select(func.count(User.id))) == 2
            assert await session.scalar(select(func.count(Message.id))) == 0

    asyncio.run(verify_rolled_back())


def test_seed_upgrades_legacy_svg_demo_avatars_in_place(migrated_seed_db) -> None:
    _, factory = migrated_seed_db

    async def insert_legacy_demo_user() -> int:
        async with factory() as session:
            user = User(
                phone_number="+12025550101",
                display_name="Aarav Sharma",
                avatar_url="/avatars/avatar-01.svg",
            )
            session.add(user)
            await session.commit()
            return user.id

    user_id = asyncio.run(insert_legacy_demo_user())
    result = asyncio.run(seed_database(factory))
    assert result.users.reused == 1
    assert result.users.inserted == len(DEMO_USERS) - 1

    async def verify() -> None:
        async with factory() as session:
            aarav = await session.get(User, user_id)
            assert aarav is not None
            assert aarav.avatar_url == "/avatars/avatar-01.webp"

    asyncio.run(verify())


def test_seeded_demo_accounts_login_and_view_conversations(migrated_seed_db) -> None:
    _, factory = migrated_seed_db
    asyncio.run(seed_database(factory))

    settings = Settings(
        _env_file=None,
        jwt_secret_key="test-only-jwt-key-with-at-least-32-bytes",
        csrf_secret_key="test-only-csrf-key-with-at-least-32-bytes",
        mock_otp="123456",
    )

    async def database():
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app, raise_server_exceptions=False) as client:

            def login_as(phone: str) -> None:
                req = client.post(
                    "/api/v1/auth/request-otp",
                    headers={"Origin": ORIGIN},
                    json={"phone_number": phone},
                )
                assert req.status_code == 200
                verify = client.post(
                    "/api/v1/auth/verify-otp",
                    headers={"Origin": ORIGIN},
                    json={"challenge_id": req.json()["challenge_id"], "otp": "123456"},
                )
                assert verify.status_code == 200
                assert verify.json()["profile_complete"] is True
                assert verify.json()["is_new_user"] is False

            # Aarav (+12025550101): accepted chats, incoming request, 3 groups
            login_as("+12025550101")
            convs_res = client.get("/api/v1/conversations")
            assert convs_res.status_code == 200
            convs = convs_res.json()
            by_name = {item["display_name"]: item for item in convs}
            assert "Riya Kapoor" in by_name
            assert by_name["Riya Kapoor"]["message_request_status"] == "accepted"
            assert by_name["Riya Kapoor"]["unread_count"] == 2
            assert by_name["Riya Kapoor"]["latest_message"] is not None

            assert "Arjun Malhotra" in by_name
            assert by_name["Arjun Malhotra"]["message_request_status"] == "pending"
            assert by_name["Arjun Malhotra"]["message_request_direction"] == "incoming"
            assert by_name["Arjun Malhotra"]["unread_count"] == 2

            assert by_name["College Friends"]["type"] == "group"
            assert by_name["College Friends"]["current_user_role"] == "admin"
            assert by_name["College Friends"]["unread_count"] == 2
            assert by_name["Project Team"]["type"] == "group"
            assert by_name["Weekend Plans"]["type"] == "group"

            # Kabir (+12025550105) joined Project Team mid-history (12 of 16 messages)
            login_as("+12025550105")
            kabir_convs = client.get("/api/v1/conversations").json()
            kabir_by_name = {item["display_name"]: item for item in kabir_convs}
            project_id = kabir_by_name["Project Team"]["id"]
            kabir_msgs = client.get(
                f"/api/v1/conversations/{project_id}/messages"
            ).json()["messages"]
            assert len(kabir_msgs) == 12
            assert kabir_by_name["Meera Joshi"]["message_request_status"] == "blocked"
            assert kabir_by_name["Meera Joshi"]["message_request_blocked_by_me"] is True
            assert kabir_by_name["Meera Joshi"]["unread_count"] == 0

            # Riya (+12025550102) sees all 16 messages in Project Team
            login_as("+12025550102")
            riya_msgs = client.get(
                f"/api/v1/conversations/{project_id}/messages"
            ).json()["messages"]
            assert len(riya_msgs) == 16
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_settings, None)
