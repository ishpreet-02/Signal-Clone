from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
)
from app.features.users.schemas import ProfileResponse, ProfileUpdate
from app.features.users.service import profile_response, update_profile

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=ProfileResponse)
async def get_profile(
    response: Response,
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    return profile_response(auth.user)


@router.patch("/me", response_model=ProfileResponse)
async def patch_profile(
    update: ProfileUpdate,
    response: Response,
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
    session: AsyncSession = Depends(get_db),  # noqa: B008
) -> ProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    return await update_profile(session, auth.user, update)
