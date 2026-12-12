# ruff: noqa: B008

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.connection import get_db
from app.features.auth.schemas import OTPRequest, OTPRequestResponse
from app.features.auth.service import OTPRateLimitError, request_otp

router = APIRouter(prefix="/auth", tags=["Authentication"])

NO_STORE_HEADERS = {"Cache-Control": "no-store"}


def require_trusted_origin(
    origin: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    if origin is None or origin == "null" or origin not in settings.trusted_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request origin is not allowed.",
            headers=NO_STORE_HEADERS,
        )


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
