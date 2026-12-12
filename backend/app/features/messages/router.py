from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.messages.realtime import (
    authenticate_websocket,
    connection_manager,
    serve_authenticated_connection,
)
from app.features.messages.schemas import (
    MessageCreate,
    MessagePage,
    MessageResponse,
    ReceiptAcknowledge,
    ReceiptAcknowledgeResponse,
)
from app.features.messages.service import (
    MessageOperationError,
    acknowledge_receipts,
    current_group_member_ids,
    get_message_page,
    submit_message,
)

router = APIRouter(prefix="/conversations", tags=["Messages"])
websocket_router = APIRouter()


@router.get(
    "/{conversation_id}/messages",
    response_model=MessagePage,
    description=(
        "Without a cursor, returns the latest messages. `before_id` returns older "
        "messages with IDs below the cursor; `after_id` returns newer messages "
        "with IDs above it. Use only one cursor. Results are chronological and "
        "limited to 1–100 rows (default 50)."
    ),
)
async def get_messages(
    conversation_id: int,
    response: Response,
    before_id: int | None = Query(default=None, gt=0),
    after_id: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> MessagePage:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await get_message_page(
            session,
            auth.user.id,
            conversation_id,
            limit=limit,
            before_id=before_id,
            after_id=after_id,
        )
    except MessageOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error


@router.post(
    "/{conversation_id}/receipts",
    response_model=ReceiptAcknowledgeResponse,
)
async def post_receipts(
    conversation_id: int,
    payload: ReceiptAcknowledge,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ReceiptAcknowledgeResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        submission = await acknowledge_receipts(
            session,
            auth,
            conversation_id,
            status=payload.status,
            message_ids=payload.message_ids,
        )
    except MessageOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error

    participant_ids = submission.participant_ids
    if submission.is_group:
        participant_ids = await current_group_member_ids(session, conversation_id) or ()
    for receipt in submission.changed_receipts:
        await connection_manager.broadcast(
            participant_ids,
            {"type": "receipt.updated", "data": receipt.model_dump(mode="json")},
        )
    return ReceiptAcknowledgeResponse(receipts=list(submission.receipts))


@router.post(
    "/{conversation_id}/messages",
    response_model=MessageResponse,
    status_code=201,
    description=(
        "Persists a direct message. Reusing the sender's client_message_id with "
        "the same conversation and content returns the original record."
    ),
)
async def post_message(
    conversation_id: int,
    payload: MessageCreate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> MessageResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        submission = await submit_message(
            session,
            auth,
            conversation_id,
            client_message_id=payload.client_message_id,
            content=payload.content,
        )
    except MessageOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error

    message = submission.message
    participant_ids = submission.participant_ids
    if submission.is_group:
        participant_ids = (
            await current_group_member_ids(
                session, conversation_id, as_of=message.created_at
            )
            or ()
        )
    await connection_manager.broadcast(
        participant_ids,
        {"type": "message.created", "data": message.model_dump(mode="json")},
    )
    return message


@websocket_router.websocket("/ws")
async def message_socket(websocket: WebSocket) -> None:
    settings = getattr(websocket.app.state, "message_settings", None) or get_settings()
    session_factory = getattr(websocket.app.state, "message_session_factory", None)
    connection = await authenticate_websocket(
        websocket, settings, session_factory=session_factory
    )
    if connection is None:
        return
    await serve_authenticated_connection(connection, session_factory=session_factory)
