import asyncio
import io
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.database.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.base import Base
from app.database.connection import build_engine, get_db
from app.features.auth.models import OTPChallenge
from app.features.conversations.avatars import (
    GroupAvatarTicketStore,
    extract_custom_group_avatar_id,
    group_avatar_storage_dir,
)
from app.features.conversations.models import Conversation
from app.main import app

ORIGIN = "http://localhost:3000"
JWT_SECRET = "test-group-avatar-jwt-secret-32-bytes"
CSRF_SECRET = "test-group-avatar-csrf-secret-32-bytes"
PHONE_ADMIN = "+12025555101"
PHONE_MEMBER = "+12025555102"
PHONE_OUTSIDER = "+12025555103"


def make_image_bytes(
    fmt: str,
    size: tuple[int, int] = (720, 480),
    *,
    exif_orientation: int | None = None,
    gps_tag: bool = False,
) -> bytes:
    im = Image.new("RGB", size, color=(45, 110, 220))
    buf = io.BytesIO()
    if fmt == "JPEG" and (exif_orientation is not None or gps_tag):
        exif = Image.Exif()
        if exif_orientation is not None:
            exif[274] = exif_orientation
        if gps_tag:
            exif[34853] = {1: "N", 3: "E"}
        im.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        im.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def group_avatar_context(tmp_path: Path):
    db_path = tmp_path / "group_avatars.db"
    avatar_dir = tmp_path / "avatars"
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
            yield client, factory, avatar_dir, settings
    finally:
        app.dependency_overrides.clear()
        for attr in ("message_settings", "message_session_factory"):
            if hasattr(app.state, attr):
                delattr(app.state, attr)
        asyncio.run(engine.dispose())


def login_user(client: TestClient, factory, phone: str, name: str) -> dict:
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
            json={"display_name": name},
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


def test_group_creation_with_staged_custom_picture_and_cleanup_on_failure(
    group_avatar_context,
) -> None:
    client, factory, avatar_dir, settings = group_avatar_context
    cookie_name = settings.auth_cookie_name
    groups_dir = Path(group_avatar_storage_dir(str(avatar_dir)))

    auth_admin = login_user(client, factory, PHONE_ADMIN, "Admin")
    cookie_admin = client.cookies[cookie_name]
    client.cookies.clear()

    auth_member = login_user(client, factory, PHONE_MEMBER, "Member")
    cookie_member = client.cookies[cookie_name]
    client.cookies.clear()

    auth_outsider = login_user(client, factory, PHONE_OUTSIDER, "Outsider")
    cookie_outsider = client.cookies[cookie_name]
    client.cookies.clear()

    admin_id = auth_admin["user"]["id"]
    member_id = auth_member["user"]["id"]
    outsider_id = auth_outsider["user"]["id"]

    # Admin saves Member only (not Outsider)
    client.cookies.set(cookie_name, cookie_admin)
    headers_admin = {"Origin": ORIGIN, "X-CSRF-Token": auth_admin["csrf_token"]}
    assert (
        client.post(
            "/api/v1/contacts",
            headers=headers_admin,
            json={"contact_user_id": member_id},
        ).status_code
        == 200
    )

    # Failed group creation cleans up staged custom image and creates no group
    bad_jpg = make_image_bytes("JPEG", (800, 600), exif_orientation=6, gps_tag=True)
    t_fail = client.post(
        "/api/v1/conversations/groups/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/jpeg", "size_bytes": len(bad_jpg)},
    )
    assert t_fail.status_code == 200
    up_fail = client.post(
        "/api/v1/conversations/groups/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_fail.json()["upload_ticket"]},
        content=bad_jpg,
    )
    assert up_fail.status_code == 200
    assert len(list(groups_dir.glob("*.webp"))) == 1
    staged_token_fail = up_fail.json()["staged_avatar_token"]

    fail_create = client.post(
        "/api/v1/conversations/groups",
        headers=headers_admin,
        json={
            "name": "Should Fail",
            "member_ids": [outsider_id],
            "staged_avatar_token": staged_token_fail,
        },
    )
    assert fail_create.status_code == 409
    assert list(groups_dir.glob("*.webp")) == []

    # Re-claiming consumed staged token is rejected
    assert (
        client.post(
            "/api/v1/conversations/groups",
            headers=headers_admin,
            json={
                "name": "Replay Token",
                "member_ids": [member_id],
                "staged_avatar_token": staged_token_fail,
            },
        ).status_code
        == 422
    )

    # Successful staged upload + group creation
    t_ok = client.post(
        "/api/v1/conversations/groups/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/jpeg", "size_bytes": len(bad_jpg)},
    )
    assert t_ok.status_code == 200
    staged_res = client.post(
        "/api/v1/conversations/groups/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_ok.json()["upload_ticket"]},
        content=bad_jpg,
    )
    assert staged_res.status_code == 200
    staged_token = staged_res.json()["staged_avatar_token"]

    # Outsider cannot claim Admin's staged token
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_outsider)
    assert (
        client.post(
            "/api/v1/conversations/groups",
            headers={"Origin": ORIGIN, "X-CSRF-Token": auth_outsider["csrf_token"]},
            json={
                "name": "Stolen",
                "member_ids": [member_id],
                "staged_avatar_token": staged_token,
            },
        ).status_code
        == 422
    )

    # Admin claims staged token and creates group
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_admin)
    created = client.post(
        "/api/v1/conversations/groups",
        headers=headers_admin,
        json={
            "name": "Photo Squad",
            "member_ids": [member_id],
            "staged_avatar_token": staged_token,
        },
    )
    assert created.status_code == 201
    group = created.json()
    avatar_url = group["avatar_url"]
    avatar_id = extract_custom_group_avatar_id(avatar_url)
    assert avatar_id is not None
    stored_path = groups_dir / f"{avatar_id}.webp"
    assert stored_path.is_file()
    with Image.open(stored_path) as saved_img:
        assert saved_img.format == "WEBP"
        assert saved_img.size == (384, 512)
        assert len(saved_img.getexif()) == 0

    # Personal avatar endpoint does NOT expose group avatar file
    assert client.get(f"/api/v1/users/avatars/{avatar_id}").status_code == 404

    # Active member can retrieve group avatar; outsider & unauthenticated rejected
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_member)
    fetched = client.get(avatar_url)
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/webp"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    assert "immutable" in fetched.headers["cache-control"]

    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_outsider)
    assert client.get(avatar_url).status_code == 404

    client.cookies.clear()
    assert client.get(avatar_url).status_code == 401

    # Persists in DB across re-fetch
    async def check_db() -> None:
        async with factory() as session:
            count = await session.scalar(select(func.count(Conversation.id)))
            assert count == 1
            row = await session.get(Conversation, group["id"])
            assert row is not None
            assert row.avatar_url == avatar_url

    asyncio.run(check_db())

    # Account deletion must preserve active group's custom avatar on disk
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_admin)
    ch_id = client.post(
        "/api/v1/users/me/delete-challenge", headers=headers_admin
    ).json()["challenge_id"]
    del_res = client.request(
        "DELETE",
        "/api/v1/users/me",
        headers=headers_admin,
        json={"confirmation": "DELETE", "challenge_id": ch_id, "otp": "123456"},
    )
    assert del_res.status_code == 204
    # Group custom image belongs to the group and stays on disk for remaining member
    assert stored_path.is_file()
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_member)
    assert client.get(avatar_url).status_code == 200
    assert admin_id != member_id


def test_group_avatar_admin_edit_replace_remove_predefined_and_ws_sync(
    group_avatar_context,
) -> None:
    client, factory, avatar_dir, settings = group_avatar_context
    cookie_name = settings.auth_cookie_name
    groups_dir = Path(group_avatar_storage_dir(str(avatar_dir)))

    auth_admin = login_user(client, factory, PHONE_ADMIN, "Admin")
    cookie_admin = client.cookies[cookie_name]
    client.cookies.clear()
    auth_member = login_user(client, factory, PHONE_MEMBER, "Member")
    cookie_member = client.cookies[cookie_name]
    client.cookies.clear()
    auth_outsider = login_user(client, factory, PHONE_OUTSIDER, "Outsider")
    cookie_outsider = client.cookies[cookie_name]
    client.cookies.clear()

    admin_id = auth_admin["user"]["id"]
    member_id = auth_member["user"]["id"]
    headers_admin = {"Origin": ORIGIN, "X-CSRF-Token": auth_admin["csrf_token"]}
    headers_member = {"Origin": ORIGIN, "X-CSRF-Token": auth_member["csrf_token"]}
    headers_outsider = {"Origin": ORIGIN, "X-CSRF-Token": auth_outsider["csrf_token"]}

    client.cookies.set(cookie_name, cookie_admin)
    assert (
        client.post(
            "/api/v1/contacts",
            headers=headers_admin,
            json={"contact_user_id": member_id},
        ).status_code
        == 200
    )
    group1 = client.post(
        "/api/v1/conversations/groups",
        headers=headers_admin,
        json={"name": "Group One", "member_ids": [member_id]},
    ).json()
    group2 = client.post(
        "/api/v1/conversations/groups",
        headers=headers_admin,
        json={"name": "Group Two", "member_ids": [member_id]},
    ).json()
    g1_id, g2_id = group1["id"], group2["id"]

    # Member and outsider cannot get upload tickets for group1
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_member)
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar/ticket",
            headers=headers_member,
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 403
    )
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_outsider)
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar/ticket",
            headers=headers_outsider,
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 404
    )

    # CSRF & Origin enforced
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_admin)
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar/ticket",
            headers={"Origin": ORIGIN},
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar/ticket",
            headers={
                "Origin": "https://evil.test",
                "X-CSRF-Token": auth_admin["csrf_token"],
            },
            json={"content_type": "image/png", "size_bytes": 128},
        ).status_code
        == 403
    )

    # Cross-purpose and cross-group upload tickets must be rejected
    png_bytes = make_image_bytes("PNG", (300, 300))
    personal_ticket = client.post(
        "/api/v1/users/me/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/png", "size_bytes": len(png_bytes)},
    ).json()["upload_ticket"]
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar",
            headers={"Origin": ORIGIN, "X-Upload-Ticket": personal_ticket},
            content=png_bytes,
        ).status_code
        == 401
    )

    g1_ticket = client.post(
        f"/api/v1/conversations/{g1_id}/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/png", "size_bytes": len(png_bytes)},
    ).json()["upload_ticket"]
    assert (
        client.post(
            f"/api/v1/conversations/{g2_id}/avatar",
            headers={"Origin": ORIGIN, "X-Upload-Ticket": g1_ticket},
            content=png_bytes,
        ).status_code
        == 401
    )

    # Oversized and corrupted/SVG image checks
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar/ticket",
            headers=headers_admin,
            json={"content_type": "image/png", "size_bytes": 600 * 1024},
        ).status_code
        == 413
    )
    t_bad = client.post(
        f"/api/v1/conversations/{g1_id}/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/png", "size_bytes": 32},
    ).json()["upload_ticket"]
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar",
            headers={"Origin": ORIGIN, "X-Upload-Ticket": t_bad},
            content=b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        ).status_code
        == 422
    )

    # Member connects WS; Admin uploads group avatar and broadcasts conversation.updated
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_member)
    ws_ticket = client.post(
        "/api/v1/auth/ws-ticket",
        headers=headers_member,
    ).json()["ticket"]

    with client.websocket_connect("/ws", headers={"Origin": ORIGIN}) as ws_member:
        ws_member.send_json({"type": "auth", "ticket": ws_ticket})
        assert ws_member.receive_json()["type"] == "authenticated"

        client.cookies.clear()
        client.cookies.set(cookie_name, cookie_admin)
        t_up = client.post(
            f"/api/v1/conversations/{g1_id}/avatar/ticket",
            headers=headers_admin,
            json={
                "content_type": "image/png",
                "size_bytes": len(png_bytes),
                "name": "Group One Photo",
            },
        ).json()["upload_ticket"]
        up_res = client.post(
            f"/api/v1/conversations/{g1_id}/avatar",
            headers={"Origin": ORIGIN, "X-Upload-Ticket": t_up},
            content=png_bytes,
        )
        assert up_res.status_code == 200
        g1_updated = up_res.json()
        assert g1_updated["display_name"] == "Group One Photo"
        id1 = extract_custom_group_avatar_id(g1_updated["avatar_url"])
        assert id1 is not None and (groups_dir / f"{id1}.webp").is_file()

        # Replay of consumed ticket rejected
        assert (
            client.post(
                f"/api/v1/conversations/{g1_id}/avatar",
                headers={"Origin": ORIGIN, "X-Upload-Ticket": t_up},
                content=png_bytes,
            ).status_code
            == 401
        )

        ev = receive_expected_event(
            ws_member, "conversation.updated", allowed_presence_user_ids={admin_id}
        )
        assert ev == {
            "type": "conversation.updated",
            "data": {"conversation_id": g1_id},
        }

    # Failed replacement preserves previous avatar
    t_fail = client.post(
        f"/api/v1/conversations/{g1_id}/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/png", "size_bytes": 12},
    ).json()["upload_ticket"]
    assert (
        client.post(
            f"/api/v1/conversations/{g1_id}/avatar",
            headers={"Origin": ORIGIN, "X-Upload-Ticket": t_fail},
            content=b"corrupt-img!",
        ).status_code
        == 422
    )
    assert (groups_dir / f"{id1}.webp").is_file()

    # Successful replacement cleans up id1
    webp_bytes = make_image_bytes("WEBP", (256, 256))
    t_rep = client.post(
        f"/api/v1/conversations/{g1_id}/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/webp", "size_bytes": len(webp_bytes)},
    ).json()["upload_ticket"]
    rep_res = client.post(
        f"/api/v1/conversations/{g1_id}/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_rep},
        content=webp_bytes,
    )
    assert rep_res.status_code == 200
    id2 = extract_custom_group_avatar_id(rep_res.json()["avatar_url"])
    assert id2 is not None and id2 != id1
    assert not (groups_dir / f"{id1}.webp").exists()
    assert (groups_dir / f"{id2}.webp").is_file()

    # Switching to predefined SVG cleans up id2
    pre_res = client.patch(
        f"/api/v1/conversations/{g1_id}",
        headers=headers_admin,
        json={"avatar_url": "/avatars/avatar-03.svg"},
    )
    assert pre_res.status_code == 200
    assert pre_res.json()["avatar_url"] == "/avatars/avatar-03.svg"
    assert not (groups_dir / f"{id2}.webp").exists()

    # Upload custom again then restore default (avatar_url: null) cleans up id3
    t_up3 = client.post(
        f"/api/v1/conversations/{g1_id}/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/webp", "size_bytes": len(webp_bytes)},
    ).json()["upload_ticket"]
    up3_res = client.post(
        f"/api/v1/conversations/{g1_id}/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_up3},
        content=webp_bytes,
    )
    id3 = extract_custom_group_avatar_id(up3_res.json()["avatar_url"])
    assert id3 is not None and (groups_dir / f"{id3}.webp").is_file()

    clear_res = client.patch(
        f"/api/v1/conversations/{g1_id}",
        headers=headers_admin,
        json={"avatar_url": None},
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["avatar_url"] is None
    assert not (groups_dir / f"{id3}.webp").exists()

    # Removed member loses custom avatar read access
    t_up4 = client.post(
        f"/api/v1/conversations/{g1_id}/avatar/ticket",
        headers=headers_admin,
        json={"content_type": "image/webp", "size_bytes": len(webp_bytes)},
    ).json()["upload_ticket"]
    up4_url = client.post(
        f"/api/v1/conversations/{g1_id}/avatar",
        headers={"Origin": ORIGIN, "X-Upload-Ticket": t_up4},
        content=webp_bytes,
    ).json()["avatar_url"]
    assert (
        client.delete(
            f"/api/v1/conversations/{g1_id}/members/{member_id}",
            headers=headers_admin,
        ).status_code
        == 200
    )
    client.cookies.clear()
    client.cookies.set(cookie_name, cookie_member)
    assert client.get(up4_url).status_code == 404


def test_expired_staged_group_avatar_is_cleaned_up(tmp_path: Path) -> None:
    now = 100.0
    store = GroupAvatarTicketStore(clock=lambda: now)
    avatar_dir = str(tmp_path / "avatars")
    from app.features.conversations.avatars import write_group_avatar_file

    avatar_id = "b" * 32
    path = write_group_avatar_file(avatar_dir, avatar_id, b"webp-placeholder")
    assert path.is_file()

    token = asyncio.run(
        store.register_staged_upload(
            user_id=1,
            session_id=__import__("uuid").uuid4(),
            avatar_id=avatar_id,
            avatar_dir=avatar_dir,
        )
    )
    now = 300.0  # past 120s TTL
    claimed = asyncio.run(
        store.claim_staged_upload(
            token,
            user_id=1,
            session_id=__import__("uuid").uuid4(),
        )
    )
    assert claimed is None
    assert not path.exists()
