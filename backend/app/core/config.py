from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Signal Clone API"
    app_env: Literal["development", "testing", "production"] = "development"
    debug: bool = False
    database_url: str = f"sqlite+aiosqlite:///{(BACKEND_DIR / 'signal.db').as_posix()}"
    database_busy_timeout_ms: int = Field(default=5000, gt=0)
    database_wal_enabled: bool = True
    mock_otp: str = Field(default="123456", pattern=r"^\d{6}$")
    otp_expire_minutes: int = Field(default=5, gt=0)
    otp_max_attempts: int = Field(default=5, gt=0)
    otp_resend_cooldown_seconds: int = Field(default=30, gt=0)
    otp_max_requests_per_hour: int = Field(default=10, gt=0)
    trusted_origins: list[str] = ["http://localhost:3000"]
    jwt_secret_key: str = Field(default="", repr=False)
    csrf_secret_key: str = Field(default="", repr=False)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_expire_minutes: int = Field(default=10080, gt=0)
    auth_cookie_name: str = Field(default="signal_session", min_length=1)
    auth_cookie_secure: bool = False
    upload_dir: str = str(BACKEND_DIR / "uploads")
    max_attachment_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    avatar_upload_dir: str = str(BACKEND_DIR / "uploads" / "avatars")
    max_avatar_bytes: int = Field(default=5 * 1024 * 1024, gt=0)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
