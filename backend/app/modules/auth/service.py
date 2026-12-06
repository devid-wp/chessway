"""Mapping verified external identities to Chessway users.

Rules:
- An identity is found only by `(provider, subject)`. Email addresses are never
  used to find or merge accounts, verified or not.
- An unknown identity creates a new user (with fresh ratings for every pool).
- Linking adds an identity to the *currently signed-in* user, and only if no
  other user holds it.
- A *new* Google sign-in whose verified email already belongs to a verified
  email/password account is refused (`EmailInUseError`) instead of creating a
  second account for the same person. They sign in with their password and
  link Google from Settings. Existing Google identities are unaffected.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.mail import InvalidEmailError, normalize_email
from app.db.types import utcnow
from app.modules.auth.google import GoogleProfile
from app.modules.auth.models import AuthIdentity, AuthProvider
from app.modules.ratings.models import initial_ratings
from app.modules.users.models import User
from app.modules.users.service import normalize_display_name, suggest_username

MAX_CREATE_ATTEMPTS = 5


class AccountDisabledError(Exception):
    pass


class IdentityInUseError(Exception):
    """The external identity already belongs to a different user."""


class EmailInUseError(Exception):
    """A new Google identity's verified email belongs to a verified password account."""


async def _email_owned_by_password_account(db: AsyncSession, profile: GoogleProfile) -> bool:
    if not profile.email or not profile.email_verified:
        return False
    try:
        email = normalize_email(profile.email)
    except InvalidEmailError:
        return False
    identity = await db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.provider == AuthProvider.PASSWORD,
            AuthIdentity.subject == email,
            AuthIdentity.email_verified.is_(True),
        )
    )
    return identity is not None


async def _find_identity(
    db: AsyncSession, provider: AuthProvider, subject: str
) -> AuthIdentity | None:
    return await db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.provider == provider, AuthIdentity.subject == subject
        )
    )


def _refresh_identity(identity: AuthIdentity, profile: GoogleProfile) -> None:
    identity.email = profile.email
    identity.email_verified = profile.email_verified
    identity.picture_url = profile.picture
    identity.last_login_at = utcnow()


def _display_name(profile: GoogleProfile, fallback: str) -> str:
    for candidate in (profile.name, profile.given_name):
        if candidate:
            try:
                return normalize_display_name(candidate)
            except ValueError:
                continue
    return fallback


async def _load_user(db: AsyncSession, identity: AuthIdentity) -> User:
    user = await db.get(User, identity.user_id)
    if user is None:  # pragma: no cover - FK guarantees this
        raise RuntimeError("identity without user")
    return user


async def sign_in_with_google(db: AsyncSession, profile: GoogleProfile) -> tuple[User, bool]:
    """Return `(user, created)` for a verified Google profile."""
    for _ in range(MAX_CREATE_ATTEMPTS):
        identity = await _find_identity(db, AuthProvider.GOOGLE, profile.subject)
        if identity is not None:
            user = await _load_user(db, identity)
            if not user.is_active:
                raise AccountDisabledError
            _refresh_identity(identity, profile)
            await db.commit()
            return user, False

        if await _email_owned_by_password_account(db, profile):
            raise EmailInUseError

        email_local = profile.email.split("@", 1)[0] if profile.email else None
        username = await suggest_username(db, profile.given_name, profile.name, email_local)
        user = User(
            username=username,
            display_name=_display_name(profile, username),
            email=profile.email,
            email_verified=profile.email_verified,
            avatar_url=profile.picture,
            identities=[
                AuthIdentity(
                    provider=AuthProvider.GOOGLE,
                    subject=profile.subject,
                    email=profile.email,
                    email_verified=profile.email_verified,
                    picture_url=profile.picture,
                    last_login_at=utcnow(),
                )
            ],
            ratings=initial_ratings(),
        )
        db.add(user)
        try:
            await db.commit()
        except IntegrityError:
            # Either a concurrent callback created this identity (the next loop
            # iteration finds it) or the suggested username was just taken.
            await db.rollback()
            continue
        return user, True
    raise RuntimeError("could not create user")


async def link_google_identity(db: AsyncSession, user: User, profile: GoogleProfile) -> None:
    identity = await _find_identity(db, AuthProvider.GOOGLE, profile.subject)
    if identity is not None:
        if identity.user_id != user.id:
            raise IdentityInUseError
        _refresh_identity(identity, profile)
        await db.commit()
        return
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider=AuthProvider.GOOGLE,
            subject=profile.subject,
            email=profile.email,
            email_verified=profile.email_verified,
            picture_url=profile.picture,
            last_login_at=utcnow(),
        )
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise IdentityInUseError from exc
    await db.refresh(user, attribute_names=["identities"])
