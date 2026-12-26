"""Database connection helper for Neon PostgreSQL."""

import os
from contextlib import contextmanager
from pathlib import Path
import psycopg2
from psycopg2.extras import RealDictCursor


def get_env_var(name: str, default: str | None = None) -> str | None:
    """Return environment variable from os.environ or .env file."""
    val = os.environ.get(name)
    if val is not None and val != "":
        return val.strip().strip('"').strip("'")

    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")

    return default


def load_database_url() -> str:
    """Return DATABASE_URL from environment or .env file."""
    url = get_env_var("DATABASE_URL")
    if url:
        return url
    raise RuntimeError("DATABASE_URL is not set in environment or .env")


@contextmanager
def get_conn(dsn: str | None = None):
    """Yield a PostgreSQL connection with RealDictCursor and auto-commit/rollback."""
    conn = psycopg2.connect(dsn or load_database_url(), cursor_factory=RealDictCursor)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
