import asyncio
from logging.config import fileConfig

from sqlalchemy.engine import Connection

import app.database.models  # noqa: F401
from alembic import context
from app.database.base import Base
from app.database.connection import build_engine, engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    configured_url = config.get_main_option("sqlalchemy.url")
    url = configured_url or engine.url.render_as_string(hide_password=False)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def _set_sqlite_foreign_keys(connection: Connection, *, enabled: bool) -> bool:
    original_level = connection.get_isolation_level()
    autocommit_conn = connection.execution_options(isolation_level="AUTOCOMMIT")
    try:
        with autocommit_conn.begin():
            was_enabled = bool(
                autocommit_conn.exec_driver_sql("PRAGMA foreign_keys").scalar()
            )
            state = "ON" if enabled else "OFF"
            autocommit_conn.exec_driver_sql(f"PRAGMA foreign_keys = {state}")
        return was_enabled
    finally:
        connection.execution_options(isolation_level=original_level)


def _verify_sqlite_foreign_keys(connection: Connection) -> None:
    original_level = connection.get_isolation_level()
    autocommit_conn = connection.execution_options(isolation_level="AUTOCOMMIT")
    try:
        with autocommit_conn.begin():
            violations = autocommit_conn.exec_driver_sql(
                "PRAGMA foreign_key_check"
            ).fetchall()
        if violations:
            raise RuntimeError(
                f"SQLite foreign_key_check failed after migration: {violations}"
            )
    finally:
        connection.execution_options(isolation_level=original_level)


def do_run_migrations(connection: Connection) -> None:
    is_sqlite = connection.dialect.name == "sqlite"
    fk_was_enabled = False
    if is_sqlite:
        fk_was_enabled = _set_sqlite_foreign_keys(connection, enabled=False)

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
        compare_type=True,
    )

    migrations_succeeded = False
    try:
        with context.begin_transaction():
            context.run_migrations()
        migrations_succeeded = True
    finally:
        if is_sqlite:
            if connection.in_transaction():
                connection.rollback()
            if fk_was_enabled:
                _set_sqlite_foreign_keys(connection, enabled=True)
            if migrations_succeeded:
                _verify_sqlite_foreign_keys(connection)


async def run_async_migrations() -> None:
    configured_url = config.get_main_option("sqlalchemy.url")
    target_engine = (
        build_engine(configured_url, wal_enabled=False) if configured_url else engine
    )
    try:
        async with target_engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        if configured_url:
            await target_engine.dispose()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection")
    if connectable is not None:
        do_run_migrations(connectable)
    else:
        asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
