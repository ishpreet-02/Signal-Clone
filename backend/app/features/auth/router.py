# ruff: noqa: B008

from datetime import timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import (
    AuthenticationConfigurationError,
    create_token,
    csrf_token_for_session,
    require_auth_configuration,
    require_csrf_configuration,
)
from app.core.time import utc_now
from app.database.connection import get_db
from app.features.auth.dependencies import (
    AuthenticationContext,
    get_current_authentication,
    require_csrf_protection,
    require_trusted_origin,
    resolve_authentication,
)
from app.features.auth.models import Session
from app.features.auth.schemas import (
    AuthenticatedUserResponse,
    CSRFTokenResponse,
    OTPRequest,
    OTPRequestResponse,
    OTPVerificationRequest,
    OTPVerificationResponse,
)
from app.features.auth.service import (
    OTPRateLimitError,
    OTPVerificationFailure,
    begin_verification_transaction,
    request_otp,
    revoke_session,
    verify_otp,
)
from app.features.auth.websocket_tickets import TicketRateLimitError, ticket_store
from app.features.users.service import is_profile_complete

router = APIRouter(prefix="/auth", tags=["Authentication"])

NO_STORE_HEADERS = {"Cache-Control": "no-store"}


@router.post(
    "/request-otp",
    response_model=OTPRequestResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def request_otp_endpoint(
    payload: OTPRequest,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    try:
        challenge = await request_otp(
            session,
            phone_number=payload.phone_number,
            settings=settings,
        )
    except OTPRateLimitError as error:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": error.detail},
            headers={**NO_STORE_HEADERS, "Retry-After": str(error.retry_after)},
        )

    return JSONResponse(
        content=OTPRequestResponse(
            challenge_id=challenge.id,
            expires_in=settings.otp_expire_minutes * 60,
            resend_after=settings.otp_resend_cooldown_seconds,
            message="Verification code requested.",
        ).model_dump(mode="json"),
        headers=NO_STORE_HEADERS,
    )


@router.post(
    "/verify-otp",
    response_model=OTPVerificationResponse,
    dependencies=[Depends(require_trusted_origin)],
)
async def verify_otp_endpoint(
    payload: OTPVerificationRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(status_code=415, detail="JSON content is required.")
    try:
        require_auth_configuration(settings)
        # Validate before changing the challenge or creating a session.
        require_csrf_configuration(settings)
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503, detail="Authentication unavailable."
        ) from exc

    try:
        await begin_verification_transaction(session)
        result = await verify_otp(
            session,
            challenge_id=payload.challenge_id,
            otp=payload.otp,
            settings=settings,
        )
        if result.failure is not None:
            await session.commit()
            status_codes = {
                OTPVerificationFailure.UNKNOWN_CHALLENGE: 404,
                OTPVerificationFailure.EXPIRED_CHALLENGE: 400,
                OTPVerificationFailure.CONSUMED_CHALLENGE: 400,
                OTPVerificationFailure.INCORRECT_OTP: 400,
                OTPVerificationFailure.MAX_ATTEMPTS_REACHED: 429,
            }
            return JSONResponse(
                status_code=status_codes[result.failure],
                content={"detail": "Verification failed."},
                headers=NO_STORE_HEADERS,
            )

        if result.user is None:
            raise RuntimeError("Verification returned no user.")
        old_token = request.cookies.get(settings.auth_cookie_name)
        if old_token:
            old_auth = await resolve_authentication(old_token, session, settings)
            if old_auth is not None:
                old_auth.session.revoked_at = utc_now()

        now = utc_now().replace(microsecond=0)
        expires_at = now + timedelta(minutes=settings.jwt_expire_minutes)
        db_session = Session(id=uuid4(), user_id=result.user.id, expires_at=expires_at)
        session.add(db_session)
        await session.flush()
        token = create_token(
            user_id=result.user.id,
            session_id=db_session.id,
            issued_at=now,
            expires_at=expires_at,
            settings=settings,
        )
        csrf_token = csrf_token_for_session(db_session.id, settings)
        response_data = OTPVerificationResponse(
            is_new_user=result.account_created,
            profile_complete=is_profile_complete(result.user),
            expires_in=settings.jwt_expire_minutes * 60,
            csrf_token=csrf_token,
            user=AuthenticatedUserResponse(
                id=result.user.id,
                phone_number=result.user.phone_number,
                display_name=result.user.display_name,
                avatar_url=result.user.avatar_url,
            ),
        )
        await session.commit()
    except Exception:
        await session.rollback()
        return JSONResponse(
            status_code=500,
            content={"detail": "Authentication unavailable."},
            headers=NO_STORE_HEADERS,
        )

    response = JSONResponse(
        content=response_data.model_dump(mode="json"), headers=NO_STORE_HEADERS
    )
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    return response


@router.get("/csrf", response_model=CSRFTokenResponse)
async def get_csrf_token(
    auth: AuthenticationContext = Depends(get_current_authentication),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    try:
        token = csrf_token_for_session(auth.session.id, settings)
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication unavailable.",
            headers=NO_STORE_HEADERS,
        ) from exc
    return JSONResponse(content={"csrf_token": token}, headers=NO_STORE_HEADERS)


@router.post("/ws-ticket")
async def create_websocket_ticket(
    auth: AuthenticationContext = Depends(require_csrf_protection),  # noqa: B008
) -> JSONResponse:
    try:
        ticket = await ticket_store.issue(auth.user.id, auth.session.id)
    except TicketRateLimitError:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many connection attempts. Try again shortly."},
            headers={**NO_STORE_HEADERS, "Retry-After": "60"},
        )
    return JSONResponse(content={"ticket": ticket}, headers=NO_STORE_HEADERS)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    auth: AuthenticationContext = Depends(require_csrf_protection),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    try:
        await revoke_session(session, auth.session)
    except Exception:
        await session.rollback()
        return JSONResponse(
            status_code=500,
            content={"detail": "Unable to log out."},
            headers=NO_STORE_HEADERS,
        )

    response = Response(
        status_code=status.HTTP_204_NO_CONTENT, headers=NO_STORE_HEADERS
    )
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response
