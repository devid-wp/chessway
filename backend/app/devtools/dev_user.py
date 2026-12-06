"""Provision a local development account.

    python -m app.devtools.dev_user create          # idempotent
    python -m app.devtools.dev_user reset-password  # explicit, replaces the password

The account is an ordinary password user (no admin role exists). It is created
through the same `register()` path as sign-up, so the password is hashed with
the app's Argon2id settings. The generated password is printed once to stdout
and never logged or stored anywhere else.

Both commands refuse to run unless ENVIRONMENT=development and the database is
local (SQLite play mode, localhost or a Unix socket).
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
import sys
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.passwords import hash_password, password_problems
from app.db.types import utcnow
from app.modules.auth.password_service import (
    EmailTakenError,
    find_password_identity,
    register,
)
from app.modules.auth.sessions import revoke_all_sessions
from app.modules.users.models import User
from app.modules.users.service import UsernameTakenError

# example.com is reserved (nobody receives its mail) and passes the app's email
# validation; ".local" is rejected as a special-use domain.
TEST_EMAIL = "chessway-test@example.com"
TEST_USERNAME = "chessway_test"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


class DevUserError(Exception):
    """A refusal or failure to report to the developer (exit code 1)."""


def ensure_local_development(settings: Settings) -> None:
    if settings.environment != "development":
        raise DevUserError(
            f"Refusing to run with ENVIRONMENT={settings.environment!r}: "
            "this command is for local development only."
        )
    host = settings.postgres_host.strip().lower()
    if not settings.sqlite_path and host not in LOCAL_HOSTS and not host.startswith("/"):
        raise DevUserError(f"Refusing to touch a non-local database ({settings.postgres_host}).")


def generate_password(settings: Settings) -> str:
    for _ in range(10):
        candidate = secrets.token_urlsafe(18)  # 24 characters, 144 bits
        if not password_problems(
            candidate,
            min_length=settings.password_min_length,
            email=TEST_EMAIL,
            username=TEST_USERNAME,
        ):
            return candidate
    raise DevUserError(
        "Could not generate a password that satisfies the policy."
    )  # pragma: no cover


async def create_test_user(db: AsyncSession, settings: Settings) -> str | None:
    """Create the account. Returns the new password, or None if it already exists.

    An existing account is never modified.
    """
    ensure_local_development(settings)
    if await find_password_identity(db, TEST_EMAIL) is not None:
        return None
    password = generate_password(settings)
    try:
        await register(db, settings, email=TEST_EMAIL, username=TEST_USERNAME, password=password)
    except UsernameTakenError:
        raise DevUserError(
            f"The username {TEST_USERNAME!r} belongs to a different account."
        ) from None
    except EmailTakenError:  # lost a race with a concurrent run
        return None
    await db.commit()
    return password


async def reset_test_user_password(db: AsyncSession, settings: Settings) -> str:
    """Replace the test account's password and sign out all of its sessions."""
    ensure_local_development(settings)
    identity = await find_password_identity(db, TEST_EMAIL)
    if identity is None:
        raise DevUserError("The test account does not exist. Run `make create-test-user` first.")
    user = await db.scalar(select(User).where(User.id == identity.user_id))
    if user is None:  # pragma: no cover - FK guarantees this
        raise DevUserError("The test account has no user record.")
    password = generate_password(settings)
    identity.password_hash = await hash_password(password, settings)
    identity.password_changed_at = utcnow()
    await db.commit()
    await revoke_all_sessions(db, user.id)
    return password


def _print_credentials(password: str) -> None:
    print(f"  email:    {TEST_EMAIL}")
    print(f"  username: {TEST_USERNAME}")
    print(f"  password: {password}")
    print("This password is shown only once. It is not stored anywhere in clear text.")


async def _run(command: str) -> int:
    # Imported here so that a refusal happens before any engine is touched.
    from app.db.session import SessionLocal, engine

    settings = get_settings()
    ensure_local_development(settings)
    try:
        async with SessionLocal() as db:
            if command == "create":
                password = await create_test_user(db, settings)
                if password is None:
                    print(f"The test account {TEST_EMAIL} already exists; nothing was changed.")
                    print("To set a new password (signs it out everywhere), run explicitly:")
                    print("  make reset-test-user-password")
                    return 0
                print("Created the test account (normal user role) in the local database:")
                _print_credentials(password)
            else:
                password = await reset_test_user_password(db, settings)
                print("Password reset; all sessions of the test account were revoked.")
                _print_credentials(password)
    finally:
        await engine.dispose()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.devtools.dev_user", description=__doc__)
    parser.add_argument("command", choices=("create", "reset-password"))
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run(args.command))
    except DevUserError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # database down, migrations missing, ...
        print(
            f"error: {type(exc).__name__}: could not reach the database or schema "
            "(is PostgreSQL running and migrated? try `make db-status`).",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
