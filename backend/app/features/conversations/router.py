from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
    require_trusted_origin,
)
from app.features.conversations.avatars import (
    STAGED_GROUP_AVATAR_TTL_SECONDS,
    group_avatar_ticket_store,
    remove_group_avatar_file,
    resolve_group_avatar_storage_path,
    write_group_avatar_file,
)
from app.features.conversations.schemas import (
    ConversationParticipantResponse,
    ConversationResponse,
    DirectConversationCreate,
    GroupAvatarUploadTicketRequest,
    GroupAvatarUploadTicketResponse,
    GroupConversationCreate,
    GroupMemberAdd,
    GroupNameUpdate,
    ReadAllConversationsResponse,
    StagedGroupAvatarResponse,
)
from app.features.conversations.service import (
    ConversationOperationError,
    add_group_members,
    authorize_group_avatar_read,
    clear_conversation,
    create_group_conversation,
    create_or_get_direct_conversation,
    ensure_group_avatar_admin,
    get_conversation,
    leave_group,
    list_conversations,
    read_all_conversations,
    remove_group_member,
    save_group_custom_avatar,
    unblock_conversation,
    update_group_name,
    update_message_request,
    verify_active_session,
)
from app.features.messages.realtime import connection_manager
from app.features.users.avatars import (
    AvatarTicketRateLimitError,
    AvatarValidationError,
    process_and_sanitize_avatar,
    validate_declared_avatar_upload,
)

router = APIRouter(prefix="/conversations", tags=["Conversations"])
NO_STORE_HEADERS = {"Cache-Control": "no-store"}


async def _group_error_call(operation, *args, **kwargs):
    try:
        return await operation(*args, **kwargs)
    except ConversationOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error


@router.post("/groups", response_model=ConversationResponse, status_code=201)
async def post_group_conversation(
    payload: GroupConversationCreate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    result = await _group_error_call(create_group_conversation, session, auth, payload)
    await connection_manager.broadcast(
        tuple(member.id for member in result.participants),
        {"type": "conversation.updated", "data": {"conversation_id": result.id}},
    )
    return result


@router.post("/groups/avatar/ticket", response_model=GroupAvatarUploadTicketResponse)
async def create_group_create_avatar_ticket(
    payload: GroupAvatarUploadTicketRequest,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> GroupAvatarUploadTicketResponse:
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
        ticket = await group_avatar_ticket_store.issue_upload_ticket(
            purpose="group_create",
            user_id=auth.user.id,
            session_id=auth.session.id,
            conversation_id=None,
            content_type=canonical_type,
            size_bytes=payload.size_bytes,
        )
    except AvatarTicketRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many group photo upload attempts. Try again shortly.",
            headers={**NO_STORE_HEADERS, "Retry-After": "60"},
        ) from exc

    return GroupAvatarUploadTicketResponse(
        upload_ticket=ticket,
        max_bytes=settings.max_avatar_bytes,
    )


@router.post(
    "/groups/avatar",
    response_model=StagedGroupAvatarResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def upload_staged_group_avatar(
    request: Request,
    response: Response,
    upload_ticket: str | None = Header(default=None, alias="X-Upload-Ticket"),
    session: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> StagedGroupAvatarResponse:
    response.headers["Cache-Control"] = "no-store"
    if not upload_ticket:
        raise HTTPException(
            status_code=401,
            detail="Upload ticket is required.",
            headers=NO_STORE_HEADERS,
        )
    ticket_data = await group_avatar_ticket_store.consume_upload_ticket(
        upload_ticket,
        expected_purpose="group_create",
        expected_conversation_id=None,
    )
    if ticket_data is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired upload ticket.",
            headers=NO_STORE_HEADERS,
        )

    await _group_error_call(
        verify_active_session,
        session,
        user_id=ticket_data.user_id,
        session_id=ticket_data.session_id,
    )

    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        total_bytes += len(chunk)
        if total_bytes > settings.max_avatar_bytes:
            limit_mb = settings.max_avatar_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"Group photo exceeds the {limit_mb} MB limit.",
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
        write_group_avatar_file(settings.avatar_upload_dir, avatar_id, processed)
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    try:
        staged_token = await group_avatar_ticket_store.register_staged_upload(
            user_id=ticket_data.user_id,
            session_id=ticket_data.session_id,
            avatar_id=avatar_id,
            avatar_dir=settings.avatar_upload_dir,
        )
    except AvatarTicketRateLimitError as exc:
        remove_group_avatar_file(settings.avatar_upload_dir, avatar_id)
        raise HTTPException(
            status_code=429,
            detail="Too many staged group photo uploads. Try again shortly.",
            headers={**NO_STORE_HEADERS, "Retry-After": "60"},
        ) from exc
    except Exception:
        remove_group_avatar_file(settings.avatar_upload_dir, avatar_id)
        raise

    return StagedGroupAvatarResponse(
        staged_avatar_token=staged_token,
        expires_in=STAGED_GROUP_AVATAR_TTL_SECONDS,
    )


@router.get("/avatars/{avatar_id}")
async def get_custom_group_avatar(
    avatar_id: str,
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> FileResponse:
    try:
        authorized = await authorize_group_avatar_read(session, auth.user.id, avatar_id)
        if not authorized:
            raise HTTPException(
                status_code=404,
                detail="Group avatar not found.",
                headers=NO_STORE_HEADERS,
            )
        file_path = resolve_group_avatar_storage_path(
            settings.avatar_upload_dir, avatar_id
        )
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Group avatar not found.",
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


@router.post("/read-all", response_model=ReadAllConversationsResponse)
async def post_read_all_conversations(
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ReadAllConversationsResponse:
    response.headers["Cache-Control"] = "no-store"
    outcome = await _group_error_call(read_all_conversations, session, auth)
    for participant_ids, receipt in outcome.broadcasts:
        await connection_manager.broadcast(
            participant_ids,
            {"type": "receipt.updated", "data": receipt.model_dump(mode="json")},
        )
    return outcome.response


@router.post("/{conversation_id}/members", response_model=ConversationResponse)
async def post_group_members(
    conversation_id: int,
    payload: GroupMemberAdd,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    result = await _group_error_call(
        add_group_members, session, auth, conversation_id, payload.member_ids
    )
    await connection_manager.broadcast(
        tuple(member.id for member in result.participants),
        {"type": "conversation.updated", "data": {"conversation_id": result.id}},
    )
    return result


@router.delete(
    "/{conversation_id}/members/{member_id}", response_model=ConversationResponse
)
async def delete_group_member(
    conversation_id: int,
    member_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    result, participant_ids = await _group_error_call(
        remove_group_member, session, auth, conversation_id, member_id
    )
    await connection_manager.clear_conversation_typing(conversation_id)
    await connection_manager.broadcast(
        participant_ids,
        {"type": "conversation.updated", "data": {"conversation_id": conversation_id}},
    )
    return result


@router.post("/{conversation_id}/leave", status_code=204)
async def post_leave_group(
    conversation_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> Response:
    response.headers["Cache-Control"] = "no-store"
    participant_ids = await _group_error_call(
        leave_group, session, auth, conversation_id
    )
    await connection_manager.clear_conversation_typing(conversation_id)
    await connection_manager.broadcast(
        participant_ids,
        {"type": "conversation.updated", "data": {"conversation_id": conversation_id}},
    )
    response.status_code = 204
    return response


@router.post(
    "/{conversation_id}/avatar/ticket",
    response_model=GroupAvatarUploadTicketResponse,
)
async def create_group_avatar_upload_ticket(
    conversation_id: int,
    payload: GroupAvatarUploadTicketRequest,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> GroupAvatarUploadTicketResponse:
    response.headers["Cache-Control"] = "no-store"
    await _group_error_call(ensure_group_avatar_admin, session, auth, conversation_id)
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
        ticket = await group_avatar_ticket_store.issue_upload_ticket(
            purpose="group_update",
            user_id=auth.user.id,
            session_id=auth.session.id,
            conversation_id=conversation_id,
            content_type=canonical_type,
            size_bytes=payload.size_bytes,
            name=payload.name,
        )
    except AvatarTicketRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many group photo upload attempts. Try again shortly.",
            headers={**NO_STORE_HEADERS, "Retry-After": "60"},
        ) from exc

    return GroupAvatarUploadTicketResponse(
        upload_ticket=ticket,
        max_bytes=settings.max_avatar_bytes,
    )


@router.post(
    "/{conversation_id}/avatar",
    response_model=ConversationResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def upload_group_custom_avatar(
    conversation_id: int,
    request: Request,
    response: Response,
    upload_ticket: str | None = Header(default=None, alias="X-Upload-Ticket"),
    session: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    if not upload_ticket:
        raise HTTPException(
            status_code=401,
            detail="Upload ticket is required.",
            headers=NO_STORE_HEADERS,
        )
    ticket_data = await group_avatar_ticket_store.consume_upload_ticket(
        upload_ticket,
        expected_purpose="group_update",
        expected_conversation_id=conversation_id,
    )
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
                detail=f"Group photo exceeds the {limit_mb} MB limit.",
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
        write_group_avatar_file(settings.avatar_upload_dir, avatar_id, processed)
    except AvatarValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=NO_STORE_HEADERS,
        ) from exc

    try:
        result, participant_ids = await save_group_custom_avatar(
            session,
            user_id=ticket_data.user_id,
            session_id=ticket_data.session_id,
            conversation_id=conversation_id,
            avatar_id=avatar_id,
            name=ticket_data.name,
            avatar_upload_dir=settings.avatar_upload_dir,
        )
    except (ConversationOperationError, AvatarValidationError) as error:
        remove_group_avatar_file(settings.avatar_upload_dir, avatar_id)
        raise HTTPException(
            status_code=error.status_code,
            detail=error.detail,
            headers=NO_STORE_HEADERS,
        ) from error
    except Exception:
        remove_group_avatar_file(settings.avatar_upload_dir, avatar_id)
        raise

    await connection_manager.broadcast(
        participant_ids,
        {"type": "conversation.updated", "data": {"conversation_id": conversation_id}},
    )
    return result


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def patch_group_conversation(
    conversation_id: int,
    payload: GroupNameUpdate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    result = await _group_error_call(
        update_group_name,
        session,
        auth,
        conversation_id,
        payload.name,
        payload.avatar_url,
        "avatar_url" in payload.model_fields_set,
        avatar_upload_dir=settings.avatar_upload_dir,
    )
    await connection_manager.broadcast(
        tuple(member.id for member in result.participants),
        {"type": "conversation.updated", "data": {"conversation_id": result.id}},
    )
    return result


@router.post("/{conversation_id}/request/{action}", response_model=ConversationResponse)
async def post_message_request_action(
    conversation_id: int,
    action: str,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        result = await update_message_request(session, auth, conversation_id, action)
    except ConversationOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error
    await connection_manager.clear_conversation_typing(result.id)
    await connection_manager.broadcast(
        tuple(participant.id for participant in result.participants),
        {"type": "conversation.updated", "data": {"conversation_id": result.id}},
    )
    return result


@router.post("/{conversation_id}/unblock", response_model=ConversationResponse)
async def post_unblock_conversation(
    conversation_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    result, changed = await _group_error_call(
        unblock_conversation, session, auth, conversation_id
    )
    if changed:
        await connection_manager.clear_conversation_typing(result.id)
        await connection_manager.broadcast(
            tuple(participant.id for participant in result.participants),
            {"type": "conversation.updated", "data": {"conversation_id": result.id}},
        )
    return result


@router.post("/{conversation_id}/clear", response_model=ConversationResponse)
async def post_clear_conversation(
    conversation_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    result = await _group_error_call(clear_conversation, session, auth, conversation_id)
    await connection_manager.broadcast(
        (auth.user.id,),
        {"type": "conversation.updated", "data": {"conversation_id": result.id}},
    )
    return result


@router.post("/direct", response_model=ConversationResponse)
async def post_direct_conversation(
    payload: DirectConversationCreate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await create_or_get_direct_conversation(
            session, auth, payload.participant_user_id
        )
    except ConversationOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error


@router.get("", response_model=list[ConversationResponse])
async def get_conversations(
    response: Response,
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[ConversationResponse]:
    response.headers["Cache-Control"] = "no-store"
    return await list_conversations(session, auth.user.id)


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation_by_id(
    conversation_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ConversationResponse:
    response.headers["Cache-Control"] = "no-store"
    conversation = await get_conversation(session, auth.user.id, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


@router.get(
    "/{conversation_id}/members",
    response_model=list[ConversationParticipantResponse],
)
async def get_group_members(
    conversation_id: int,
    response: Response,
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[ConversationParticipantResponse]:
    response.headers["Cache-Control"] = "no-store"
    conversation = await get_conversation(session, auth.user.id, conversation_id)
    if conversation is None or conversation.type != "group":
        raise HTTPException(status_code=404, detail="Group not found.")
    return conversation.participants
