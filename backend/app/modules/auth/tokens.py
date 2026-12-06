"""Single-use, expiring email tokens (password reset).

- 256-bit random tokens; only their SHA-256 is stored.
- Issuing a token supersedes every earlier unused token of the same purpose
  for that identity, so only the newest link works.
- Redemption is one conditional UPDATE (`consumed_at IS NULL AND not expired`),
  so two concurrent requests with the same token can't both succeed.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_token, new_token
from app.db.types import utcnow
from app.modules.auth.models import AuthIdentity, AuthToken, TokenPurpose

TOKEN_MAX_LENGTH = 128


class TokenProblem(enum.StrEnum):
    INVALID = "token_invalid"
    EXPIRED = "token_expired"
    USED = "token_used"


class TokenError(Exception):
    def __init__(self, problem: TokenProblem) -> None:
        super().__init__(problem.value)
        self.problem = problem


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str  # Raw value: goes into the email, never stored or logged.
    expires_in: timedelta


async def issue_token(
    db: AsyncSession, identity: AuthIdentity, purpose: TokenPurpose, ttl: timedelta
) -> IssuedToken:
    """Create a token (superseding older ones). The caller commits."""
    now = utcnow()
    await db.execute(
        update(AuthToken)
        .where(
            AuthToken.identity_id == identity.id,
            AuthToken.purpose == purpose,
            AuthToken.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    token = new_token(32)
    db.add(
        AuthToken(
            user_id=identity.user_id,
            identity_id=identity.id,
            purpose=purpose,
            token_hash=hash_token(token),
            email=identity.email or "",
            created_at=now,
            expires_at=now + ttl,
        )
    )
    await db.flush()
    return IssuedToken(token=token, expires_in=ttl)


def _well_formed(token: str) -> bool:
    return 0 < len(token) <= TOKEN_MAX_LENGTH and token.isascii()


async def peek_token(db: AsyncSession, token: str, purpose: TokenPurpose) -> AuthToken:
    """Look a token up without using it (e.g. to validate a new password first)."""
    if not _well_formed(token):
        raise TokenError(TokenProblem.INVALID)
    row = await db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(token), AuthToken.purpose == purpose
        )
    )
    if row is None:
        raise TokenError(TokenProblem.INVALID)
    if row.consumed_at is not None:
        raise TokenError(TokenProblem.USED)
    if utcnow() >= row.expires_at:
        raise TokenError(TokenProblem.EXPIRED)
    return row


async def consume_token(db: AsyncSession, token: str, purpose: TokenPurpose) -> AuthToken:
    """Atomically mark a valid token as used and return it. The caller commits."""
    row = await peek_token(db, token, purpose)
    now = utcnow()
    result: CursorResult[tuple[()]] = await db.execute(  # type: ignore[assignment]
        update(AuthToken)
        .where(
            AuthToken.id == row.id,
            AuthToken.consumed_at.is_(None),
            AuthToken.expires_at > now,
        )
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        # Lost a race with a concurrent redemption.
        raise TokenError(TokenProblem.USED)
    row.consumed_at = now
    return row
