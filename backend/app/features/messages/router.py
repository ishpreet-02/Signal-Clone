# ruff: noqa: B008

from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
)
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.time import utc_now
from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
    require_trusted_origin,
    resolve_authentication,
)
from app.features.auth.models import Session
from app.features.messages.attachments import (
    AttachmentTicketRateLimitError,
    AttachmentValidationError,
    attachment_ticket_store,
    remove_storage_file,
    resolve_storage_path,
    safe_content_disposition_filename,
    validate_attachment_bytes,
    write_storage_file,
)
from app.features.messages.realtime import (
    authenticate_websocket,
    connection_manager,
    serve_authenticated_connection,
)
from app.features.messages.schemas import (
    AttachmentDownloadTicketResponse,
    AttachmentUploadTicketRequest,
    AttachmentUploadTicketResponse,
    MessageCreate,
    MessagePage,
    MessageResponse,
    ReceiptAcknowledge,
    ReceiptAcknowledgeResponse,
)
from app.features.messages.service import (
    MessageOperationError,
    acknowledge_receipts,
    authorize_attachment_access,
    current_group_member_ids,
    get_message_page,
    prepare_attachment_upload,
    submit_attachment_message,
    submit_message,
)
from app.features.users.models import User

router = APIRouter(prefix="/conversations", tags=["Messages"])
attachments_router = APIRouter(prefix="/attachments", tags=["Attachments"])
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
    auth: AuthenticationContext = Depends(get_current_authentication),
    session: AsyncSession = Depends(get_db),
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
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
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
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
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


@router.post(
    "/{conversation_id}/attachments/ticket",
    response_model=AttachmentUploadTicketResponse,
)
async def create_attachment_upload_ticket(
    conversation_id: int,
    payload: AttachmentUploadTicketRequest,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AttachmentUploadTicketResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        safe_name, ext, canonical_type, is_image = await prepare_attachment_upload(
            session,
            auth,
            conversation_id,
            payload,
            max_bytes=settings.max_attachment_bytes,
        )
    except MessageOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error

    try:
        ticket = await attachment_ticket_store.issue_upload_ticket(
            user_id=auth.user.id,
            session_id=auth.session.id,
            conversation_id=conversation_id,
            original_filename=safe_name,
            ext=ext,
            content_type=canonical_type,
            is_image=is_image,
            size_bytes=payload.size_bytes,
            client_message_id=payload.client_message_id,
            content=payload.content,
        )
    except AttachmentTicketRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many attachment upload attempts. Try again shortly.",
            headers={"Retry-After": "60"},
        ) from exc

    return AttachmentUploadTicketResponse(
        upload_ticket=ticket,
        max_bytes=settings.max_attachment_bytes,
    )


@router.post(
    "/{conversation_id}/attachments",
    response_model=MessageResponse,
    status_code=201,
    dependencies=[Depends(require_trusted_origin)],
)
async def upload_attachment_message(
    conversation_id: int,
    request: Request,
    response: Response,
    upload_ticket: str | None = Header(default=None, alias="X-Upload-Ticket"),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    response.headers["Cache-Control"] = "no-store"
    if not upload_ticket:
        raise HTTPException(status_code=401, detail="Upload ticket is required.")
    ticket_data = await attachment_ticket_store.consume_upload_ticket(upload_ticket)
    if ticket_data is None or ticket_data.conversation_id != conversation_id:
        raise HTTPException(status_code=401, detail="Invalid or expired upload ticket.")

    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        total_bytes += len(chunk)
        if total_bytes > settings.max_attachment_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Attachment exceeds the "
                    f"{settings.max_attachment_bytes // (1024 * 1024)} MB limit."
                ),
            )
        chunks.append(chunk)
    raw_bytes = b"".join(chunks)

    try:
        canonical_type, is_image = validate_attachment_bytes(
            ticket_data.ext,
            ticket_data.content_type,
            raw_bytes,
            max_bytes=settings.max_attachment_bytes,
        )
    except AttachmentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    storage_key = f"{uuid4().hex}{ticket_data.ext}"
    try:
        write_storage_file(settings.upload_dir, storage_key, raw_bytes)
    except AttachmentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    try:
        submission = await submit_attachment_message(
            session,
            user_id=ticket_data.user_id,
            session_id=ticket_data.session_id,
            conversation_id=conversation_id,
            client_message_id=ticket_data.client_message_id,
            content=ticket_data.content,
            original_filename=ticket_data.original_filename,
            storage_key=storage_key,
            content_type=canonical_type,
            size_bytes=len(raw_bytes),
            is_image=is_image,
            upload_dir=settings.upload_dir,
        )
    except MessageOperationError as error:
        remove_storage_file(settings.upload_dir, storage_key)
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error
    except Exception:
        remove_storage_file(settings.upload_dir, storage_key)
        raise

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


@attachments_router.post(
    "/{attachment_id}/ticket",
    response_model=AttachmentDownloadTicketResponse,
)
async def create_attachment_download_ticket(
    attachment_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
) -> AttachmentDownloadTicketResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        await authorize_attachment_access(session, auth.user.id, attachment_id)
    except MessageOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error

    try:
        ticket = await attachment_ticket_store.issue_download_ticket(
            user_id=auth.user.id,
            session_id=auth.session.id,
            attachment_id=attachment_id,
        )
    except AttachmentTicketRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many attachment requests. Try again shortly.",
            headers={"Retry-After": "60"},
        ) from exc

    return AttachmentDownloadTicketResponse(download_ticket=ticket)


@attachments_router.get("/{attachment_id}/content")
async def download_attachment_content(
    attachment_id: int,
    request: Request,
    ticket: str | None = Query(default=None, min_length=1),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    user_id: int | None = None
    if ticket is not None:
        origin = request.headers.get("origin")
        if origin is not None and (
            origin == "null" or origin not in settings.trusted_origins
        ):
            raise HTTPException(
                status_code=403, detail="Request origin is not allowed."
            )
        ticket_data = await attachment_ticket_store.consume_download_ticket(ticket)
        if ticket_data is None or ticket_data.attachment_id != attachment_id:
            raise HTTPException(
                status_code=401, detail="Invalid or expired attachment ticket."
            )
        db_session = await session.scalar(
            select(Session)
            .join(User, User.id == Session.user_id)
            .where(Session.id == ticket_data.session_id, User.deleted_at.is_(None))
        )
        if (
            db_session is None
            or db_session.user_id != ticket_data.user_id
            or db_session.revoked_at is not None
            or db_session.expires_at <= utc_now()
        ):
            raise HTTPException(status_code=401, detail="Unauthorized.")
        user_id = ticket_data.user_id
    else:
        token = request.cookies.get(settings.auth_cookie_name)
        auth = await resolve_authentication(token, session, settings) if token else None
        if auth is None:
            raise HTTPException(status_code=401, detail="Unauthorized.")
        user_id = auth.user.id

    try:
        attachment = await authorize_attachment_access(session, user_id, attachment_id)
        file_path = resolve_storage_path(settings.upload_dir, attachment.storage_key)
    except (MessageOperationError, AttachmentValidationError) as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found.")

    disposition = "inline" if attachment.is_image else "attachment"
    safe_name = safe_content_disposition_filename(attachment.original_filename)
    return FileResponse(
        path=file_path,
        media_type=attachment.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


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
