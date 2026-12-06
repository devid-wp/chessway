"""Email + password accounts: registration, login and recovery.

Rules (see docs/AUTHENTICATION.md):
- A password identity is `AuthIdentity(provider="password", subject=<normalized
  email>)`. The existing `(provider, subject)` unique constraint makes the
  address unique among password accounts, even under concurrent sign-ups.
- Sign-up signs the user in immediately; the address is not verified first.
  That makes "address already registered" visible to the person signing up
  (`EmailTakenError`), the same as a taken username. Forgot-password still
  answers identically whether or not an address has an account.
- Accounts are never merged by email. A password sign-up for an address
  that a Google sign-in already uses is refused, and linking happens only
  through the authenticated flow in Settings.
- `email_verified` stays False for password accounts until the owner completes
  a password reset, which proves mailbox ownership. A Google sign-in with the
  same address is only refused when that flag is True, so an unproven sign-up
  can't lock the real owner out of Google.

Recovery functions return the emails to send. The router delivers them in
background tasks after the response, so timing doesn't depend on mail delivery.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.mail import OutgoingEmail
from app.core.passwords import burn_verification_time, hash_password, verify_password
from app.db.types import utcnow
from app.modules.auth.emails import (
    google_account_exists_email,
    password_reset_email,
)
from app.modules.auth.models import AuthIdentity, AuthProvider, TokenPurpose, UserSession
from app.modules.auth.service import AccountDisabledError
from app.modules.auth.tokens import (
    TokenError,
    TokenProblem,
    consume_token,
    issue_token,
    peek_token,
)
from app.modules.ratings.models import initial_ratings
from app.modules.users.models import User
from app.modules.users.service import UsernameTakenError, username_exists


class InvalidCredentialsError(Exception):
    """Unknown email or wrong password. The two are deliberately indistinguishable."""


class EmailTakenError(Exception):
    """The address already belongs to a password or Google account."""


def reset_ttl(settings: Settings) -> timedelta:
    return timedelta(minutes=settings.password_reset_ttl_minutes)


async def find_password_identity(db: AsyncSession, email: str) -> AuthIdentity | None:
    return await db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.provider == AuthProvider.PASSWORD, AuthIdentity.subject == email
        )
    )


async def _google_identity_with_email(db: AsyncSession, email: str) -> AuthIdentity | None:
    return await db.scalar(
        select(AuthIdentity)
        .where(
            AuthIdentity.provider == AuthProvider.GOOGLE,
            func.lower(AuthIdentity.email) == email,
            AuthIdentity.email_verified.is_(True),
        )
        .limit(1)
    )


async def _user(db: AsyncSession, identity: AuthIdentity) -> User:
    user = await db.get(User, identity.user_id)
    if user is None:  # pragma: no cover - FK guarantees this
        raise RuntimeError("identity without user")
    return user


# --- Registration ------------------------------------------------------------
async def register(
    db: AsyncSession, settings: Settings, *, email: str, username: str, password: str
) -> User:
    """Create an account. The caller opens the session and commits.

    `email` must already be normalized and `username`/`password` validated.
    Raises `UsernameTakenError` or `EmailTakenError`.
    """
    # Hash first, unconditionally: every path then costs the same time.
    password_hash = await hash_password(password, settings)

    if await username_exists(db, username):
        raise UsernameTakenError
    if await find_password_identity(db, email) is not None:
        raise EmailTakenError
    if await _google_identity_with_email(db, email) is not None:
        raise EmailTakenError

    now = utcnow()
    identity = AuthIdentity(
        provider=AuthProvider.PASSWORD,
        subject=email,
        email=email,
        email_verified=False,
        password_hash=password_hash,
        password_changed_at=now,
        last_login_at=now,
    )
    user = User(
        username=username,
        display_name=username,
        email=email,
        email_verified=False,
        # The username was chosen during sign-up, so no onboarding step.
        onboarded_at=now,
        identities=[identity],
        ratings=initial_ratings(),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent sign-up took the username or the address first.
        await db.rollback()
        if await username_exists(db, username):
            raise UsernameTakenError from None
        if await find_password_identity(db, email) is not None:
            raise EmailTakenError from None
        raise
    return user


# --- Login -------------------------------------------------------------------
async def authenticate(
    db: AsyncSession, settings: Settings, *, email: str | None, password: str
) -> User:
    """Check credentials. The caller creates the session and commits.

    `email=None` means the input wasn't a valid address: it is treated like
    an unknown one, including the time spent.
    """
    identity = await find_password_identity(db, email) if email else None
    if identity is None or identity.password_hash is None:
        await burn_verification_time(password, settings)
        raise InvalidCredentialsError

    matches, needs_rehash = await verify_password(identity.password_hash, password, settings)
    if not matches:
        raise InvalidCredentialsError

    # Only reached with the correct password, so these reveal nothing new.
    user = await _user(db, identity)
    if not user.is_active:
        raise AccountDisabledError

    if needs_rehash:
        identity.password_hash = await hash_password(password, settings)
    identity.last_login_at = utcnow()
    return user


# --- Password recovery -------------------------------------------------------
async def request_password_reset(
    db: AsyncSession, settings: Settings, *, email: str
) -> list[OutgoingEmail]:
    identity = await find_password_identity(db, email)
    if identity is None:
        if await _google_identity_with_email(db, email) is not None:
            return [google_account_exists_email(settings, to=email)]
        # Unknown address: send nothing (no mail to arbitrary third parties).
        return []
    user = await _user(db, identity)
    if not user.is_active:
        return []
    issued = await issue_token(db, identity, TokenPurpose.RESET_PASSWORD, reset_ttl(settings))
    await db.commit()
    return [
        password_reset_email(
            settings, to=email, username=user.username, token=issued.token, ttl=issued.expires_in
        )
    ]


async def reset_target(db: AsyncSession, token: str) -> tuple[AuthIdentity, User]:
    """Identity and user a reset token belongs to, without using the token."""
    row = await peek_token(db, token, TokenPurpose.RESET_PASSWORD)
    identity = await db.get(AuthIdentity, row.identity_id)
    if identity is None or identity.email != row.email:
        raise TokenError(TokenProblem.INVALID)
    user = await _user(db, identity)
    if not user.is_active:
        raise TokenError(TokenProblem.INVALID)
    return identity, user


async def reset_password(
    db: AsyncSession, settings: Settings, *, token: str, password: str
) -> User:
    """Set a new password, mark the address verified and revoke every session.

    The new password must already satisfy the policy (see `reset_target`).
    """
    identity, user = await reset_target(db, token)
    new_hash = await hash_password(password, settings)
    await consume_token(db, token, TokenPurpose.RESET_PASSWORD)

    now = utcnow()
    identity.password_hash = new_hash
    identity.password_changed_at = now
    # Receiving the reset link proves ownership of the mailbox.
    identity.email_verified = True
    if user.email == identity.email:
        user.email_verified = True
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()
    return user
