from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import BACKEND_DIR, get_settings


def build_engine(
    database_url: str,
    *,
    busy_timeout_ms: int = 5000,
    wal_enabled: bool = True,
) -> AsyncEngine:
    url = make_url(database_url)
    if url.drivername != "sqlite+aiosqlite":
        raise ValueError("Expected an asynchronous SQLite database URL.")

    if url.database and url.database != ":memory:":
        database_path = Path(url.database)
        if not database_path.is_absolute():
            database_path = BACKEND_DIR / database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        url = url.set(database=database_path.as_posix())

    engine = create_async_engine(
        url,
        connect_args={"timeout": busy_timeout_ms / 1000},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def configure_sqlite_connection(dbapi_connection: object, _: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
            if wal_enabled and url.database != ":memory:":
                cursor.execute("PRAGMA journal_mode = WAL")
        finally:
            cursor.close()

    return engine


settings = get_settings()
engine = build_engine(
    settings.database_url,
    busy_timeout_ms=settings.database_busy_timeout_ms,
    wal_enabled=settings.database_wal_enabled,
)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session
