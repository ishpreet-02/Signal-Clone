import io
import os
import re
import secrets
import threading
import time
import zipfile
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

UPLOAD_TICKET_TTL_SECONDS = 60
DOWNLOAD_TICKET_TTL_SECONDS = 30
MAX_UPLOAD_TICKETS_PER_MINUTE = 20
MAX_DOWNLOAD_TICKETS_PER_MINUTE = 240
MAX_STORED_TICKETS = 10_000

_STORAGE_KEY_RE = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{2,5}$")

ALLOWED_ATTACHMENT_TYPES: dict[str, tuple[str, bool]] = {
    ".jpg": ("image/jpeg", True),
    ".jpeg": ("image/jpeg", True),
    ".png": ("image/png", True),
    ".webp": ("image/webp", True),
    ".gif": ("image/gif", True),
    ".pdf": ("application/pdf", False),
    ".txt": ("text/plain; charset=utf-8", False),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        False,
    ),
    ".xlsx": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        False,
    ),
    ".pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        False,
    ),
}

_OFFICE_REQUIRED_PREFIXES: dict[str, str] = {
    ".docx": "word/",
    ".xlsx": "xl/",
    ".pptx": "ppt/",
}

_BLOCKED_MIMES = frozenset(
    {
        "text/html",
        "application/xhtml+xml",
        "image/svg+xml",
        "application/javascript",
        "text/javascript",
        "application/x-javascript",
        "application/x-msdownload",
        "application/x-executable",
        "application/x-dosexec",
        "application/x-sh",
        "text/xml",
        "application/xml",
    }
)


class AttachmentValidationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class AttachmentTicketRateLimitError(Exception):
    pass


def sanitize_filename(raw_name: str) -> tuple[str, str]:
    normalized = raw_name.replace("\\", "/").split("/")[-1]
    cleaned = "".join(
        ch for ch in normalized if ord(ch) >= 32 and ch not in {'"', ";", "<", ">"}
    ).strip()
    if not cleaned or cleaned in {".", ".."}:
        raise AttachmentValidationError(422, "Attachment filename is required.")
    ext = Path(cleaned).suffix.lower()
    if ext not in ALLOWED_ATTACHMENT_TYPES:
        raise AttachmentValidationError(
            422,
            "Unsupported file type. Allowed: JPEG, PNG, WebP, GIF, "
            "PDF, TXT, DOCX, XLSX, PPTX.",
        )
    stem = Path(cleaned).stem.strip(". ") or "attachment"
    safe_name = f"{stem[:180]}{ext}"
    return safe_name, ext


def validate_declared_type(
    ext: str, declared_content_type: str | None
) -> tuple[str, bool]:
    canonical, is_image = ALLOWED_ATTACHMENT_TYPES[ext]
    if declared_content_type:
        base_mime = declared_content_type.split(";", 1)[0].strip().lower()
        if base_mime in _BLOCKED_MIMES:
            raise AttachmentValidationError(422, "Unsupported or unsafe file type.")
        canonical_base = canonical.split(";", 1)[0].strip().lower()
        if (
            base_mime
            and base_mime != "application/octet-stream"
            and base_mime != canonical_base
            and not (canonical_base == "image/jpeg" and base_mime == "image/pjpeg")
        ):
            raise AttachmentValidationError(
                422, "File extension does not match file content type."
            )
    return canonical, is_image


def validate_attachment_bytes(
    ext: str,
    declared_content_type: str | None,
    data: bytes,
    *,
    max_bytes: int,
) -> tuple[str, bool]:
    if not data:
        raise AttachmentValidationError(422, "Attachment file cannot be empty.")
    if len(data) > max_bytes:
        raise AttachmentValidationError(
            413,
            f"Attachment exceeds the {max_bytes // (1024 * 1024)} MB limit.",
        )

    canonical, is_image = validate_declared_type(ext, declared_content_type)

    if ext in {".jpg", ".jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise AttachmentValidationError(422, "File is not a valid JPEG image.")
    elif ext == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise AttachmentValidationError(422, "File is not a valid PNG image.")
    elif ext == ".gif":
        if not data.startswith((b"GIF87a", b"GIF89a")):
            raise AttachmentValidationError(422, "File is not a valid GIF image.")
    elif ext == ".webp":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise AttachmentValidationError(422, "File is not a valid WebP image.")
    elif ext == ".pdf":
        if data.lstrip()[:5] != b"%PDF-":
            raise AttachmentValidationError(422, "File is not a valid PDF document.")
    elif ext == ".txt":
        if b"\x00" in data:
            raise AttachmentValidationError(422, "File is not a valid UTF-8 text file.")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AttachmentValidationError(
                422, "Text attachments must be valid UTF-8."
            ) from exc
    elif ext in _OFFICE_REQUIRED_PREFIXES:
        required_prefix = _OFFICE_REQUIRED_PREFIXES[ext]
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()
        except zipfile.BadZipFile as exc:
            raise AttachmentValidationError(
                422, f"File is not a valid {ext.lstrip('.').upper()} document."
            ) from exc
        if "[Content_Types].xml" not in names or not any(
            name.startswith(required_prefix) for name in names
        ):
            raise AttachmentValidationError(
                422, f"File is not a valid {ext.lstrip('.').upper()} document."
            )
    else:
        raise AttachmentValidationError(422, "Unsupported file type.")

    return canonical, is_image


def resolve_storage_path(
    upload_dir: str, storage_key: str, *, create_dir: bool = False
) -> Path:
    if not _STORAGE_KEY_RE.fullmatch(storage_key):
        raise AttachmentValidationError(400, "Invalid attachment storage key.")
    root = Path(upload_dir).resolve()
    if create_dir:
        root.mkdir(parents=True, exist_ok=True)
    candidate = (root / storage_key).resolve()
    if candidate.parent != root:
        raise AttachmentValidationError(400, "Invalid attachment path.")
    return candidate


def write_storage_file(upload_dir: str, storage_key: str, data: bytes) -> Path:
    target = resolve_storage_path(upload_dir, storage_key, create_dir=True)
    tmp_path = target.with_name(f".tmp-{secrets.token_hex(8)}")
    try:
        with open(tmp_path, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target


def remove_storage_file(upload_dir: str, storage_key: str) -> None:
    try:
        target = resolve_storage_path(upload_dir, storage_key, create_dir=False)
        target.unlink(missing_ok=True)
    except Exception:
        pass


def safe_content_disposition_filename(original_filename: str) -> str:
    ascii_safe = "".join(
        ch if 32 <= ord(ch) < 127 and ch not in {'"', "\\", "/"} else "_"
        for ch in original_filename
    ).strip()
    return ascii_safe or "attachment"


@dataclass(frozen=True)
class UploadTicketData:
    user_id: int
    session_id: UUID
    conversation_id: int
    original_filename: str
    ext: str
    content_type: str
    is_image: bool
    size_bytes: int
    client_message_id: UUID
    content: str
    expires_at: float


@dataclass(frozen=True)
class DownloadTicketData:
    user_id: int
    session_id: UUID
    attachment_id: int
    expires_at: float


class AttachmentTicketStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._upload_tickets: dict[str, UploadTicketData] = {}
        self._download_tickets: dict[str, DownloadTicketData] = {}
        self._upload_issuance: dict[UUID, deque[float]] = {}
        self._download_issuance: dict[UUID, deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def _check_rate(
        self,
        issuance: dict[UUID, deque[float]],
        session_id: UUID,
        now: float,
        limit: int,
    ) -> None:
        times = issuance.get(session_id)
        if times is None and len(issuance) >= MAX_STORED_TICKETS:
            stale = [
                key
                for key, values in issuance.items()
                if not values or values[-1] <= now - 60
            ]
            for key in stale:
                issuance.pop(key, None)
            if len(issuance) >= MAX_STORED_TICKETS:
                raise AttachmentTicketRateLimitError
        if times is None:
            times = deque()
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= limit:
            raise AttachmentTicketRateLimitError
        times.append(now)
        if session_id not in issuance:
            issuance[session_id] = times

    async def issue_upload_ticket(
        self,
        *,
        user_id: int,
        session_id: UUID,
        conversation_id: int,
        original_filename: str,
        ext: str,
        content_type: str,
        is_image: bool,
        size_bytes: int,
        client_message_id: UUID,
        content: str,
    ) -> str:
        now = self._clock()
        with self._lock:
            self._upload_tickets = {
                k: v for k, v in self._upload_tickets.items() if v.expires_at > now
            }
            self._check_rate(
                self._upload_issuance, session_id, now, MAX_UPLOAD_TICKETS_PER_MINUTE
            )
            if len(self._upload_tickets) >= MAX_STORED_TICKETS:
                raise AttachmentTicketRateLimitError
            ticket = secrets.token_urlsafe(32)
            self._upload_tickets[ticket] = UploadTicketData(
                user_id=user_id,
                session_id=session_id,
                conversation_id=conversation_id,
                original_filename=original_filename,
                ext=ext,
                content_type=content_type,
                is_image=is_image,
                size_bytes=size_bytes,
                client_message_id=client_message_id,
                content=content,
                expires_at=now + UPLOAD_TICKET_TTL_SECONDS,
            )
            return ticket

    async def consume_upload_ticket(self, ticket: str) -> UploadTicketData | None:
        now = self._clock()
        with self._lock:
            item = self._upload_tickets.pop(ticket, None)
            if item is None or item.expires_at <= now:
                return None
            return item

    async def issue_download_ticket(
        self,
        *,
        user_id: int,
        session_id: UUID,
        attachment_id: int,
    ) -> str:
        now = self._clock()
        with self._lock:
            self._download_tickets = {
                k: v for k, v in self._download_tickets.items() if v.expires_at > now
            }
            self._check_rate(
                self._download_issuance,
                session_id,
                now,
                MAX_DOWNLOAD_TICKETS_PER_MINUTE,
            )
            if len(self._download_tickets) >= MAX_STORED_TICKETS:
                raise AttachmentTicketRateLimitError
            ticket = secrets.token_urlsafe(32)
            self._download_tickets[ticket] = DownloadTicketData(
                user_id=user_id,
                session_id=session_id,
                attachment_id=attachment_id,
                expires_at=now + DOWNLOAD_TICKET_TTL_SECONDS,
            )
            return ticket

    async def consume_download_ticket(self, ticket: str) -> DownloadTicketData | None:
        now = self._clock()
        with self._lock:
            item = self._download_tickets.pop(ticket, None)
            if item is None or item.expires_at <= now:
                return None
            return item

    async def revoke_user(self, user_id: int) -> None:
        with self._lock:
            for key in [
                k for k, v in self._upload_tickets.items() if v.user_id == user_id
            ]:
                self._upload_tickets.pop(key, None)
            for key in [
                k for k, v in self._download_tickets.items() if v.user_id == user_id
            ]:
                self._download_tickets.pop(key, None)


attachment_ticket_store = AttachmentTicketStore()
