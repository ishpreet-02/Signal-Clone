import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.database.connection import build_engine


def test_async_database_connection() -> None:
    async def run_test() -> None:
        engine = build_engine(
            "sqlite+aiosqlite:///:memory:",
            wal_enabled=False,
        )
        try:
            async with engine.connect() as connection:
                result = await connection.execute(text("SELECT 1"))
                assert result.scalar_one() == 1
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_sqlite_configuration() -> None:
    async def run_test() -> None:
        engine = build_engine(
            "sqlite+aiosqlite:///:memory:",
            busy_timeout_ms=5000,
            wal_enabled=False,
        )
        try:
            async with engine.connect() as connection:
                foreign_keys = await connection.execute(text("PRAGMA foreign_keys"))
                busy_timeout = await connection.execute(text("PRAGMA busy_timeout"))

                assert foreign_keys.scalar_one() == 1
                assert busy_timeout.scalar_one() == 5000
        finally:
            await engine.dispose()

    asyncio.run(run_test())


def test_database_session() -> None:
    async def run_test() -> None:
        engine = build_engine(
            "sqlite+aiosqlite:///:memory:",
            wal_enabled=False,
        )
        session_factory = async_sessionmaker(engine)
        try:
            async with session_factory() as session:
                result = await session.execute(text("SELECT 1"))
                assert result.scalar_one() == 1
        finally:
            await engine.dispose()

    asyncio.run(run_test())
