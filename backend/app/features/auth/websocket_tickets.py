import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

TICKET_LIFETIME_SECONDS = 30
MAX_TICKETS_PER_MINUTE = 5
MAX_STORED_TICKETS = 10000


class TicketRateLimitError(Exception):
    pass


@dataclass(frozen=True)
class WebSocketTicket:
    user_id: int
    session_id: UUID
    expires_at: float


class TicketStore:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._tickets: dict[str, WebSocketTicket] = {}
        self._issuance: dict[UUID, deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    async def issue(self, user_id: int, session_id: UUID) -> str:
        now = self._clock()
        with self._lock:
            self._tickets = {
                key: value
                for key, value in self._tickets.items()
                if value.expires_at > now
            }
            times = self._issuance.get(session_id)
            if times is None and len(self._issuance) >= 10000:
                stale = [
                    key
                    for key, values in self._issuance.items()
                    if not values or values[-1] <= now - 60
                ]
                for key in stale:
                    self._issuance.pop(key, None)
                if len(self._issuance) >= 10000:
                    raise TicketRateLimitError
            if times is None:
                times = deque()
            while times and times[0] <= now - 60:
                times.popleft()
            if len(times) >= MAX_TICKETS_PER_MINUTE:
                raise TicketRateLimitError
            if len(self._tickets) >= MAX_STORED_TICKETS:
                raise TicketRateLimitError
            times.append(now)
            if session_id not in self._issuance:
                self._issuance[session_id] = times
            ticket = secrets.token_urlsafe(32)
            self._tickets[ticket] = WebSocketTicket(
                user_id=user_id,
                session_id=session_id,
                expires_at=now + TICKET_LIFETIME_SECONDS,
            )
            return ticket

    async def consume(self, ticket: str) -> WebSocketTicket | None:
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


ticket_store = TicketStore()
