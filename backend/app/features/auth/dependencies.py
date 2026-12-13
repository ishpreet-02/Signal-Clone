from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import (
    AuthenticationConfigurationError,
    decode_token,
    validate_csrf_token,
)
from app.core.time import utc_now
from app.database.connection import get_db
from app.features.auth.models import Session
from app.features.users.models import User


@dataclass(frozen=True)
class AuthenticationContext:
    user: User
    session: Session


async def resolve_authentication(
    token: str, session: AsyncSession, settings: Settings
) -> AuthenticationContext | None:
    try:
        claims = decode_token(token, settings)
    except jwt.InvalidTokenError:
        return None
    db_session = await session.get(Session, claims.session_id)
    if (
        db_session is None
        or db_session.user_id != claims.user_id
        or db_session.revoked_at is not None
        or db_session.expires_at <= utc_now()
    ):
        return None
    user = await session.get(User, claims.user_id)
    if user is None or user.deleted_at is not None:
        return None
    return AuthenticationContext(user=user, session=db_session)


async def get_current_authentication(
    request: Request,
    session: AsyncSession = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthenticationContext:
    token = request.cookies.get(settings.auth_cookie_name)
    try:
        auth = await resolve_authentication(token, session, settings) if token else None
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from exc
    if auth is None:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized.",
            headers={"Cache-Control": "no-store"},
        )
    return auth


def require_trusted_origin(
    origin: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> None:
    if origin is None or origin == "null" or origin not in settings.trusted_origins:
        raise HTTPException(
            status_code=403,
            detail="Request origin is not allowed.",
            headers={"Cache-Control": "no-store"},
        )


async def require_csrf_protection(
    auth: AuthenticationContext = Depends(get_current_authentication),  # noqa: B008
    origin: None = Depends(require_trusted_origin),  # noqa: B008
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> AuthenticationContext:
    try:
        valid = validate_csrf_token(csrf_token or "", auth.session.id, settings)
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from exc
    if not valid:
        raise HTTPException(
            status_code=403,
            detail="Invalid CSRF token.",
            headers={"Cache-Control": "no-store"},
        )
    return auth
