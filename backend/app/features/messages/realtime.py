import asyncio
import json
from dataclasses import dataclass, field
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.time import utc_now
from app.database.connection import AsyncSessionLocal
from app.features.auth.models import Session
from app.features.auth.websocket_tickets import ticket_store

AUTH_TIMEOUT_SECONDS = 5
SESSION_RECHECK_SECONDS = 20
MAX_TICKET_LENGTH = 256
MAX_CONNECTIONS_PER_USER = 8
MAX_TOTAL_CONNECTIONS = 1000


@dataclass(eq=False)
class ActiveConnection:
    websocket: WebSocket
    user_id: int
    session_id: UUID
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class ConnectionManager:
    def __init__(self) -> None:
        self._by_user: dict[int, set[ActiveConnection]] = {}
        self._lock = asyncio.Lock()
        self._total_connections = 0

    async def register(self, connection: ActiveConnection) -> bool:
        async with self._lock:
            active = self._by_user.setdefault(connection.user_id, set())
            if (
                len(active) >= MAX_CONNECTIONS_PER_USER
                or self._total_connections >= MAX_TOTAL_CONNECTIONS
            ):
                if not active:
                    self._by_user.pop(connection.user_id, None)
                return False
            active.add(connection)
            self._total_connections += 1
            return True

    async def remove(self, connection: ActiveConnection) -> None:
        async with self._lock:
            active = self._by_user.get(connection.user_id)
            if active is not None and connection in active:
                active.remove(connection)
                self._total_connections -= 1
                if not active:
                    self._by_user.pop(connection.user_id, None)

    async def broadcast(
        self, participant_ids: tuple[int, ...], event: dict[str, object]
    ) -> None:
        async with self._lock:
            connections = [
                connection
                for user_id in participant_ids
                for connection in self._by_user.get(user_id, ())
            ]
        if not connections:
            return
        outcomes = await asyncio.gather(
            *(self._send(connection, event) for connection in connections),
            return_exceptions=True,
        )
        for connection, result in zip(connections, outcomes, strict=True):
            if isinstance(result, BaseException):
                await self.remove(connection)
                try:
                    await connection.websocket.close(
                        code=1011, reason="Message delivery connection failed."
                    )
                except Exception:
                    pass

    async def _send(
        self, connection: ActiveConnection, event: dict[str, object]
    ) -> None:
        async with connection.send_lock:
            await asyncio.wait_for(connection.websocket.send_json(event), timeout=5)


connection_manager = ConnectionManager()


async def _session_is_active(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    session_id: UUID,
) -> bool:
    async with session_factory() as session:
        record = await session.scalar(
            select(Session)
            .where(Session.id == session_id)
            .execution_options(populate_existing=True)
        )
        return bool(
            record is not None
            and record.user_id == user_id
            and record.revoked_at is None
            and record.expires_at > utc_now()
        )


async def authenticate_websocket(
    websocket: WebSocket,
    settings: Settings,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> ActiveConnection | None:
    origin = websocket.headers.get("origin")
    if origin is None or origin not in settings.trusted_origins:
        await websocket.close(code=1008, reason="Origin is not allowed.")
        return None

    await websocket.accept()
    try:
        first_message = await asyncio.wait_for(
            websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS
        )
        if len(first_message.encode("utf-8")) > 1024:
            raise ValueError("Authentication frame too large")
        data = json.loads(first_message)
        if not isinstance(data, dict):
            raise ValueError("Invalid authentication frame")
        ticket = data.get("ticket")
        if (
            data.get("type") != "auth"
            or not isinstance(ticket, str)
            or len(ticket) > MAX_TICKET_LENGTH
        ):
            raise ValueError("Invalid authentication frame")
    except (TimeoutError, WebSocketDisconnect, ValueError, json.JSONDecodeError):
        await websocket.close(code=4401, reason="Authentication required.")
        return None

    ticket_data = await ticket_store.consume(ticket)
    if ticket_data is None:
        await websocket.close(code=4401, reason="Invalid or expired ticket.")
        return None
    factory = session_factory or AsyncSessionLocal
    if not await _session_is_active(
        factory, ticket_data.user_id, ticket_data.session_id
    ):
        await websocket.close(code=4401, reason="Session is no longer active.")
        return None

    connection = ActiveConnection(
        websocket=websocket,
        user_id=ticket_data.user_id,
        session_id=ticket_data.session_id,
    )
    if not await connection_manager.register(connection):
        await websocket.close(code=4429, reason="Connection limit reached.")
        return None
    try:
        await websocket.send_json({"type": "authenticated"})
    except Exception:
        await connection_manager.remove(connection)
        await websocket.close(code=1011, reason="Connection setup failed.")
        return None
    return connection


async def serve_authenticated_connection(
    connection: ActiveConnection,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    factory = session_factory or AsyncSessionLocal
    try:
        while True:
            try:
                frame = await asyncio.wait_for(
                    connection.websocket.receive_text(),
                    timeout=SESSION_RECHECK_SECONDS,
                )
            except TimeoutError:
                frame = ""
            if not await _session_is_active(
                factory, connection.user_id, connection.session_id
            ):
                await connection.websocket.close(code=4401, reason="Session expired.")
                return
            if frame:
                if len(frame.encode("utf-8")) > 1024:
                    await connection.websocket.close(
                        code=1009, reason="Frame too large."
                    )
                    return
                try:
                    data = json.loads(frame)
                except json.JSONDecodeError:
                    await connection.websocket.close(code=1008, reason="Invalid event.")
                    return
                if data != {"type": "ping"}:
                    await connection.websocket.close(
                        code=1008, reason="Unsupported event."
                    )
                    return
                await connection.websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        return
    finally:
        await connection_manager.remove(connection)
