"""Production startup entrypoint for Railway and container deployments.

Runs Alembic migrations against the configured persistent SQLite database
after the runtime volume is mounted, then execs a single-worker Uvicorn server.
"""

from __future__ import annotations

import os
import subprocess
import sys


def resolve_port(raw_port: str | None) -> str:
    value = (raw_port or "8000").strip()
    if not value.isascii() or not value.isdecimal():
        raise ValueError(f"Invalid PORT value: {raw_port!r}")
    port_num = int(value)
    if port_num < 1 or port_num > 65535:
        raise ValueError(f"PORT out of range: {port_num}")
    return str(port_num)


def uvicorn_command(port: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        port,
        "--workers",
        "1",
    ]


def main() -> int:
    port = resolve_port(os.environ.get("PORT"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    cmd = uvicorn_command(port)
    os.execvp(cmd[0], cmd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
