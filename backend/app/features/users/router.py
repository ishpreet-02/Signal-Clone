# ruff: noqa: B008

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.connection import AsyncSessionLocal, get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.auth.websocket_tickets import ticket_store
from app.features.messages.attachments import attachment_ticket_store
from app.features.messages.realtime import connection_manager
from app.features.users.schemas import (
    AccountDeleteRequest,
    DeleteAccountChallengeResponse,
    ProfileResponse,
    ProfileUpdate,
)
from app.features.users.service import (
    UserOperationError,
    create_delete_challenge,
    delete_account,
    profile_response,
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
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    return await update_profile(session, auth.user, update)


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

    await ticket_store.revoke_user(outcome.deleted_user_id)
    await attachment_ticket_store.revoke_user(outcome.deleted_user_id)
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
