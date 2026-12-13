import asyncio
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.database.connection import build_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _alembic_config(db_path: Path) -> Config:
    cfg = Config((BACKEND_DIR / "alembic.ini").as_posix())
    cfg.set_main_option("script_location", (BACKEND_DIR / "alembic").as_posix())
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    return cfg


def _seed_0001_data(db_path: Path) -> dict[str, int]:
    now = datetime(2026, 12, 13, 10, 0, 0)
    later = now + timedelta(minutes=5)
    now_str = now.isoformat(sep=" ")
    later_str = later.isoformat(sep=" ")

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        cur = conn.cursor()

        cur.execute(
            "INSERT INTO users (phone_number, display_name, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            ("+15550000001", "Alice", now_str, now_str),
        )
        alice_id = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO users (phone_number, display_name, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            ("+15550000002", "Bob", now_str, now_str),
        )
        bob_id = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO users (phone_number, display_name, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            ("+15550000003", "Carol", now_str, now_str),
        )
        carol_id = int(cur.lastrowid)

        cur.execute(
            "INSERT INTO otp_challenges "
            "(id, phone_number, attempt_count, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (uuid4().hex, "+15550000001", 0, later_str, now_str),
        )
        cur.execute(
            "INSERT INTO sessions (id, user_id, expires_at, created_at) "
            "VALUES (?, ?, ?, ?)",
            (uuid4().hex, alice_id, later_str, now_str),
        )
        cur.execute(
            "INSERT INTO contacts (owner_id, contact_id, created_at) VALUES (?, ?, ?)",
            (alice_id, bob_id, now_str),
        )

        # Direct conversation with messages (Alice and Bob)
        cur.execute(
            "INSERT INTO conversations "
            "(type, name, direct_key, created_by_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("direct", None, f"{alice_id}:{bob_id}", alice_id, now_str, later_str),
        )
        direct_with_msgs_id = int(cur.lastrowid)

        # Direct conversation without messages (Alice and Carol)
        cur.execute(
            "INSERT INTO conversations "
            "(type, name, direct_key, created_by_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("direct", None, f"{alice_id}:{carol_id}", alice_id, now_str, now_str),
        )
        direct_empty_id = int(cur.lastrowid)

        # Group conversation (Alice, Bob, Carol)
        cur.execute(
            "INSERT INTO conversations "
            "(type, name, direct_key, created_by_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("group", "Study Group", None, alice_id, now_str, later_str),
        )
        group_id = int(cur.lastrowid)

        members = [
            (direct_with_msgs_id, alice_id, "member", now_str),
            (direct_with_msgs_id, bob_id, "member", now_str),
            (direct_empty_id, alice_id, "member", now_str),
            (direct_empty_id, carol_id, "member", now_str),
            (group_id, alice_id, "admin", now_str),
            (group_id, bob_id, "member", now_str),
            (group_id, carol_id, "member", now_str),
        ]
        cur.executemany(
            "INSERT INTO conversation_members "
            "(conversation_id, user_id, role, joined_at) VALUES (?, ?, ?, ?)",
            members,
        )

        cur.execute(
            "INSERT INTO messages "
            "(conversation_id, sender_id, client_message_id, content, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (direct_with_msgs_id, bob_id, uuid4().hex, "Hello Alice", now_str),
        )
        msg1_id = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO messages "
            "(conversation_id, sender_id, client_message_id, content, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (direct_with_msgs_id, alice_id, uuid4().hex, "Hi Bob", later_str),
        )
        msg2_id = int(cur.lastrowid)
        cur.execute(
            "INSERT INTO messages "
            "(conversation_id, sender_id, client_message_id, content, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (group_id, alice_id, uuid4().hex, "Welcome everyone", now_str),
        )
        msg3_id = int(cur.lastrowid)

        receipts = [
            (msg1_id, alice_id, now_str, now_str, now_str),
            (msg2_id, bob_id, later_str, None, later_str),
            (msg3_id, bob_id, now_str, None, now_str),
            (msg3_id, carol_id, None, None, now_str),
        ]
        cur.executemany(
            "INSERT INTO message_receipts "
            "(message_id, user_id, delivered_at, read_at, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            receipts,
        )

        conn.commit()
    finally:
        conn.close()

    return {
        "alice_id": alice_id,
        "bob_id": bob_id,
        "carol_id": carol_id,
        "direct_with_msgs_id": direct_with_msgs_id,
        "direct_empty_id": direct_empty_id,
        "group_id": group_id,
    }


def _assert_data_preserved(db_path: Path, ids: dict[str, int]) -> None:
    conn = sqlite3.connect(db_path)
    try:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "users",
                "otp_challenges",
                "sessions",
                "contacts",
                "conversations",
                "conversation_members",
                "messages",
                "message_receipts",
            )
        }
        assert counts == {
            "users": 3,
            "otp_challenges": 1,
            "sessions": 1,
            "contacts": 1,
            "conversations": 3,
            "conversation_members": 7,
            "messages": 3,
            "message_receipts": 4,
        }

        rows = {
            row[0]: row[1:]
            for row in conn.execute(
                "SELECT id, message_request_status, message_requester_id, "
                "message_request_blocked_by_id, message_request_accepted_at, "
                "avatar_url FROM conversations"
            ).fetchall()
        }
        assert rows[ids["direct_with_msgs_id"]] == (
            "accepted",
            ids["bob_id"],
            None,
            None,
            None,
        )
        assert rows[ids["direct_empty_id"]] == (None, None, None, None, None)
        assert rows[ids["group_id"]] == (None, None, None, None, None)
    finally:
        conn.close()


def _assert_head_schema_and_integrity(db_path: Path, cfg: Config) -> None:
    conn = sqlite3.connect(db_path)
    try:
        version = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        assert version == ("0007_message_attachments",)
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()

    # Verify Alembic autogenerate detects zero schema drift against ORM models.
    command.check(cfg)

    async def verify_async() -> None:
        engine = build_engine(
            f"sqlite+aiosqlite:///{db_path.as_posix()}",
            wal_enabled=False,
        )
        try:
            async with engine.connect() as connection:
                fk_enabled = await connection.execute(text("PRAGMA foreign_keys"))
                assert fk_enabled.scalar_one() == 1

                def inspect_schema(sync_conn):
                    insp = inspect(sync_conn)
                    cols = {
                        col["name"]: col for col in insp.get_columns("conversations")
                    }
                    member_cols = {
                        col["name"] for col in insp.get_columns("conversation_members")
                    }
                    user_cols = {col["name"] for col in insp.get_columns("users")}
                    msg_cols = {col["name"] for col in insp.get_columns("messages")}
                    att_cols = {col["name"] for col in insp.get_columns("attachments")}
                    fks = insp.get_foreign_keys("conversations")
                    checks = {
                        ck["name"] for ck in insp.get_check_constraints("conversations")
                    }
                    uniques = {
                        uq["name"]
                        for uq in insp.get_unique_constraints("conversations")
                    }
                    pk = insp.get_pk_constraint("conversations")
                    msg_indexes = {idx["name"] for idx in insp.get_indexes("messages")}
                    member_indexes = {
                        idx["name"] for idx in insp.get_indexes("conversation_members")
                    }
                    receipt_indexes = {
                        idx["name"] for idx in insp.get_indexes("message_receipts")
                    }
                    return (
                        cols,
                        member_cols,
                        user_cols,
                        msg_cols,
                        att_cols,
                        fks,
                        checks,
                        uniques,
                        pk,
                        msg_indexes,
                        member_indexes,
                        receipt_indexes,
                    )

                (
                    cols,
                    member_cols,
                    user_cols,
                    msg_cols,
                    att_cols,
                    fks,
                    checks,
                    uniques,
                    pk,
                    msg_indexes,
                    member_indexes,
                    receipt_indexes,
                ) = await connection.run_sync(inspect_schema)

                assert "cleared_through_message_id" in member_cols
                assert "deleted_at" in user_cols
                assert "has_attachment" in msg_cols
                assert {
                    "id",
                    "message_id",
                    "original_filename",
                    "storage_key",
                    "content_type",
                    "size_bytes",
                    "is_image",
                    "created_at",
                } <= att_cols

                assert {
                    "id",
                    "type",
                    "name",
                    "avatar_url",
                    "direct_key",
                    "message_request_status",
                    "message_requester_id",
                    "message_request_blocked_by_id",
                    "message_request_accepted_at",
                    "created_by_id",
                    "created_at",
                    "updated_at",
                } == set(cols.keys())

                fk_by_name = {fk["name"]: fk for fk in fks}
                assert "fk_conversations_created_by_id_users" in fk_by_name
                assert (
                    fk_by_name["fk_conversations_created_by_id_users"]["options"].get(
                        "ondelete"
                    )
                    == "SET NULL"
                )
                assert "fk_conversations_message_requester_id_users" in fk_by_name
                assert fk_by_name["fk_conversations_message_requester_id_users"][
                    "constrained_columns"
                ] == ["message_requester_id"]
                assert (
                    fk_by_name["fk_conversations_message_requester_id_users"][
                        "referred_table"
                    ]
                    == "users"
                )
                assert (
                    "fk_conversations_message_request_blocked_by_id_users" in fk_by_name
                )
                assert fk_by_name[
                    "fk_conversations_message_request_blocked_by_id_users"
                ]["constrained_columns"] == ["message_request_blocked_by_id"]

                assert {
                    "ck_conversations_valid_type",
                    "ck_conversations_valid_conversation_details",
                } <= checks
                assert "uq_conversations_direct_key" in uniques
                assert pk["constrained_columns"] == ["id"]
                assert "ix_messages_conversation_history" in msg_indexes
                assert "ix_conversation_members_user" in member_indexes
                assert "ix_message_receipts_user_message" in receipt_indexes

                # Confirm foreign keys are actively enforced on normal connections.
                with pytest.raises(IntegrityError):
                    await connection.execute(
                        text(
                            "INSERT INTO conversations "
                            "(type, name, direct_key, message_requester_id, "
                            "created_at, updated_at) "
                            "VALUES ('direct', NULL, 'fk-check', 999999, "
                            "'2026-12-13 00:00:00', '2026-12-13 00:00:00')"
                        )
                    )
                await connection.rollback()
        finally:
            await engine.dispose()

    asyncio.run(verify_async())


def test_fresh_upgrade_from_base_to_head(tmp_path: Path) -> None:
    db_path = tmp_path / "fresh.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")

    _assert_head_schema_and_integrity(db_path, cfg)


def test_upgrade_from_clean_0001_to_head(tmp_path: Path) -> None:
    db_path = tmp_path / "clean_0001.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "0001_core_schema")
    command.upgrade(cfg, "head")

    _assert_head_schema_and_integrity(db_path, cfg)


def test_upgrade_from_populated_0001_preserves_data(tmp_path: Path) -> None:
    db_path = tmp_path / "populated_0001.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "0001_core_schema")
    ids = _seed_0001_data(db_path)

    command.upgrade(cfg, "head")

    _assert_data_preserved(db_path, ids)
    _assert_head_schema_and_integrity(db_path, cfg)


def test_upgrade_from_0004_to_0005_preserves_existing_data(tmp_path: Path) -> None:
    db_path = tmp_path / "upgrade_0004.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "0001_core_schema")
    ids = _seed_0001_data(db_path)
    command.upgrade(cfg, "0004_group_avatar")

    command.upgrade(cfg, "head")

    _assert_data_preserved(db_path, ids)
    _assert_head_schema_and_integrity(db_path, cfg)

    conn = sqlite3.connect(db_path)
    try:
        watermarks = conn.execute(
            "SELECT cleared_through_message_id FROM conversation_members"
        ).fetchall()
        assert watermarks and all(row == (None,) for row in watermarks)
    finally:
        conn.close()


def test_upgrade_from_0005_to_0007_preserves_existing_data(tmp_path: Path) -> None:
    db_path = tmp_path / "upgrade_0005.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "0001_core_schema")
    ids = _seed_0001_data(db_path)
    command.upgrade(cfg, "0005_conversation_clear_watermark")

    command.upgrade(cfg, "head")

    _assert_data_preserved(db_path, ids)
    _assert_head_schema_and_integrity(db_path, cfg)

    conn = sqlite3.connect(db_path)
    try:
        deleted_cols = conn.execute("SELECT deleted_at FROM users").fetchall()
        assert deleted_cols and all(row == (None,) for row in deleted_cols)
        has_att_cols = conn.execute("SELECT has_attachment FROM messages").fetchall()
        assert has_att_cols and all(row == (0,) for row in has_att_cols)
    finally:
        conn.close()


def test_recover_from_partially_applied_0002_state(tmp_path: Path) -> None:
    db_path = tmp_path / "partial_0002.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "0001_core_schema")
    ids = _seed_0001_data(db_path)

    # Simulate the exact partial failure state of migration 0002:
    # both columns exist without the requester FK, blocked_by column is absent,
    # and alembic_version remains at 0001_core_schema.
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "ALTER TABLE conversations ADD COLUMN message_request_status VARCHAR(10)"
        )
        conn.execute(
            "ALTER TABLE conversations ADD COLUMN message_requester_id INTEGER"
        )
        conn.commit()
    finally:
        conn.close()

    command.upgrade(cfg, "head")

    _assert_data_preserved(db_path, ids)
    _assert_head_schema_and_integrity(db_path, cfg)


def test_downgrade_to_0001_and_reupgrade_to_head(tmp_path: Path) -> None:
    db_path = tmp_path / "downgrade.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "0001_core_schema")
    ids = _seed_0001_data(db_path)
    command.upgrade(cfg, "head")

    command.downgrade(cfg, "0001_core_schema")

    conn = sqlite3.connect(db_path)
    try:
        version = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        assert version == ("0001_core_schema",)
        col_names = {
            row[1]
            for row in conn.execute("PRAGMA table_info(conversations)").fetchall()
        }
        assert "message_request_status" not in col_names
        assert "message_requester_id" not in col_names
        assert "message_request_blocked_by_id" not in col_names
        assert "message_request_accepted_at" not in col_names
        assert "avatar_url" not in col_names
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 3
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()

    command.upgrade(cfg, "head")

    _assert_data_preserved(db_path, ids)
    _assert_head_schema_and_integrity(db_path, cfg)
