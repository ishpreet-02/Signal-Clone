# ruff: noqa: B008

from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.connection import AsyncSessionLocal, get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
    require_trusted_origin,
)
from app.features.auth.websocket_tickets import ticket_store
from app.features.conversations.avatars import group_avatar_ticket_store
from app.features.messages.attachments import attachment_ticket_store
from app.features.messages.realtime import connection_manager
from app.features.users.avatars import (
    AvatarTicketRateLimitError,
    AvatarValidationError,
    avatar_ticket_store,
    process_and_sanitize_avatar,
    remove_avatar_file,
    resolve_avatar_storage_path,
    validate_declared_avatar_upload,
    write_avatar_file,
)
from app.features.users.schemas import (
    AccountDeleteRequest,
    AvatarUploadTicketRequest,
    AvatarUploadTicketResponse,
    DeleteAccountChallengeResponse,
    ProfileResponse,
    ProfileUpdate,
)
from app.features.users.service import (
    UserOperationError,
    authorize_custom_avatar_read,
    create_delete_challenge,
    delete_account,
    profile_response,
    save_custom_avatar,
    update_profile,
)

router = APIRouter(prefix="/users", tags=["Users"])
NO_STORE_HEADERS = {"Cache-Control": "no-store"}


@router.get("/me", response_model=ProfileResponse)
async def get_profile(
    response: Response,
    auth: AuthenticationContext = Depends(get_current_authentication),
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    return profile_response(auth.user)


@router.patch("/me", response_model=ProfileResponse)
async def patch_profile(
    update: ProfileUpdate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        outcome = await update_profile(
            session,
            auth,
            update,
            avatar_upload_dir=settings.avatar_upload_dir,
        )
    except UserOperationError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
            headers={**NO_STORE_HEADERS, **error.headers},
        ) from error

    for conversation_id, participant_ids in outcome.affected_conversations:
        await connection_manager.broadcast(
            participant_ids,
            {
                "type": "conversation.updated",
                "data": {"conversation_id": conversation_id},
            },
        )
    return outcome.profile


@router.post("/me/avatar/ticket", response_model=AvatarUploadTicketResponse)
async def create_avatar_upload_ticket(
    payload: AvatarUploadTicketRequest,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),
    settings: Settings = Depends(get_settings),
) -> AvatarUploadTicketResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        canonical_type = validate_declared_avatar_upload(
            payload.content_type,
            payload.size_bytes,
            max_bytes=settings.max_avatar_bytes,
        )
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    try:
        ticket = await avatar_ticket_store.issue_upload_ticket(
            user_id=auth.user.id,
            session_id=auth.session.id,
            content_type=canonical_type,
            size_bytes=payload.size_bytes,
            display_name=payload.display_name,
        )
    except AvatarTicketRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many avatar upload attempts. Try again shortly.",
            headers={**NO_STORE_HEADERS, "Retry-After": "60"},
        ) from exc

    return AvatarUploadTicketResponse(
        upload_ticket=ticket,
        max_bytes=settings.max_avatar_bytes,
    )


@router.post(
    "/me/avatar",
    response_model=ProfileResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def upload_custom_avatar(
    request: Request,
    response: Response,
    upload_ticket: str | None = Header(default=None, alias="X-Upload-Ticket"),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    if not upload_ticket:
        raise HTTPException(
            status_code=401,
            detail="Upload ticket is required.",
            headers=NO_STORE_HEADERS,
        )
    ticket_data = await avatar_ticket_store.consume_upload_ticket(upload_ticket)
    if ticket_data is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired upload ticket.",
            headers=NO_STORE_HEADERS,
        )

    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        total_bytes += len(chunk)
        if total_bytes > settings.max_avatar_bytes:
            limit_mb = settings.max_avatar_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"Profile photo exceeds the {limit_mb} MB limit.",
                headers=NO_STORE_HEADERS,
            )
        chunks.append(chunk)
    raw_bytes = b"".join(chunks)

    try:
        processed = process_and_sanitize_avatar(
            raw_bytes,
            declared_content_type=ticket_data.content_type,
            max_bytes=settings.max_avatar_bytes,
        )
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    avatar_id = uuid4().hex
    try:
        write_avatar_file(settings.avatar_upload_dir, avatar_id, processed)
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    try:
        outcome = await save_custom_avatar(
            session,
            user_id=ticket_data.user_id,
            session_id=ticket_data.session_id,
            avatar_id=avatar_id,
            display_name=ticket_data.display_name,
            avatar_upload_dir=settings.avatar_upload_dir,
        )
    except (UserOperationError, AvatarValidationError) as error:
        remove_avatar_file(settings.avatar_upload_dir, avatar_id)
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
            headers=NO_STORE_HEADERS,
        ) from error
    except Exception:
        remove_avatar_file(settings.avatar_upload_dir, avatar_id)
        raise

    for conversation_id, participant_ids in outcome.affected_conversations:
        await connection_manager.broadcast(
            participant_ids,
            {
                "type": "conversation.updated",
                "data": {"conversation_id": conversation_id},
            },
        )
    return outcome.profile


@router.get("/avatars/{avatar_id}")
async def get_custom_avatar(
    avatar_id: str,
    auth: AuthenticationContext = Depends(get_current_authentication),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    del auth
    try:
        authorized = await authorize_custom_avatar_read(session, avatar_id)
        if not authorized:
            raise HTTPException(
                status_code=404,
                detail="Avatar not found.",
                headers=NO_STORE_HEADERS,
            )
        file_path = resolve_avatar_storage_path(settings.avatar_upload_dir, avatar_id)
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Avatar not found.",
            headers=NO_STORE_HEADERS,
        )

    return FileResponse(
        path=file_path,
        media_type="image/webp",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=31536000, immutable",
        },
    )


@router.post(
    "/me/delete-challenge",
    response_model=DeleteAccountChallengeResponse,
)
async def request_delete_account_challenge(
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DeleteAccountChallengeResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await create_delete_challenge(session, auth, settings)
    except UserOperationError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
            headers={**NO_STORE_HEADERS, **error.headers},
        ) from error


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_current_account(
    payload: AccountDeleteRequest,
    request: Request,
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    try:
        outcome = await delete_account(session, auth, payload, settings)
    except UserOperationError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
            headers={**NO_STORE_HEADERS, **error.headers},
        ) from error

    if outcome.removed_custom_avatar_id is not None:
        remove_avatar_file(settings.avatar_upload_dir, outcome.removed_custom_avatar_id)
    await ticket_store.revoke_user(outcome.deleted_user_id)
    await attachment_ticket_store.revoke_user(outcome.deleted_user_id)
    await avatar_ticket_store.revoke_user(outcome.deleted_user_id)
    await group_avatar_ticket_store.revoke_user(outcome.deleted_user_id)
    session_factory = (
        getattr(request.app.state, "message_session_factory", None) or AsyncSessionLocal
    )
    await connection_manager.disconnect_user(
        outcome.deleted_user_id,
        session_factory,
        code=4401,
        reason="Account deleted.",
    )
    for conversation_id, participant_ids in outcome.affected_conversations:
        await connection_manager.broadcast(
            participant_ids,
            {
                "type": "conversation.updated",
                "data": {"conversation_id": conversation_id},
            },
        )

    response = Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers=NO_STORE_HEADERS,
    )
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response
