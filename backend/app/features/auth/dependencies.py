from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import AuthenticationConfigurationError, decode_token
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
    if user is None:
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
            status_code=503, detail="Authentication unavailable."
        ) from exc
    if auth is None:
        raise HTTPException(status_code=401, detail="Unauthorized.")
    return auth
