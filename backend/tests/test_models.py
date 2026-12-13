import asyncio

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database.base import Base
from app.database.connection import build_engine
from app.database.models import Contact, User

EXPECTED_TABLES = {
    "users",
    "otp_challenges",
    "sessions",
    "contacts",
    "conversations",
    "conversation_members",
    "messages",
    "attachments",
    "message_receipts",
}


def test_core_tables() -> None:
    async def run_test() -> None:
        engine = build_engine("sqlite+aiosqlite:///:memory:", wal_enabled=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
                table_names = await connection.run_sync(
                    lambda conn: inspect(conn).get_table_names()
                )

                assert set(table_names) == EXPECTED_TABLES
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_user_persistence() -> None:
    async def run_test() -> None:
        engine = build_engine("sqlite+aiosqlite:///:memory:", wal_enabled=False)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                user = User(phone_number="+15551234567", display_name="Alice")
                session.add(user)
                await session.commit()

                saved_user = await session.scalar(
                    select(User).where(User.phone_number == "+15551234567")
                )
                assert saved_user is not None
                assert saved_user.display_name == "Alice"
                assert saved_user.created_at is not None
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_duplicate_phone_number_rejected() -> None:
    async def run_test() -> None:
        engine = build_engine("sqlite+aiosqlite:///:memory:", wal_enabled=False)
        session_factory = async_sessionmaker(engine)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(User(phone_number="+15551234567"))
                await session.commit()

                session.add(User(phone_number="+15551234567"))
                with pytest.raises(IntegrityError):
                    await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_invalid_contact_foreign_key_rejected() -> None:
    async def run_test() -> None:
        engine = build_engine("sqlite+aiosqlite:///:memory:", wal_enabled=False)
        session_factory = async_sessionmaker(engine)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(Contact(owner_id=1, contact_id=2))
                with pytest.raises(IntegrityError):
                    await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_self_contact_rejected() -> None:
    async def run_test() -> None:
        engine = build_engine("sqlite+aiosqlite:///:memory:", wal_enabled=False)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                user = User(phone_number="+15551234567")
                session.add(user)
                await session.commit()

                session.add(Contact(owner_id=user.id, contact_id=user.id))
                with pytest.raises(IntegrityError):
                    await session.commit()
                await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(run_test())
