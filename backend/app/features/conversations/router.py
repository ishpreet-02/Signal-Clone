from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.conversations.schemas import (
    ConversationParticipantResponse,
    ConversationResponse,
    DirectConversationCreate,
    GroupConversationCreate,
    GroupMemberAdd,
    GroupNameUpdate,
)
from app.features.conversations.service import (
    ConversationOperationError,
    add_group_members,
    clear_conversation,
    create_group_conversation,
    create_or_get_direct_conversation,
    get_conversation,
    leave_group,
    list_conversations,
    remove_group_member,
    unblock_conversation,
    update_group_name,
    update_message_request,
)
from app.features.messages.realtime import connection_manager

router = APIRouter(prefix="/conversations", tags=["Conversations"])


async def _group_error_call(operation, *args):
    try:
        return await operation(*args)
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


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def patch_group_conversation(
    conversation_id: int,
    payload: GroupNameUpdate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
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
