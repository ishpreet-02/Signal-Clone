import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from app.features.users.avatars import (
    CUSTOM_AVATAR_ID_RE,
    AvatarTicketRateLimitError,
    AvatarValidationError,
    remove_avatar_file,
    resolve_avatar_storage_path,
    write_avatar_file,
)

GROUP_AVATAR_TICKET_TTL_SECONDS = 60
STAGED_GROUP_AVATAR_TTL_SECONDS = 120
MAX_GROUP_AVATAR_TICKETS_PER_MINUTE = 20
MAX_STORED_GROUP_AVATAR_TICKETS = 10_000

CUSTOM_GROUP_AVATAR_URL_RE = re.compile(
    r"^/api/v1/conversations/avatars/([0-9a-f]{32})$"
)


def group_avatar_storage_dir(avatar_dir: str) -> str:
    return str(Path(avatar_dir) / "groups")


def extract_custom_group_avatar_id(avatar_url: str | None) -> str | None:
    if not avatar_url:
        return None
    match = CUSTOM_GROUP_AVATAR_URL_RE.fullmatch(avatar_url.strip())
    return match.group(1) if match else None


def build_custom_group_avatar_url(avatar_id: str) -> str:
    if not CUSTOM_AVATAR_ID_RE.fullmatch(avatar_id):
        raise AvatarValidationError(400, "Invalid group avatar identifier.")
    return f"/api/v1/conversations/avatars/{avatar_id}"


def resolve_group_avatar_storage_path(
    avatar_dir: str, avatar_id: str, *, create_dir: bool = False
) -> Path:
    return resolve_avatar_storage_path(
        group_avatar_storage_dir(avatar_dir),
        avatar_id,
        create_dir=create_dir,
    )


def write_group_avatar_file(avatar_dir: str, avatar_id: str, data: bytes) -> Path:
    return write_avatar_file(
        group_avatar_storage_dir(avatar_dir),
        avatar_id,
        data,
    )


def remove_group_avatar_file(avatar_dir: str, avatar_id: str) -> None:
    remove_avatar_file(group_avatar_storage_dir(avatar_dir), avatar_id)


@dataclass(frozen=True)
class GroupAvatarUploadTicketData:
    purpose: Literal["group_create", "group_update"]
    user_id: int
    session_id: UUID
    conversation_id: int | None
    content_type: str
    size_bytes: int
    name: str | None
    expires_at: float


@dataclass(frozen=True)
class StagedGroupAvatarData:
    user_id: int
    session_id: UUID
    avatar_id: str
    avatar_dir: str
    expires_at: float


class GroupAvatarTicketStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._tickets: dict[str, GroupAvatarUploadTicketData] = {}
        self._staged: dict[str, StagedGroupAvatarData] = {}
        self._issuance: dict[UUID, deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def _sweep_expired_locked(self, now: float) -> list[StagedGroupAvatarData]:
        self._tickets = {
            key: item for key, item in self._tickets.items() if item.expires_at > now
        }
        expired_staged: list[StagedGroupAvatarData] = []
        active_staged: dict[str, StagedGroupAvatarData] = {}
        for token, staged in self._staged.items():
            if staged.expires_at > now:
                active_staged[token] = staged
            else:
                expired_staged.append(staged)
        self._staged = active_staged
        return expired_staged

    def _cleanup_staged_files(self, items: list[StagedGroupAvatarData]) -> None:
        for item in items:
            remove_group_avatar_file(item.avatar_dir, item.avatar_id)

    async def issue_upload_ticket(
        self,
        *,
        purpose: Literal["group_create", "group_update"],
        user_id: int,
        session_id: UUID,
        conversation_id: int | None,
        content_type: str,
        size_bytes: int,
        name: str | None = None,
    ) -> str:
        now = self._clock()
        expired_staged: list[StagedGroupAvatarData] = []
        with self._lock:
            expired_staged = self._sweep_expired_locked(now)
            times = self._issuance.get(session_id)
            if times is None and len(self._issuance) >= MAX_STORED_GROUP_AVATAR_TICKETS:
                stale = [
                    key
                    for key, values in self._issuance.items()
                    if not values or values[-1] <= now - 60
                ]
                for key in stale:
                    self._issuance.pop(key, None)
                if len(self._issuance) >= MAX_STORED_GROUP_AVATAR_TICKETS:
                    raise AvatarTicketRateLimitError
            if times is None:
                times = deque()
            while times and times[0] <= now - 60:
                times.popleft()
            if (
                len(times) >= MAX_GROUP_AVATAR_TICKETS_PER_MINUTE
                or len(self._tickets) >= MAX_STORED_GROUP_AVATAR_TICKETS
            ):
                raise AvatarTicketRateLimitError
            times.append(now)
            if session_id not in self._issuance:
                self._issuance[session_id] = times
            ticket = secrets.token_urlsafe(32)
            self._tickets[ticket] = GroupAvatarUploadTicketData(
                purpose=purpose,
                user_id=user_id,
                session_id=session_id,
                conversation_id=conversation_id,
                content_type=content_type,
                size_bytes=size_bytes,
                name=name,
                expires_at=now + GROUP_AVATAR_TICKET_TTL_SECONDS,
            )
        if expired_staged:
            self._cleanup_staged_files(expired_staged)
        return ticket

    async def consume_upload_ticket(
        self,
        ticket: str,
        *,
        expected_purpose: Literal["group_create", "group_update"],
        expected_conversation_id: int | None = None,
    ) -> GroupAvatarUploadTicketData | None:
        now = self._clock()
        with self._lock:
            item = self._tickets.pop(ticket, None)
        if item is None or item.expires_at <= now:
            return None
        if item.purpose != expected_purpose:
            return None
        if item.conversation_id != expected_conversation_id:
            return None
        return item

    async def register_staged_upload(
        self,
        *,
        user_id: int,
        session_id: UUID,
        avatar_id: str,
        avatar_dir: str,
    ) -> str:
        now = self._clock()
        expired_staged: list[StagedGroupAvatarData] = []
        with self._lock:
            expired_staged = self._sweep_expired_locked(now)
            if len(self._staged) >= MAX_STORED_GROUP_AVATAR_TICKETS:
                raise AvatarTicketRateLimitError
            token = secrets.token_urlsafe(32)
            self._staged[token] = StagedGroupAvatarData(
                user_id=user_id,
                session_id=session_id,
                avatar_id=avatar_id,
                avatar_dir=avatar_dir,
                expires_at=now + STAGED_GROUP_AVATAR_TTL_SECONDS,
            )
        if expired_staged:
            self._cleanup_staged_files(expired_staged)
        return token

    async def claim_staged_upload(
        self,
        token: str,
        *,
        user_id: int,
        session_id: UUID,
    ) -> StagedGroupAvatarData | None:
        now = self._clock()
        expired_staged: list[StagedGroupAvatarData] = []
        claimed: StagedGroupAvatarData | None = None
        with self._lock:
            expired_staged = self._sweep_expired_locked(now)
            existing = self._staged.get(token)
            if (
                existing is not None
                and existing.user_id == user_id
                and existing.session_id == session_id
            ):
                claimed = self._staged.pop(token, None)
        if expired_staged:
            self._cleanup_staged_files(expired_staged)
        return claimed

    async def revoke_user(self, user_id: int) -> None:
        now = self._clock()
        removed_staged: list[StagedGroupAvatarData] = []
        with self._lock:
            removed_staged = self._sweep_expired_locked(now)
            stale_tickets = [
                key for key, item in self._tickets.items() if item.user_id == user_id
            ]
            for key in stale_tickets:
                self._tickets.pop(key, None)
            stale_staged = [
                key for key, item in self._staged.items() if item.user_id == user_id
            ]
            for key in stale_staged:
                staged = self._staged.pop(key, None)
                if staged is not None:
                    removed_staged.append(staged)
        if removed_staged:
            self._cleanup_staged_files(removed_staged)


group_avatar_ticket_store = GroupAvatarTicketStore()
