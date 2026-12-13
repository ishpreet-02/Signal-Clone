import asyncio
import json
import threading
import time
from dataclasses import dataclass, field
from uuid import UUID

import anyio
from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.time import utc_now
from app.database.connection import AsyncSessionLocal
from app.features.auth.models import Session
from app.features.auth.websocket_tickets import ticket_store
from app.features.conversations.models import Conversation, ConversationMember
from app.features.users.models import User

AUTH_TIMEOUT_SECONDS = 5
SESSION_RECHECK_SECONDS = 20
MAX_TICKET_LENGTH = 256
MAX_EVENT_BYTES = 50_000
MAX_CONNECTIONS_PER_USER = 8
MAX_TOTAL_CONNECTIONS = 1000
TYPING_TTL_SECONDS = 6
TYPING_RATE_SECONDS = 0.75
CONNECTION_IDLE_TIMEOUT_SECONDS = 45


@dataclass(eq=False)
class ActiveConnection:
    websocket: WebSocket
    user_id: int
    session_id: UUID
    session_factory: async_sessionmaker[AsyncSession] | None = None
    loop: asyncio.AbstractEventLoop | None = None
    send_lock: asyncio.Lock | None = None
    closing_for_shutdown: bool = False

    def bind_current_loop(self) -> asyncio.AbstractEventLoop:
        running_loop = asyncio.get_running_loop()
        if self.loop is None:
            self.loop = running_loop
        if self.send_lock is None:
            self.send_lock = asyncio.Lock()
        return self.loop


@dataclass
class TypingState:
    participants: tuple[int, ...]
    sources: dict[ActiveConnection, float] = field(default_factory=dict)


class ConnectionManager:
    def __init__(self) -> None:
        self._by_user: dict[int, set[ActiveConnection]] = {}
        self._lock = threading.RLock()
        self._total_connections = 0
        self._typing: dict[tuple[int, int], TypingState] = {}
        self._typing_tasks: dict[tuple[int, int], asyncio.Task[None]] = {}
        self._typing_received_at: dict[ActiveConnection, float] = {}

    async def register(self, connection: ActiveConnection) -> tuple[bool, bool]:
        connection.bind_current_loop()
        with self._lock:
            active = self._by_user.setdefault(connection.user_id, set())
            if (
                len(active) >= MAX_CONNECTIONS_PER_USER
                or self._total_connections >= MAX_TOTAL_CONNECTIONS
            ):
                if not active:
                    self._by_user.pop(connection.user_id, None)
                return False, False
            active.add(connection)
            self._total_connections += 1
            return True, len(active) == 1

    async def remove(self, connection: ActiveConnection) -> bool:
        with self._lock:
            active = self._by_user.get(connection.user_id)
            if active is not None and connection in active:
                active.remove(connection)
                self._total_connections = max(0, self._total_connections - 1)
                if not active:
                    self._by_user.pop(connection.user_id, None)
                    return True
            return False

    async def is_online(self, user_id: int) -> bool:
        with self._lock:
            return bool(self._by_user.get(user_id))

    def allow_typing_event(self, connection: ActiveConnection) -> bool:
        now = time.monotonic()
        with self._lock:
            previous = self._typing_received_at.get(connection, 0)
            if now - previous < TYPING_RATE_SECONDS:
                return False
            self._typing_received_at[connection] = now
            return True

    async def typing_event(
        self,
        connection: ActiveConnection,
        conversation_id: int,
        participant_ids: tuple[int, ...],
        is_typing: bool,
    ) -> None:
        key = (conversation_id, connection.user_id)
        now = time.monotonic()
        should_broadcast = False
        with self._lock:
            state = self._typing.get(key)
            if is_typing:
                state = state or TypingState(participant_ids)
                state.participants = participant_ids
                state.sources[connection] = now + TYPING_TTL_SECONDS
                self._typing[key] = state
                task = self._typing_tasks.pop(key, None)
                if task is not None:
                    task.cancel()
                self._typing_tasks[key] = asyncio.create_task(self._expire_typing(key))
                # Refresh active indicators when throttled heartbeats extend TTL.
                should_broadcast = True
            elif state and connection in state.sources:
                state.sources.pop(connection, None)
                if not state.sources:
                    self._typing.pop(key, None)
                    task = self._typing_tasks.pop(key, None)
                    if task is not None:
                        task.cancel()
                    should_broadcast = True
                else:
                    should_broadcast = False
        if should_broadcast:
            await self.broadcast(
                participant_ids,
                {
                    "type": "typing.updated",
                    "data": {
                        "conversation_id": conversation_id,
                        "user_id": connection.user_id,
                        "is_typing": is_typing,
                        "expires_in": TYPING_TTL_SECONDS,
                    },
                },
            )

    async def _expire_typing(self, key: tuple[int, int]) -> None:
        current_task = asyncio.current_task()
        try:
            while True:
                with self._lock:
                    state = self._typing.get(key)
                    if state is None:
                        return
                    expiry = min(state.sources.values(), default=0)
                    delay = max(0, expiry - time.monotonic())
                await asyncio.sleep(delay)
                with self._lock:
                    state = self._typing.get(key)
                    if state is None:
                        return
                    now = time.monotonic()
                    state.sources = {
                        source: expires
                        for source, expires in state.sources.items()
                        if expires > now
                    }
                    if state.sources:
                        continue
                    self._typing.pop(key, None)
                    if self._typing_tasks.get(key) is current_task:
                        self._typing_tasks.pop(key, None)
                    participants = state.participants
                await self.broadcast(
                    participants,
                    {
                        "type": "typing.updated",
                        "data": {
                            "conversation_id": key[0],
                            "user_id": key[1],
                            "is_typing": False,
                            "expires_in": 0,
                        },
                    },
                )
                return
        finally:
            with self._lock:
                if self._typing_tasks.get(key) is current_task:
                    self._typing_tasks.pop(key, None)

    async def clear_typing_for_connection(
        self, connection: ActiveConnection, *, broadcast: bool = True
    ) -> None:
        notifications: list[tuple[tuple[int, ...], int, int]] = []
        with self._lock:
            self._typing_received_at.pop(connection, None)
            for key, state in tuple(self._typing.items()):
                if connection not in state.sources:
                    continue
                state.sources.pop(connection, None)
                if state.sources:
                    continue
                self._typing.pop(key, None)
                task = self._typing_tasks.pop(key, None)
                if task is not None:
                    task.cancel()
                notifications.append((state.participants, key[0], key[1]))
        if broadcast:
            for participants, conversation_id, user_id in notifications:
                await self.broadcast(
                    participants,
                    {
                        "type": "typing.updated",
                        "data": {
                            "conversation_id": conversation_id,
                            "user_id": user_id,
                            "is_typing": False,
                            "expires_in": 0,
                        },
                    },
                )

    async def clear_conversation_typing(self, conversation_id: int) -> None:
        notifications: list[tuple[tuple[int, ...], int]] = []
        with self._lock:
            for key, state in tuple(self._typing.items()):
                if key[0] != conversation_id:
                    continue
                self._typing.pop(key, None)
                task = self._typing_tasks.pop(key, None)
                if task is not None:
                    task.cancel()
                notifications.append((state.participants, key[1]))
        for participants, user_id in notifications:
            await self.broadcast(
                participants,
                {
                    "type": "typing.updated",
                    "data": {
                        "conversation_id": conversation_id,
                        "user_id": user_id,
                        "is_typing": False,
                        "expires_in": 0,
                    },
                },
            )

    async def shutdown(self) -> None:
        running_loop = asyncio.get_running_loop()
        tasks_to_cancel: list[asyncio.Task[None]] = []
        connections_to_close: list[ActiveConnection] = []
        with self._lock:
            for key, task in tuple(self._typing_tasks.items()):
                if task.get_loop() is running_loop:
                    self._typing_tasks.pop(key, None)
                    self._typing.pop(key, None)
                    if not task.done():
                        task.cancel()
                    tasks_to_cancel.append(task)
            for user_id, active in tuple(self._by_user.items()):
                matching = [
                    conn
                    for conn in active
                    if conn.loop is None or conn.loop is running_loop
                ]
                for conn in matching:
                    conn.closing_for_shutdown = True
                    active.discard(conn)
                    self._total_connections = max(0, self._total_connections - 1)
                    self._typing_received_at.pop(conn, None)
                    for key, state in tuple(self._typing.items()):
                        state.sources.pop(conn, None)
                        if not state.sources:
                            self._typing.pop(key, None)
                    connections_to_close.append(conn)
                if not active:
                    self._by_user.pop(user_id, None)

        if tasks_to_cancel:
            await asyncio.gather(*tasks_to_cancel, return_exceptions=True)

        for conn in connections_to_close:
            await self._close_websocket(conn, code=1001, reason="Server shutting down.")

    async def disconnect_user(
        self,
        user_id: int,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        code: int = 4401,
        reason: str = "Account deleted.",
    ) -> None:
        with self._lock:
            connections = list(self._by_user.get(user_id, ()))
        for conn in connections:
            await disconnect_connection(conn, session_factory)
            await self._close_websocket(conn, code=code, reason=reason)

    async def broadcast(
        self, participant_ids: tuple[int, ...], event: dict[str, object]
    ) -> None:
        with self._lock:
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
                if isinstance(result, asyncio.CancelledError):
                    raise result
                await disconnect_connection(
                    connection, connection.session_factory or AsyncSessionLocal
                )
                await self._close_websocket(
                    connection,
                    code=1011,
                    reason="Message delivery connection failed.",
                )

    async def _close_websocket(
        self, connection: ActiveConnection, *, code: int, reason: str
    ) -> None:
        try:
            running_loop = asyncio.get_running_loop()
            if connection.loop is not None and connection.loop is not running_loop:
                if connection.loop.is_closed():
                    return
                future = asyncio.run_coroutine_threadsafe(
                    connection.websocket.close(code=code, reason=reason),
                    connection.loop,
                )
                await asyncio.wait_for(asyncio.wrap_future(future), timeout=1)
            else:
                await asyncio.wait_for(
                    connection.websocket.close(code=code, reason=reason),
                    timeout=1,
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def _send_on_loop(
        self, connection: ActiveConnection, event: dict[str, object]
    ) -> None:
        connection.bind_current_loop()
        assert connection.send_lock is not None
        async with connection.send_lock:
            await asyncio.wait_for(connection.websocket.send_json(event), timeout=5)

    async def _send(
        self, connection: ActiveConnection, event: dict[str, object]
    ) -> None:
        if len(json.dumps(event, ensure_ascii=False).encode("utf-8")) > MAX_EVENT_BYTES:
            raise ValueError("WebSocket event is too large.")
        running_loop = asyncio.get_running_loop()
        if connection.loop is not None and connection.loop is not running_loop:
            if connection.loop.is_closed():
                raise RuntimeError("WebSocket event loop is closed.")
            future = asyncio.run_coroutine_threadsafe(
                self._send_on_loop(connection, event), connection.loop
            )
            try:
                await asyncio.wait_for(asyncio.wrap_future(future), timeout=5)
            except BaseException:
                future.cancel()
                raise
            return
        await self._send_on_loop(connection, event)


connection_manager = ConnectionManager()


async def _presence_observers(
    session_factory: async_sessionmaker[AsyncSession], user_id: int
) -> tuple[int, ...]:
    async with session_factory() as session:
        conversation_ids = (
            select(Conversation.id)
            .join(
                ConversationMember,
                ConversationMember.conversation_id == Conversation.id,
            )
            .where(
                Conversation.type == "direct",
                ConversationMember.user_id == user_id,
                ConversationMember.left_at.is_(None),
                Conversation.message_request_status == "accepted",
            )
        )
        return tuple(
            await session.scalars(
                select(ConversationMember.user_id)
                .join(User, User.id == ConversationMember.user_id)
                .where(
                    ConversationMember.conversation_id.in_(conversation_ids),
                    ConversationMember.user_id != user_id,
                    ConversationMember.left_at.is_(None),
                    User.deleted_at.is_(None),
                )
                .distinct()
            )
        )


async def publish_presence(
    user_id: int,
    online: bool,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    last_seen_at: str | None = None,
) -> None:
    if online and not await connection_manager.is_online(user_id):
        return
    if not online and await connection_manager.is_online(user_id):
        return
    observers = await _presence_observers(session_factory, user_id)
    await connection_manager.broadcast(
        observers,
        {
            "type": "presence.updated",
            "data": {
                "user_id": user_id,
                "online": online,
                "last_seen_at": last_seen_at,
            },
        },
    )


async def disconnect_connection(
    connection: ActiveConnection,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    became_offline = await connection_manager.remove(connection)
    await connection_manager.clear_typing_for_connection(connection)
    if not became_offline or await connection_manager.is_online(connection.user_id):
        return
    last_seen_at = utc_now()
    try:
        async with session_factory() as session:
            user = await session.get(User, connection.user_id)
            if user is None:
                return
            user.last_seen_at = last_seen_at
            await session.commit()
    except Exception:
        await publish_presence(
            connection.user_id, False, session_factory, last_seen_at=None
        )
        return
    await publish_presence(
        connection.user_id,
        False,
        session_factory,
        last_seen_at=last_seen_at.isoformat() + "Z",
    )


async def _conversation_participants(
    session_factory: async_sessionmaker[AsyncSession],
    conversation_id: int,
    user_id: int,
    *,
    accepted_only: bool = False,
) -> tuple[int, ...] | None:
    async with session_factory() as session:
        conversation = await session.scalar(
            select(Conversation)
            .join(
                ConversationMember,
                ConversationMember.conversation_id == Conversation.id,
            )
            .where(
                Conversation.id == conversation_id,
                ConversationMember.user_id == user_id,
                ConversationMember.left_at.is_(None),
                (
                    or_(
                        Conversation.type == "group",
                        Conversation.message_request_status == "accepted",
                    )
                    if accepted_only
                    else or_(
                        Conversation.type == "group",
                        Conversation.message_request_status.is_(None),
                        Conversation.message_request_status == "accepted",
                    )
                ),
            )
        )
        if conversation is None:
            return None
        return tuple(
            await session.scalars(
                select(ConversationMember.user_id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.left_at.is_(None),
                )
            )
        )


async def _send_presence_snapshot(
    connection: ActiveConnection,
    conversation_id: int,
    session_factory: async_sessionmaker[AsyncSession],
) -> bool:
    participants = await _conversation_participants(
        session_factory, conversation_id, connection.user_id, accepted_only=True
    )
    if participants is None:
        return False
    other_ids = [user_id for user_id in participants if user_id != connection.user_id]
    async with session_factory() as session:
        users = (
            await session.scalars(
                select(User).where(User.id.in_(other_ids), User.deleted_at.is_(None))
            )
        ).all()
    for user in users:
        online = await connection_manager.is_online(user.id)
        await connection_manager._send(
            connection,
            {
                "type": "presence.updated",
                "data": {
                    "user_id": user.id,
                    "online": online,
                    "last_seen_at": (
                        None
                        if online or user.last_seen_at is None
                        else user.last_seen_at.isoformat() + "Z"
                    ),
                },
            },
        )
    return True


async def _handle_typing(
    connection: ActiveConnection,
    conversation_id: int,
    is_typing: bool,
    session_factory: async_sessionmaker[AsyncSession],
) -> bool:
    if is_typing and not connection_manager.allow_typing_event(connection):
        return True
    participants = await _conversation_participants(
        session_factory, conversation_id, connection.user_id, accepted_only=True
    )
    if participants is None:
        return False
    await connection_manager.typing_event(
        connection,
        conversation_id,
        tuple(user_id for user_id in participants if user_id != connection.user_id),
        is_typing,
    )
    return True


async def _session_is_active(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    session_id: UUID,
) -> bool:
    async with session_factory() as session:
        record = await session.scalar(
            select(Session)
            .join(User, User.id == Session.user_id)
            .where(Session.id == session_id, User.deleted_at.is_(None))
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
        session_factory=factory,
    )
    connection.bind_current_loop()
    assert connection.send_lock is not None
    try:
        async with connection.send_lock:
            registered, became_online = await connection_manager.register(connection)
            if not registered:
                await websocket.close(code=4429, reason="Connection limit reached.")
                return None
            await websocket.send_json({"type": "authenticated"})
    except Exception:
        await disconnect_connection(connection, factory)
        await websocket.close(code=1011, reason="Connection setup failed.")
        return None
    if became_online:
        await publish_presence(connection.user_id, True, factory)
    return connection


async def serve_authenticated_connection(
    connection: ActiveConnection,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    factory = session_factory or AsyncSessionLocal
    last_activity = time.monotonic()
    try:
        while True:
            frame = ""
            with anyio.move_on_after(SESSION_RECHECK_SECONDS):
                frame = await connection.websocket.receive_text()
            if frame:
                last_activity = time.monotonic()
            elif time.monotonic() - last_activity >= CONNECTION_IDLE_TIMEOUT_SECONDS:
                await connection.websocket.close(
                    code=1001, reason="Connection heartbeat timed out."
                )
                return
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
                if not isinstance(data, dict):
                    await connection.websocket.close(code=1008, reason="Invalid event.")
                    return
                if data == {"type": "ping"}:
                    connection.bind_current_loop()
                    assert connection.send_lock is not None
                    async with connection.send_lock:
                        await connection.websocket.send_json({"type": "pong"})
                    continue
                event_type = data.get("type")
                conversation_id = data.get("conversation_id")
                if (
                    not isinstance(conversation_id, int)
                    or isinstance(conversation_id, bool)
                    or conversation_id <= 0
                ):
                    await connection.websocket.close(
                        code=1008, reason="Unsupported event."
                    )
                    return
                if event_type == "presence.subscribe" and set(data) == {
                    "type",
                    "conversation_id",
                }:
                    if not await _send_presence_snapshot(
                        connection, conversation_id, factory
                    ):
                        await connection.websocket.close(
                            code=1008,
                            reason="Conversation subscription is not allowed.",
                        )
                        return
                    continue
                if event_type in {"typing.start", "typing.stop"} and set(data) == {
                    "type",
                    "conversation_id",
                }:
                    if not await _handle_typing(
                        connection,
                        conversation_id,
                        event_type == "typing.start",
                        factory,
                    ):
                        await connection.websocket.close(
                            code=1008, reason="Typing event is not allowed."
                        )
                        return
                    continue
                await connection.websocket.close(code=1008, reason="Unsupported event.")
                return
    except WebSocketDisconnect:
        return
    finally:
        with anyio.move_on_after(5, shield=True):
            if connection.closing_for_shutdown:
                await connection_manager.remove(connection)
                await connection_manager.clear_typing_for_connection(
                    connection, broadcast=False
                )
            else:
                await disconnect_connection(connection, factory)
