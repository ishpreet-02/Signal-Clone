from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.contacts.schemas import (
    ContactCreate,
    ContactResponse,
    ContactUserResponse,
)
from app.features.contacts.service import (
    ContactOperationError,
    add_contact,
    find_registered_user,
    list_contacts,
)

router = APIRouter(tags=["Contacts"])


@router.get("/contacts", response_model=list[ContactResponse])
async def get_contacts(
    response: Response,
    search: str | None = Query(default=None, max_length=100),
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[ContactResponse]:
    response.headers["Cache-Control"] = "no-store"
    return await list_contacts(session, auth.user.id, search)


@router.get("/users/search")
async def search_registered_user(
    response: Response,
    phone_number: str = Query(min_length=3, max_length=16),
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ContactUserResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await find_registered_user(session, phone_number, auth.user.id)
    except ContactOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error


@router.post("/contacts", response_model=ContactResponse)
async def post_contact(
    payload: ContactCreate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ContactResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await add_contact(session, auth, payload.contact_user_id)
    except ContactOperationError as error:
        raise HTTPException(
            status_code=error.status_code, detail=error.detail
        ) from error
