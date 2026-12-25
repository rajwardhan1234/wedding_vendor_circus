"""Database connection helper for Neon PostgreSQL."""

import os
from contextlib import contextmanager
from pathlib import Path
import psycopg2
from psycopg2.extras import RealDictCursor


def load_database_url() -> str:
    """Return DATABASE_URL from environment or .env file."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return url.strip().strip('"').strip("'")

    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DATABASE_URL="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")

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
