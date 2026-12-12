from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.conversations.schemas import (
    ConversationResponse,
    DirectConversationCreate,
)
from app.features.conversations.service import (
    ConversationOperationError,
    create_or_get_direct_conversation,
    get_conversation,
    list_conversations,
    update_message_request,
)

router = APIRouter(prefix="/conversations", tags=["Conversations"])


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
        return await update_message_request(session, auth, conversation_id, action)
    except ConversationOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error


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
