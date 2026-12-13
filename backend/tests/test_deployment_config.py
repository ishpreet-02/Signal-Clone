import tomllib
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.security import (
    AuthenticationConfigurationError,
    require_auth_configuration,
    require_csrf_configuration,
)
from app.start import resolve_port, uvicorn_command

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_railway_deployment_config_uses_single_worker_and_healthcheck() -> None:
    python_version = (
        (BACKEND_DIR / ".python-version").read_text(encoding="utf-8").strip()
    )
    assert python_version == "3.13"

    railway_cfg = tomllib.loads(
        (BACKEND_DIR / "railway.toml").read_text(encoding="utf-8")
    )
    deploy = railway_cfg["deploy"]
    assert deploy["startCommand"] == "python -m app.start"
    assert deploy["healthcheckPath"] == "/health"

    cmd = uvicorn_command(resolve_port("8080"))
    assert cmd[1:] == [
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8080",
        "--workers",
        "1",
    ]
    assert "--reload" not in cmd

    with pytest.raises(ValueError):
        resolve_port("not-a-port")


def test_production_settings_and_volume_database_url_validation() -> None:
    url = make_url("sqlite+aiosqlite:////data/signal.db")
    assert url.drivername == "sqlite+aiosqlite"
    assert url.database == "/data/signal.db"

    insecure_prod = Settings(
        _env_file=None,
        app_env="production",
        auth_cookie_secure=False,
        jwt_secret_key="a" * 32,
        csrf_secret_key="b" * 32,
    )
    with pytest.raises(AuthenticationConfigurationError):
        require_auth_configuration(insecure_prod)

    valid_prod = Settings(
        _env_file=None,
        app_env="production",
        auth_cookie_secure=True,
        jwt_secret_key="a" * 32,
        csrf_secret_key="b" * 32,
        trusted_origins=["https://example.vercel.app"],
    )
    assert require_auth_configuration(valid_prod) == "a" * 32
    assert require_csrf_configuration(valid_prod) == b"b" * 32
