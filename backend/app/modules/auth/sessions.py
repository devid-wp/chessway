"""Server-side sessions and the cookies that carry them."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import hash_token, new_token
from app.db.types import utcnow
from app.modules.auth.models import UserSession
from app.modules.users.models import User

# Avoid a database write on every request: the sliding expiry is pushed
# forward at most this often.
TOUCH_INTERVAL = timedelta(minutes=5)


def session_cookie_name(settings: Settings) -> str:
    # `__Host-` binds the cookie to this exact origin (Secure, Path=/, no Domain).
    return "__Host-cw_session" if settings.secure_cookies else "cw_session"


def set_session_cookie(
    response: Response, token: str, expires_at: datetime, settings: Settings
) -> None:
    max_age = max(0, int((expires_at - utcnow()).total_seconds()))
    response.set_cookie(
        session_cookie_name(settings),
        token,
        max_age=max_age,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        session_cookie_name(settings),
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


async def create_session(
    db: AsyncSession,
    user: User,
    settings: Settings,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[UserSession, str]:
    """Create a session and return it with the raw cookie token (never stored)."""
    token = new_token()
    now = utcnow()
    absolute = now + timedelta(days=settings.session_absolute_days)
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_token=new_token(),
        created_at=now,
        last_seen_at=now,
        expires_at=min(now + timedelta(days=settings.session_idle_days), absolute),
        absolute_expires_at=absolute,
        user_agent=(user_agent or "")[:512] or None,
        ip_address=(ip_address or "")[:64] or None,
    )
    db.add(session)
    await db.flush()
    return session, token


async def resolve_session(
    db: AsyncSession, token: str | None, settings: Settings
) -> UserSession | None:
    """Return the live session for a cookie token, sliding its idle expiry.

    Returns None for unknown, revoked or expired sessions and for users whose
    account is not active.
    """
    if not token or len(token) > 256:
        return None
    session = await db.scalar(
        select(UserSession).where(UserSession.token_hash == hash_token(token))
    )
    if session is None or session.revoked_at is not None:
        return None
    now = utcnow()
    if now >= session.expires_at or now >= session.absolute_expires_at:
        return None
    if not session.user.is_active:
        return None
    if now - session.last_seen_at >= TOUCH_INTERVAL:
        session.last_seen_at = now
        session.expires_at = min(
            now + timedelta(days=settings.session_idle_days), session.absolute_expires_at
        )
        await db.commit()
    return session


async def revoke_session(db: AsyncSession, session: UserSession) -> None:
    session.revoked_at = utcnow()
    await db.commit()


async def revoke_all_sessions(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await db.commit()
