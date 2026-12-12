from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import get_settings
from app.database.connection import engine
from app.features.auth.router import router as auth_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    description="Backend API for the Signal Clone messaging platform.",
    version="0.1.0",
    debug=settings.debug,
    lifespan=lifespan,
)


@app.middleware("http")
async def add_otp_cache_control(request, call_next):
    response = await call_next(request)
    if request.url.path in {
        "/api/v1/auth/request-otp",
        "/api/v1/auth/verify-otp",
        "/api/v1/auth/csrf",
    }:
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router, prefix="/api/v1")


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "healthy"}
