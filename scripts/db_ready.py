"""Check that the PostgreSQL configured in .env accepts connections.

Uses the backend's own Settings, so it tests exactly what the app will use.
Run with the backend venv: backend/.venv/bin/python scripts/db_ready.py [--quiet]
Exit codes: 0 = reachable, 1 = not reachable (reason printed to stderr).
"""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
# Settings resolves .env relative to the working directory (backend/ or repo root).
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))

import psycopg  # noqa: E402

from app.core.config import get_settings  # noqa: E402


def main() -> int:
    quiet = "--quiet" in sys.argv[1:]
    s = get_settings()
    target = f"{s.postgres_user}@{s.postgres_host}:{s.postgres_port}/{s.postgres_db}"
    try:
        with psycopg.connect(
            host=s.postgres_host,
            port=s.postgres_port,
            dbname=s.postgres_db,
            user=s.postgres_user,
            password=s.postgres_password.get_secret_value(),
            connect_timeout=3,
        ) as conn:
            version = conn.info.server_version
    except psycopg.OperationalError as exc:
        # First line carries the cause (refused / auth failed / unknown database).
        reason = (str(exc).strip().splitlines() or [repr(exc)])[0]
        print(f"PostgreSQL not reachable as {target}: {reason}", file=sys.stderr)
        return 1
    if not quiet:
        major, minor = divmod(version, 10000)
        print(f"PostgreSQL {major}.{minor} reachable as {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
