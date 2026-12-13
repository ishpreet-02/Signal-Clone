import asyncio
import io
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge
from app.features.users.avatars import extract_custom_avatar_id
from app.main import app

ORIGIN = "http://localhost:3000"
JWT_SECRET = "test-avatar-jwt-secret-with-32-bytes"
CSRF_SECRET = "test-avatar-csrf-secret-with-32-bytes"
PHONE_A = "+12025553101"
PHONE_B = "+12025553102"


def make_image_bytes(
    fmt: str,
    size: tuple[int, int] = (800, 600),
    *,
    exif_orientation: int | None = None,
    gps_tag: bool = False,
) -> bytes:
    im = Image.new("RGB", size, color=(64, 128, 210))
    buf = io.BytesIO()
    if fmt == "JPEG" and (exif_orientation is not None or gps_tag):
        exif = Image.Exif()
        if exif_orientation is not None:
            exif[274] = exif_orientation  # Orientation
        if gps_tag:
            exif[34853] = {1: "N", 3: "E"}  # GPSInfo
        im.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        im.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def avatar_context(tmp_path: Path):
    db_path = tmp_path / "avatars.db"
    avatar_dir = tmp_path / "custom_avatars"
    upload_dir = tmp_path / "attachments"
    settings = Settings(
        _env_file=None,
        app_env="testing",
        database_url=f"sqlite+aiosqlite:///{db_path.as_posix()}",
        jwt_secret_key=JWT_SECRET,
        csrf_secret_key=CSRF_SECRET,
        trusted_origins=[ORIGIN],
        auth_cookie_secure=False,
        upload_dir=str(upload_dir),
        avatar_upload_dir=str(avatar_dir),
        max_avatar_bytes=512 * 1024,
    )
    engine = build_engine(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init_schema() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init_schema())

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
            yield client, factory, avatar_dir, upload_dir, settings
    finally:
        app.dependency_overrides.clear()
        for attr in ("message_settings", "message_session_factory"):
            if hasattr(app.state, attr):
                delattr(app.state, attr)
        asyncio.run(engine.dispose())


def login_user(
    client: TestClient, factory, phone: str, name: str | None = None
) -> dict:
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
    data = res.json()
    if name is not None:
        patch = client.patch(
            "/api/v1/users/me",
            headers={"Origin": ORIGIN, "X-CSRF-Token": data["csrf_token"]},
            json={"display_name": name},
        )
        assert patch.status_code == 200
    return data


def test_custom_avatar_upload_strips_exif_resizes_and_serves_safely(
    avatar_context,
) -> None:
    client, factory, avatar_dir, _, _ = avatar_context
    auth_a = login_user(client, factory, PHONE_A)
    headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}

    # JPEG with Orientation=6 (90° rotation swaps 800x600 -> 600x800) and GPS metadata
    raw_jpg = make_image_bytes("JPEG", (800, 600), exif_orientation=6, gps_tag=True)
    ticket_res = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers_a,
        json={
            "content_type": "image/jpeg",
            "size_bytes": len(raw_jpg),
            "display_name": "  Aarav Custom  ",
        },
    )
    assert ticket_res.status_code == 200
    assert ticket_res.headers["cache-control"] == "no-store"
    ticket = ticket_res.json()["upload_ticket"]

    upload_res = client.post(
        "/api/v1/users/me/avatar",
        headers={
            "Origin": ORIGIN,
            "Content-Type": "application/octet-stream",
            "X-Upload-Ticket": ticket,
        },
        content=raw_jpg,
    )
    assert upload_res.status_code == 200
    assert upload_res.headers["cache-control"] == "no-store"
    profile = upload_res.json()
    assert profile["display_name"] == "Aarav Custom"
    assert profile["profile_complete"] is True
    avatar_url = profile["avatar_url"]
    avatar_id = extract_custom_avatar_id(avatar_url)
    assert avatar_id is not None

    stored_path = avatar_dir / f"{avatar_id}.webp"
    assert stored_path.is_file()
    with Image.open(stored_path) as saved_img:
        assert saved_img.format == "WEBP"
        # Transposed portrait orientation scaled cleanly within 512x512
        assert saved_img.size == (384, 512)
        assert len(saved_img.getexif()) == 0
        assert "exif" not in saved_img.info

    # Replay of the single-use ticket must be rejected
    replay_res = client.post(
        "/api/v1/users/me/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": ticket},
        content=raw_jpg,
    )
    assert replay_res.status_code == 401

    # Another authenticated user can view the updated avatar
    client.cookies.clear()
    login_user(client, factory, PHONE_B, "Riya Peer")
    fetched = client.get(avatar_url)
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/webp"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    assert "immutable" in fetched.headers["cache-control"]

    # Unauthenticated viewer is rejected
    client.cookies.clear()
    assert client.get(avatar_url).status_code == 401


def test_custom_avatar_security_validation_and_user_isolation(avatar_context) -> None:
    client, factory, avatar_dir, upload_dir, _ = avatar_context

    # Unauthenticated ticket and upload rejected
    assert (
        client.post(
            "/api/v1/users/me/avatar/ticket",
            headers={"Origin": ORIGIN},
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/users/me/avatar",
            headers={"Origin": ORIGIN},
            content=b"1234",
        ).status_code
        == 401
    )

    auth_a = login_user(client, factory, PHONE_A, "User A")
    headers_a = {"Origin": ORIGIN, "X-CSRF-Token": auth_a["csrf_token"]}

    # Missing CSRF or untrusted Origin rejected
    assert (
        client.post(
            "/api/v1/users/me/avatar/ticket",
            headers={"Origin": ORIGIN},
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/users/me/avatar/ticket",
            headers={
                "Origin": "https://evil.test",
                "X-CSRF-Token": auth_a["csrf_token"],
            },
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 403
    )

    # Disallowed MIME / SVG / oversize rejected at ticket time
    assert (
        client.post(
            "/api/v1/users/me/avatar/ticket",
            headers=headers_a,
            json={"content_type": "image/svg+xml", "size_bytes": 128},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users/me/avatar/ticket",
            headers=headers_a,
            json={"content_type": "image/png", "size_bytes": 600 * 1024},
        ).status_code
        == 413
    )

    # Disguised SVG or corrupted bytes rejected on upload without creating files
    for bad_bytes in (
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"\x89PNG\r\n\x1a\ncorrupt",
    ):
        t = client.post(
            "/api/v1/users/me/avatar/ticket",
            headers=headers_a,
            json={"content_type": "image/png", "size_bytes": len(bad_bytes)},
        ).json()["upload_ticket"]
        res = client.post(
            "/api/v1/users/me/avatar",
            headers={"Origin": ORIGIN, "X-Upload-Ticket": t},
            content=bad_bytes,
        )
        assert res.status_code == 422

    # Upload a valid PNG for User A
    png_bytes = make_image_bytes("PNG", (256, 256))
    t_ok = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers_a,
        json={"content_type": "image/png", "size_bytes": len(png_bytes)},
    ).json()["upload_ticket"]
    up_ok = client.post(
        "/api/v1/users/me/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_ok},
        content=png_bytes,
    )
    assert up_ok.status_code == 200
    user_a_avatar = up_ok.json()["avatar_url"]
    assert len(list(avatar_dir.glob("*.webp"))) == 1

    # Path traversal and arbitrary attachment files never served by avatar endpoint
    assert client.get("/api/v1/users/avatars/not-valid-hex").status_code == 400
    upload_dir.mkdir(parents=True, exist_ok=True)
    secret_key = "a" * 32
    (upload_dir / f"{secret_key}.webp").write_bytes(png_bytes)
    assert client.get(f"/api/v1/users/avatars/{secret_key}").status_code == 404

    # User B cannot adopt User A's custom avatar URL or overwrite User A
    client.cookies.clear()
    auth_b = login_user(client, factory, PHONE_B, "User B")
    headers_b = {"Origin": ORIGIN, "X-CSRF-Token": auth_b["csrf_token"]}
    spoof = client.patch(
        "/api/v1/users/me",
        headers=headers_b,
        json={"avatar_url": user_a_avatar},
    )
    assert spoof.status_code == 422
    remote = client.patch(
        "/api/v1/users/me",
        headers=headers_b,
        json={"avatar_url": "https://example.test/avatar.png"},
    )
    assert remote.status_code == 422


def test_custom_avatar_replacement_removal_and_account_deletion_cleanup(
    avatar_context,
) -> None:
    client, factory, avatar_dir, _, _ = avatar_context
    auth = login_user(client, factory, PHONE_A, "Aarav")
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}

    # 1. Upload first custom WebP
    webp_1 = make_image_bytes("WEBP", (400, 400))
    t1 = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers,
        json={"content_type": "image/webp", "size_bytes": len(webp_1)},
    ).json()["upload_ticket"]
    r1 = client.post(
        "/api/v1/users/me/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t1},
        content=webp_1,
    )
    assert r1.status_code == 200
    id1 = extract_custom_avatar_id(r1.json()["avatar_url"])
    assert id1 is not None and (avatar_dir / f"{id1}.webp").is_file()

    # 2. Failed replacement preserves old avatar and old file
    t_fail = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers,
        json={"content_type": "image/png", "size_bytes": 10},
    ).json()["upload_ticket"]
    fail_res = client.post(
        "/api/v1/users/me/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_fail},
        content=b"not-an-img",
    )
    assert fail_res.status_code == 422
    assert (avatar_dir / f"{id1}.webp").is_file()
    assert (
        client.get("/api/v1/users/me").json()["avatar_url"]
        == f"/api/v1/users/avatars/{id1}"
    )

    # 3. Successful replacement cleans up old custom file
    webp_2 = make_image_bytes("PNG", (300, 300))
    t2 = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers,
        json={"content_type": "image/png", "size_bytes": len(webp_2)},
    ).json()["upload_ticket"]
    r2 = client.post(
        "/api/v1/users/me/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t2},
        content=webp_2,
    )
    assert r2.status_code == 200
    id2 = extract_custom_avatar_id(r2.json()["avatar_url"])
    assert id2 is not None and id2 != id1
    assert not (avatar_dir / f"{id1}.webp").exists()
    assert (avatar_dir / f"{id2}.webp").is_file()

    # 4. Switching to a predefined avatar cleans up the custom file
    switch_res = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"avatar_url": "/avatars/avatar-04.webp"},
    )
    assert switch_res.status_code == 200
    assert switch_res.json()["avatar_url"] == "/avatars/avatar-04.webp"
    assert not (avatar_dir / f"{id2}.webp").exists()

    # 5. Upload again then delete account -> custom file cleaned up on deletion
    t3 = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers,
        json={"content_type": "image/webp", "size_bytes": len(webp_1)},
    ).json()["upload_ticket"]
    r3 = client.post(
        "/api/v1/users/me/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t3},
        content=webp_1,
    )
    assert r3.status_code == 200
    id3 = extract_custom_avatar_id(r3.json()["avatar_url"])
    assert id3 is not None and (avatar_dir / f"{id3}.webp").is_file()

    ch_id = client.post("/api/v1/users/me/delete-challenge", headers=headers).json()[
        "challenge_id"
    ]
    del_res = client.request(
        "DELETE",
        "/api/v1/users/me",
        headers=headers,
        json={"confirmation": "DELETE", "challenge_id": ch_id, "otp": "123456"},
    )
    assert del_res.status_code == 204
    assert not (avatar_dir / f"{id3}.webp").exists()

    # Deleted user's old custom avatar URL is no longer accessible
    client.cookies.clear()
    login_user(client, factory, PHONE_B, "Other User")
    assert client.get(f"/api/v1/users/avatars/{id3}").status_code == 404
