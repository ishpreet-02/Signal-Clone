import io
import os
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from PIL import Image, ImageOps, UnidentifiedImageError

AVATAR_TICKET_TTL_SECONDS = 60
MAX_AVATAR_TICKETS_PER_MINUTE = 20
MAX_STORED_AVATAR_TICKETS = 10_000
MAX_AVATAR_DIMENSION = 512
MAX_SOURCE_DIMENSION = 8192
MAX_DECODED_PIXELS = 25_000_000

CUSTOM_AVATAR_ID_RE = re.compile(r"^[0-9a-f]{32}$")
CUSTOM_AVATAR_URL_RE = re.compile(r"^/api/v1/users/avatars/([0-9a-f]{32})$")

_UNSUPPORTED_AVATAR_MSG = (
    "Unsupported image format. Please choose a JPEG, PNG, or WebP photo."
)

_ALLOWED_MIMES: dict[str, str] = {
    "image/jpeg": "JPEG",
    "image/pjpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}

_DISGUISED_PREFIXES = (
    b"<svg",
    b"<?xml",
    b"<!doctype",
    b"<html",
    b"<script",
    b"MZ",
    b"\x7fELF",
    b"#!",
)


class AvatarValidationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class AvatarTicketRateLimitError(Exception):
    pass


def extract_custom_avatar_id(avatar_url: str | None) -> str | None:
    if not avatar_url:
        return None
    match = CUSTOM_AVATAR_URL_RE.fullmatch(avatar_url.strip())
    return match.group(1) if match else None


def build_custom_avatar_url(avatar_id: str) -> str:
    if not CUSTOM_AVATAR_ID_RE.fullmatch(avatar_id):
        raise AvatarValidationError(400, "Invalid avatar identifier.")
    return f"/api/v1/users/avatars/{avatar_id}"


def validate_declared_avatar_upload(
    content_type: str | None,
    size_bytes: int,
    *,
    max_bytes: int,
) -> str:
    if size_bytes <= 0:
        raise AvatarValidationError(422, "Profile photo cannot be empty.")
    if size_bytes > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise AvatarValidationError(
            413,
            f"Profile photo exceeds the {limit_mb} MB limit.",
        )
    base_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if base_mime not in _ALLOWED_MIMES:
        raise AvatarValidationError(422, _UNSUPPORTED_AVATAR_MSG)
    return "image/jpeg" if base_mime == "image/pjpeg" else base_mime


def process_and_sanitize_avatar(
    raw_bytes: bytes,
    *,
    declared_content_type: str | None,
    max_bytes: int,
) -> bytes:
    if not raw_bytes:
        raise AvatarValidationError(422, "Profile photo cannot be empty.")
    if len(raw_bytes) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise AvatarValidationError(
            413,
            f"Profile photo exceeds the {limit_mb} MB limit.",
        )

    head = raw_bytes.lstrip()[:32].lower()
    if any(head.startswith(prefix.lower()) for prefix in _DISGUISED_PREFIXES):
        raise AvatarValidationError(
            422,
            "Unsupported or unsafe file content. Upload a JPEG, PNG, or WebP image.",
        )

    expected_format = None
    if declared_content_type:
        base_mime = declared_content_type.split(";", 1)[0].strip().lower()
        if base_mime and base_mime != "application/octet-stream":
            expected_format = _ALLOWED_MIMES.get(base_mime)
            if expected_format is None:
                raise AvatarValidationError(422, _UNSUPPORTED_AVATAR_MSG)

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_DECODED_PIXELS
    try:
        with Image.open(
            io.BytesIO(raw_bytes), formats=["JPEG", "PNG", "WEBP"]
        ) as opened:
            actual_format = (opened.format or "").upper()
            if actual_format not in {"JPEG", "PNG", "WEBP"}:
                raise AvatarValidationError(422, _UNSUPPORTED_AVATAR_MSG)
            if expected_format is not None and actual_format != expected_format:
                raise AvatarValidationError(
                    422,
                    "Uploaded image content does not match the declared file type.",
                )
            width, height = opened.size
            if (
                width <= 0
                or height <= 0
                or width > MAX_SOURCE_DIMENSION
                or height > MAX_SOURCE_DIMENSION
                or width * height > MAX_DECODED_PIXELS
            ):
                raise AvatarValidationError(
                    422,
                    "Image dimensions exceed the allowed limit.",
                )
            opened.load()
            oriented = ImageOps.exif_transpose(opened)
            has_alpha = oriented.mode in {"RGBA", "LA"} or (
                oriented.mode == "P" and "transparency" in oriented.info
            )
            cleaned = oriented.convert("RGBA" if has_alpha else "RGB")
            cleaned.thumbnail(
                (MAX_AVATAR_DIMENSION, MAX_AVATAR_DIMENSION),
                Image.Resampling.LANCZOS,
            )
            # Re-encoding pixels into a clean buffer strips EXIF, GPS, and XMP metadata.
            output = io.BytesIO()
            cleaned.save(output, format="WEBP", quality=85, method=6)
            return output.getvalue()
    except AvatarValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise AvatarValidationError(
            422,
            "Image dimensions exceed the allowed limit.",
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise AvatarValidationError(
            422,
            "Unable to process this image. Choose a valid JPEG, PNG, or WebP file.",
        ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit


def resolve_avatar_storage_path(
    avatar_dir: str, avatar_id: str, *, create_dir: bool = False
) -> Path:
    if not CUSTOM_AVATAR_ID_RE.fullmatch(avatar_id):
        raise AvatarValidationError(400, "Invalid avatar identifier.")
    root = Path(avatar_dir).resolve()
    if create_dir:
        root.mkdir(parents=True, exist_ok=True)
    candidate = (root / f"{avatar_id}.webp").resolve()
    if candidate.parent != root:
        raise AvatarValidationError(400, "Invalid avatar path.")
    return candidate


def write_avatar_file(avatar_dir: str, avatar_id: str, data: bytes) -> Path:
    target = resolve_avatar_storage_path(avatar_dir, avatar_id, create_dir=True)
    tmp_path = target.with_name(f".tmp-{secrets.token_hex(8)}")
    try:
        with open(tmp_path, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def remove_avatar_file(avatar_dir: str, avatar_id: str) -> None:
    try:
        target = resolve_avatar_storage_path(avatar_dir, avatar_id, create_dir=False)
        target.unlink(missing_ok=True)
    except Exception:
        pass


@dataclass(frozen=True)
class AvatarUploadTicketData:
    user_id: int
    session_id: UUID
    content_type: str
    size_bytes: int
    display_name: str | None
    expires_at: float


class AvatarTicketStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._tickets: dict[str, AvatarUploadTicketData] = {}
        self._issuance: dict[UUID, deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    async def issue_upload_ticket(
        self,
        *,
        user_id: int,
        session_id: UUID,
        content_type: str,
        size_bytes: int,
        display_name: str | None,
    ) -> str:
        now = self._clock()
        with self._lock:
            self._tickets = {
                key: item
                for key, item in self._tickets.items()
                if item.expires_at > now
            }
            times = self._issuance.get(session_id)
            if times is None and len(self._issuance) >= MAX_STORED_AVATAR_TICKETS:
                stale = [
                    key
                    for key, values in self._issuance.items()
                    if not values or values[-1] <= now - 60
                ]
                for key in stale:
                    self._issuance.pop(key, None)
                if len(self._issuance) >= MAX_STORED_AVATAR_TICKETS:
                    raise AvatarTicketRateLimitError
            if times is None:
                times = deque()
            while times and times[0] <= now - 60:
                times.popleft()
            if (
                len(times) >= MAX_AVATAR_TICKETS_PER_MINUTE
                or len(self._tickets) >= MAX_STORED_AVATAR_TICKETS
            ):
                raise AvatarTicketRateLimitError
            times.append(now)
            if session_id not in self._issuance:
                self._issuance[session_id] = times
            ticket = secrets.token_urlsafe(32)
            self._tickets[ticket] = AvatarUploadTicketData(
                user_id=user_id,
                session_id=session_id,
                content_type=content_type,
                size_bytes=size_bytes,
                display_name=display_name,
                expires_at=now + AVATAR_TICKET_TTL_SECONDS,
            )
            return ticket

    async def consume_upload_ticket(self, ticket: str) -> AvatarUploadTicketData | None:
        now = self._clock()
        with self._lock:
            item = self._tickets.pop(ticket, None)
            if item is None or item.expires_at <= now:
                return None
            return item

    async def revoke_user(self, user_id: int) -> None:
        with self._lock:
            stale = [
                key for key, item in self._tickets.items() if item.user_id == user_id
            ]
            for key in stale:
                self._tickets.pop(key, None)


avatar_ticket_store = AvatarTicketStore()
