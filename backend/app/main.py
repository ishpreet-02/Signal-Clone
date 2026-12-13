from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.database.connection import engine
from app.features.auth.router import router as auth_router
from app.features.contacts.router import router as contacts_router
from app.features.conversations.router import router as conversations_router
from app.features.messages.realtime import connection_manager
from app.features.messages.router import attachments_router
from app.features.messages.router import router as messages_router
from app.features.messages.router import websocket_router as messages_websocket_router
from app.features.users.router import router as users_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    await connection_manager.shutdown()
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    description="Backend API for the Signal Clone messaging platform.",
    version="0.1.0",
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.trusted_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Upload-Ticket"],
    expose_headers=["Content-Disposition"],
)


def _is_no_store_path(path: str) -> bool:
    if path.startswith("/api/v1/conversations/avatars/"):
        return False
    return path in {
        "/api/v1/auth/request-otp",
        "/api/v1/auth/verify-otp",
        "/api/v1/auth/csrf",
        "/api/v1/auth/logout",
        "/api/v1/auth/ws-ticket",
        "/api/v1/users/me",
    } or path.startswith(
        (
            "/api/v1/contacts",
            "/api/v1/users/me/",
            "/api/v1/users/search",
            "/api/v1/conversations",
            "/api/v1/attachments",
        )
    )


@app.middleware("http")
async def add_otp_cache_control(request, call_next):
    no_store = _is_no_store_path(request.url.path)
    try:
        response = await call_next(request)
    except Exception:
        if not no_store:
            raise
        response = JSONResponse(status_code=500, content={"detail": "Request failed."})
    if no_store:
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router, prefix="/api/v1")
app.include_router(contacts_router, prefix="/api/v1")
app.include_router(conversations_router, prefix="/api/v1")
app.include_router(messages_router, prefix="/api/v1")
app.include_router(attachments_router, prefix="/api/v1")
app.include_router(messages_websocket_router)
app.include_router(users_router, prefix="/api/v1")


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "healthy"}
