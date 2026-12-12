from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import jwt

from app.core.config import Settings


class AuthenticationConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    session_id: UUID


def require_auth_configuration(settings: Settings) -> str:
    key = settings.jwt_secret_key
    if len(key.encode("utf-8")) < 32 or not key.strip():
        raise AuthenticationConfigurationError("JWT signing key is not configured.")
    if settings.app_env == "production" and not settings.auth_cookie_secure:
        raise AuthenticationConfigurationError("Secure cookies required in production.")
    return key


def create_token(
    *,
    user_id: int,
    session_id: UUID,
    issued_at: datetime,
    expires_at: datetime,
    settings: Settings,
) -> str:
    key = require_auth_configuration(settings)
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": issued_at.replace(tzinfo=UTC),
            "exp": expires_at.replace(tzinfo=UTC),
        },
        key,
        algorithm="HS256",
    )


def decode_token(token: str, settings: Settings) -> TokenClaims:
    key = require_auth_configuration(settings)
    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            options={"require": ["sub", "sid", "iat", "exp"]},
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise jwt.InvalidTokenError("Invalid token claims.") from exc
    if type(payload["iat"]) is not int or type(payload["exp"]) is not int:
        raise jwt.InvalidTokenError("Invalid token timestamps.")
    sub = payload["sub"]
    sid = payload["sid"]
    if not isinstance(sub, str) or not sub.isascii() or not sub.isdecimal():
        raise jwt.InvalidTokenError("Invalid subject.")
    if len(sub) > 19 or int(sub) < 1 or int(sub) > 9223372036854775807:
        raise jwt.InvalidTokenError("Invalid subject.")
    if not isinstance(sid, str):
        raise jwt.InvalidTokenError("Invalid session ID.")
    try:
        session_id = UUID(sid)
    except (ValueError, AttributeError) as exc:
        raise jwt.InvalidTokenError("Invalid session ID.") from exc
    return TokenClaims(user_id=int(sub), session_id=session_id)
