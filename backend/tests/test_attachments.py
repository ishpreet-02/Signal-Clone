import asyncio
import io
import sqlite3
import zipfile
from datetime import timedelta
from pathlib import Path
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
from app.features.messages.attachments import (
    AttachmentValidationError,
    resolve_storage_path,
)
from app.features.messages.models import Attachment, Message
from app.main import app

ORIGIN = "http://localhost:3000"
JWT_SECRET = "test-jwt-secret-with-at-least-32-bytes"
CSRF_SECRET = "test-csrf-secret-with-at-least-32-bytes"
PHONE_A = "+12025552101"
PHONE_B = "+12025552102"
PHONE_C = "+12025552103"

PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\x0bIDATx\x9cc"
    b"`\x00\x00\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
)
PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


def make_docx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


def make_settings(
    db_path: Path, upload_dir: Path, max_bytes: int = 10 * 1024 * 1024
) -> Settings:
    return Settings(
        _env_file=None,
        app_env="testing",
        database_url=f"sqlite+aiosqlite:///{db_path.as_posix()}",
        jwt_secret_key=JWT_SECRET,
        csrf_secret_key=CSRF_SECRET,
        trusted_origins=[ORIGIN],
        auth_cookie_secure=False,
        upload_dir=str(upload_dir),
        max_attachment_bytes=max_bytes,
    )


async def setup_schema(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture
def attachment_context(tmp_path: Path):
    db_path = tmp_path / "attachments.db"
    upload_dir = tmp_path / "uploads"
    settings = make_settings(db_path, upload_dir, max_bytes=2048)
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
            yield client, factory, db_path, upload_dir, settings
    finally:
        app.dependency_overrides.clear()
        for name in ("message_session_factory", "message_settings"):
            if hasattr(app.state, name):
                delattr(app.state, name)
        asyncio.run(engine.dispose())


def login(client: TestClient, factory, phone: str, name: str) -> dict:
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
    assert (
        client.patch(
            "/api/v1/users/me",
            headers={"Origin": ORIGIN, "X-CSRF-Token": payload["csrf_token"]},
            json={"display_name": name},
        ).status_code
        == 200
    )
    return payload


def setup_direct_and_group(
    factory, user_a: int, user_b: int, user_c: int
) -> tuple[int, int]:
    async def run() -> tuple[int, int]:
        async with factory() as session:
            session.add_all(
                [
                    Contact(owner_id=user_a, contact_id=user_b),
                    Contact(owner_id=user_b, contact_id=user_a),
                    Contact(owner_id=user_a, contact_id=user_c),
                ]
            )
            key = f"{min(user_a, user_b)}:{max(user_a, user_b)}"
            direct = Conversation(
                type="direct",
                direct_key=key,
                created_by_id=user_a,
                message_request_status="accepted",
                message_requester_id=user_a,
                message_request_accepted_at=utc_now(),
            )
            group = Conversation(
                type="group",
                name="Files Group",
                created_by_id=user_a,
            )
            session.add_all([direct, group])
            await session.flush()
            session.add_all(
                [
                    ConversationMember(conversation_id=direct.id, user_id=user_a),
                    ConversationMember(conversation_id=direct.id, user_id=user_b),
                    ConversationMember(
                        conversation_id=group.id, user_id=user_a, role="admin"
                    ),
                    ConversationMember(
                        conversation_id=group.id, user_id=user_b, role="member"
                    ),
                ]
            )
            await session.commit()
            return direct.id, group.id

    return asyncio.run(run())


def test_attachment_upload_download_preview_idempotency_and_clear_access(
    attachment_context,
) -> None:
    client_a, factory, db_path, upload_dir, _ = attachment_context
    with (
        TestClient(app, raise_server_exceptions=False) as client_b,
        TestClient(app, raise_server_exceptions=False) as client_c,
    ):
        auth_a = login(client_a, factory, PHONE_A, "Aarav")
        auth_b = login(client_b, factory, PHONE_B, "Riya")
        auth_c = login(client_c, factory, PHONE_C, "Aditya")
        user_a = auth_a["user"]["id"]
        user_b = auth_b["user"]["id"]
        user_c = auth_c["user"]["id"]
        direct_id, _ = setup_direct_and_group(factory, user_a, user_b, user_c)

        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        headers_c = {"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]}

        # 1. Attachment-only PNG image upload with ticket + idempotency.
        cmid_img = str(uuid4())
        t1 = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "../../evil/photo.png",
                "content_type": "image/png",
                "size_bytes": len(PNG_BYTES),
                "client_message_id": cmid_img,
                "content": "",
            },
        )
        assert t1.status_code == 200
        upload_ticket = t1.json()["upload_ticket"]

        up1 = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": upload_ticket,
            },
            content=PNG_BYTES,
        )
        assert up1.status_code == 201
        msg1 = up1.json()
        assert msg1["content"] == ""
        assert msg1["attachment"]["original_filename"] == "photo.png"
        assert msg1["attachment"]["is_image"] is True
        img_att_id = msg1["attachment"]["id"]

        # Replay of upload ticket is rejected (single-use).
        replay = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": upload_ticket,
            },
            content=PNG_BYTES,
        )
        assert replay.status_code == 401

        # Preview shows "Photo" for attachment-only image + recipient unread count.
        convs_b = {c["id"]: c for c in client_b.get("/api/v1/conversations").json()}
        assert convs_b[direct_id]["latest_message"] == "Photo"
        assert convs_b[direct_id]["unread_count"] == 1

        # Same client_message_id returns original record without duplicate DB row.
        t_dup = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "photo.png",
                "content_type": "image/png",
                "size_bytes": len(PNG_BYTES),
                "client_message_id": cmid_img,
                "content": "",
            },
        )
        assert t_dup.status_code == 200
        up_dup = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": t_dup.json()["upload_ticket"],
            },
            content=PNG_BYTES,
        )
        assert up_dup.status_code == 201
        assert up_dup.json()["id"] == msg1["id"]

        # 2. Authorized document (PDF + DOCX) with caption + safe headers.
        t_pdf = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "report.pdf",
                "content_type": "application/pdf",
                "size_bytes": len(PDF_BYTES),
                "client_message_id": str(uuid4()),
                "content": "See attached report",
            },
        )
        assert t_pdf.status_code == 200
        up_pdf = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": t_pdf.json()["upload_ticket"],
            },
            content=PDF_BYTES,
        )
        assert up_pdf.status_code == 201
        pdf_att_id = up_pdf.json()["attachment"]["id"]
        convs_b = {c["id"]: c for c in client_b.get("/api/v1/conversations").json()}
        assert convs_b[direct_id]["latest_message"] == "See attached report"

        docx_bytes = make_docx_bytes()
        t_docx = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "notes.docx",
                "content_type": (
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                ),
                "size_bytes": len(docx_bytes),
                "client_message_id": str(uuid4()),
                "content": "",
            },
        )
        assert t_docx.status_code == 200
        assert (
            client_a.post(
                f"/api/v1/conversations/{direct_id}/attachments",
                headers={
                    "Origin": ORIGIN,
                    "Content-Type": "application/octet-stream",
                    "X-Upload-Ticket": t_docx.json()["upload_ticket"],
                },
                content=docx_bytes,
            ).status_code
            == 201
        )
        convs_b = {c["id"]: c for c in client_b.get("/api/v1/conversations").json()}
        assert convs_b[direct_id]["latest_message"] == "notes.docx"

        # 3. Single-use ticket download enforces inline vs attachment + nosniff.
        dl_ticket = client_b.post(
            f"/api/v1/attachments/{pdf_att_id}/ticket", headers=headers_b
        )
        assert dl_ticket.status_code == 200
        dl_res = client_b.get(
            f"/api/v1/attachments/{pdf_att_id}/content?ticket={dl_ticket.json()['download_ticket']}"
        )
        assert dl_res.status_code == 200
        assert dl_res.content == PDF_BYTES
        assert dl_res.headers["x-content-type-options"] == "nosniff"
        assert dl_res.headers["content-disposition"].startswith("attachment;")

        # Download ticket is single-use.
        assert (
            client_b.get(
                f"/api/v1/attachments/{pdf_att_id}/content?ticket={dl_ticket.json()['download_ticket']}"
            ).status_code
            == 401
        )

        # Inline image content header.
        img_dl = client_b.get(f"/api/v1/attachments/{img_att_id}/content")
        assert img_dl.status_code == 200
        assert img_dl.content == PNG_BYTES
        assert img_dl.headers["content-disposition"].startswith("inline;")

        # 4. Unauthorized non-member cannot issue tickets, upload, or download.
        assert (
            client_c.post(
                f"/api/v1/conversations/{direct_id}/attachments/ticket",
                headers=headers_c,
                json={
                    "filename": "a.png",
                    "content_type": "image/png",
                    "size_bytes": len(PNG_BYTES),
                    "client_message_id": str(uuid4()),
                    "content": "",
                },
            ).status_code
            == 404
        )
        assert (
            client_c.post(
                f"/api/v1/attachments/{img_att_id}/ticket", headers=headers_c
            ).status_code
            == 404
        )
        assert (
            client_c.get(f"/api/v1/attachments/{img_att_id}/content").status_code == 404
        )

        # 5. Clearing history hides old attachment access for clearing user only.
        assert (
            client_a.post(
                f"/api/v1/conversations/{direct_id}/clear", headers=headers_a
            ).status_code
            == 200
        )
        assert (
            client_a.post(
                f"/api/v1/attachments/{img_att_id}/ticket", headers=headers_a
            ).status_code
            == 404
        )
        assert (
            client_a.get(f"/api/v1/attachments/{img_att_id}/content").status_code == 404
        )
        # User B still keeps attachment file & access.
        assert (
            client_b.get(f"/api/v1/attachments/{img_att_id}/content").status_code == 200
        )

        # Verify SQLite metadata + upload files persisted cleanly.
        conn = sqlite3.connect(db_path)
        try:
            stored_keys = [
                row[0] for row in conn.execute("SELECT storage_key FROM attachments")
            ]
            assert len(stored_keys) == 3
            assert all((upload_dir / key).is_file() for key in stored_keys)
        finally:
            conn.close()


def test_attachment_validation_limits_blocking_and_failure_cleanup(
    attachment_context,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client_a, factory, _, upload_dir, _ = attachment_context
    with (
        TestClient(app, raise_server_exceptions=False) as client_b,
        TestClient(app, raise_server_exceptions=False) as client_c,
    ):
        auth_a = login(client_a, factory, PHONE_A, "Aarav")
        auth_b = login(client_b, factory, PHONE_B, "Riya")
        auth_c = login(client_c, factory, PHONE_C, "Aditya")
        user_a = auth_a["user"]["id"]
        user_b = auth_b["user"]["id"]
        user_c = auth_c["user"]["id"]
        direct_id, group_id = setup_direct_and_group(factory, user_a, user_b, user_c)
        headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}
        headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
        headers_c = {"Origin": ORIGIN, "X-CSRF-Token": auth_c["csrf_token"]}

        # Unsupported extension and executable signature rejection.
        assert (
            client_a.post(
                f"/api/v1/conversations/{direct_id}/attachments/ticket",
                headers=headers_a,
                json={
                    "filename": "payload.exe",
                    "content_type": "application/x-msdownload",
                    "size_bytes": 100,
                    "client_message_id": str(uuid4()),
                    "content": "",
                },
            ).status_code
            == 422
        )

        # Spoofed magic bytes (EXE named photo.png) rejected with zero disk residue.
        t_spoof = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "photo.png",
                "content_type": "image/png",
                "size_bytes": 64,
                "client_message_id": str(uuid4()),
                "content": "",
            },
        ).json()["upload_ticket"]
        spoof_res = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": t_spoof,
            },
            content=b"MZ\x90\x00not-actually-a-png",
        )
        assert spoof_res.status_code == 422
        assert not upload_dir.exists() or list(upload_dir.iterdir()) == []

        # Size limit enforcement (>2048 test setting).
        assert (
            client_a.post(
                f"/api/v1/conversations/{direct_id}/attachments/ticket",
                headers=headers_a,
                json={
                    "filename": "big.png",
                    "content_type": "image/png",
                    "size_bytes": 4096,
                    "client_message_id": str(uuid4()),
                    "content": "",
                },
            ).status_code
            == 413
        )

        # DB failure during upload removes temporary uploaded file cleanly.
        t_fail = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "rollback.png",
                "content_type": "image/png",
                "size_bytes": len(PNG_BYTES),
                "client_message_id": str(uuid4()),
                "content": "",
            },
        ).json()["upload_ticket"]

        async def fail_submit(*args, **kwargs):
            raise RuntimeError("Simulated DB commit failure")

        monkeypatch.setattr(
            "app.features.messages.router.submit_attachment_message", fail_submit
        )
        fail_res = client_a.post(
            f"/api/v1/conversations/{direct_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": t_fail,
            },
            content=PNG_BYTES,
        )
        assert fail_res.status_code == 500
        assert not upload_dir.exists() or list(upload_dir.iterdir()) == []
        monkeypatch.undo()

        # Group history boundary: newly added C cannot read older group attachment.
        t_grp = client_a.post(
            f"/api/v1/conversations/{group_id}/attachments/ticket",
            headers=headers_a,
            json={
                "filename": "group.png",
                "content_type": "image/png",
                "size_bytes": len(PNG_BYTES),
                "client_message_id": str(uuid4()),
                "content": "Before C",
            },
        ).json()["upload_ticket"]
        grp_msg = client_a.post(
            f"/api/v1/conversations/{group_id}/attachments",
            headers={
                "Origin": ORIGIN,
                "Content-Type": "application/octet-stream",
                "X-Upload-Ticket": t_grp,
            },
            content=PNG_BYTES,
        )
        assert grp_msg.status_code == 201
        grp_att_id = grp_msg.json()["attachment"]["id"]

        assert (
            client_a.post(
                f"/api/v1/conversations/{group_id}/members",
                headers=headers_a,
                json={"member_ids": [user_c]},
            ).status_code
            == 200
        )
        assert (
            client_c.post(
                f"/api/v1/attachments/{grp_att_id}/ticket", headers=headers_c
            ).status_code
            == 404
        )

        # Path traversal guard at storage helper.
        with pytest.raises(AttachmentValidationError):
            resolve_storage_path(str(upload_dir), "../escape.png")

        # Blocked direct conversation rejects attachment ticket.
        assert (
            client_b.post(
                f"/api/v1/conversations/{direct_id}/request/block",
                headers=headers_b,
            ).status_code
            == 200
        )
        assert (
            client_a.post(
                f"/api/v1/conversations/{direct_id}/attachments/ticket",
                headers=headers_a,
                json={
                    "filename": "blocked.png",
                    "content_type": "image/png",
                    "size_bytes": len(PNG_BYTES),
                    "client_message_id": str(uuid4()),
                    "content": "",
                },
            ).status_code
            == 403
        )

        # Verify Messages & Attachments consistency cleanly.
        async def check_db() -> None:
            async with factory() as session:
                msgs = (await session.scalars(select(Message))).all()
                atts = (await session.scalars(select(Attachment))).all()
                assert len(msgs) == 1 and len(atts) == 1

        asyncio.run(check_db())
