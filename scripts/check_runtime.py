"""Pre-flight environment and Neon PostgreSQL connectivity checks for start-forgesight.ps1."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from dotenv import dotenv_values, load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


def check_env(repo_root: Path) -> int:
    env_path = repo_root / ".env"
    if not env_path.is_file():
        print("Missing .env file in repository root.")
        return 1
    vals = dotenv_values(env_path)
    local_path = repo_root / ".env.local"
    local_vals = dotenv_values(local_path) if local_path.is_file() else {}
    key = str(
        local_vals.get("APP_API_KEY")
        or vals.get("APP_API_KEY")
        or os.environ.get("APP_API_KEY")
        or ""
    )
    if len(key) < 32 or "REPLACE_" in key or "LOAD_FROM_" in key:
        print("APP_API_KEY in .env is missing or still a placeholder.")
        return 1
    return 0


def _normalize_url(database_url: str) -> str:
    parsed = make_url(database_url)
    if parsed.drivername == "postgresql":
        return parsed.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)
    return database_url


def check_db(repo_root: Path) -> int:
    load_dotenv(repo_root / ".env", override=True)
    load_dotenv(repo_root / ".env.local", override=True)
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        print("DATABASE_URL is missing from .env / .env.local")
        return 1

    normalized_url = _normalize_url(url)
    last_err = ""
    for attempt in range(3):
        try:
            connect_args = {"connect_timeout": 15} if normalized_url.startswith("postgres") else {}
            eng = create_engine(
                normalized_url,
                pool_pre_ping=True,
                connect_args=connect_args,
            )
            with eng.connect() as conn:
                value = conn.execute(text("SELECT 1")).scalar()
                if value != 1:
                    raise RuntimeError("SELECT 1 returned unexpected result")
            eng.dispose()
            return 0
        except (SQLAlchemyError, OSError, RuntimeError) as exc:
            first_line = str(exc).splitlines()[0] if str(exc) else repr(exc)
            last_err = f"{exc.__class__.__name__}: {first_line}"
            if attempt < 2:
                time.sleep(2)

    print(last_err)
    return 1


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    repo_root = Path(__file__).resolve().parents[1]
    if mode == "env":
        return check_env(repo_root)
    if mode == "db":
        return check_db(repo_root)
    print("Usage: check_runtime.py [env|db]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
