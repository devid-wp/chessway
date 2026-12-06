"""Business logic for user profiles and usernames."""

from __future__ import annotations

import re
import secrets
import unicodedata
import uuid
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.types import utcnow
from app.modules.users.models import User

USERNAME_MIN = 3
USERNAME_MAX = 20
USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{2,19}$")
DISPLAY_NAME_MAX = 50

# Lower-case names that would be confusing or impersonate the platform/routes.
RESERVED_USERNAMES = frozenset(
    {
        "account", "admin", "administrator", "analysis", "analyze", "anonymous", "api",
        "bot", "chessway", "coach", "dashboard", "engine", "guest", "help", "learn",
        "login", "logout", "me", "mod", "moderator", "null", "official", "onboarding",
        "openings", "play", "player", "puzzles", "register", "root", "settings", "signin",
        "signup", "staff", "stockfish", "support", "system", "undefined", "user", "users",
    }
)  # fmt: skip

UsernameProblem = Literal["invalid", "reserved", "taken"]


class UsernameTakenError(Exception):
    pass


def username_format_problem(username: str) -> UsernameProblem | None:
    if not USERNAME_RE.fullmatch(username):
        return "invalid"
    if username.lower() in RESERVED_USERNAMES:
        return "reserved"
    return None


async def username_exists(
    db: AsyncSession, username: str, *, exclude_user_id: uuid.UUID | None = None
) -> bool:
    query = select(User.id).where(func.lower(User.username) == username.lower())
    if exclude_user_id is not None:
        query = query.where(User.id != exclude_user_id)
    return (await db.scalar(query.limit(1))) is not None


async def check_username(
    db: AsyncSession, username: str, *, exclude_user_id: uuid.UUID | None = None
) -> UsernameProblem | None:
    problem = username_format_problem(username)
    if problem is not None:
        return problem
    if await username_exists(db, username, exclude_user_id=exclude_user_id):
        return "taken"
    return None


def _username_seed(raw: str | None) -> str | None:
    """Reduce a name or email local part to a valid username stem, if possible."""
    if not raw:
        return None
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9_-]+", "", ascii_text.replace(" ", "_").replace(".", "_"))
    stem = stem.lstrip("0123456789_-")[:15].rstrip("_-")
    if len(stem) < USERNAME_MIN or stem.lower() in RESERVED_USERNAMES:
        return None
    return stem


async def suggest_username(db: AsyncSession, *candidates: str | None) -> str:
    """A currently free, valid username derived from the candidates."""
    stems = [s for s in (_username_seed(c) for c in candidates) if s]
    for stem in stems:
        if not await username_exists(db, stem):
            return stem
    base = stems[0] if stems else "player"
    for _ in range(20):
        candidate = f"{base}{secrets.randbelow(10_000):04d}"
        if not await username_exists(db, candidate):
            return candidate
    return f"player{secrets.token_hex(6)}"


def normalize_display_name(value: str) -> str:
    """Collapse whitespace and reject control/format characters."""
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > DISPLAY_NAME_MAX:
        raise ValueError(f"Display name must be 1-{DISPLAY_NAME_MAX} characters")
    if any(unicodedata.category(ch) in {"Cc", "Cf", "Co", "Cs"} for ch in cleaned):
        raise ValueError("Display name contains unsupported characters")
    return cleaned


def provider_avatar(user: User) -> str | None:
    """Most recently used provider picture (already validated on sign-in)."""
    pictures = [
        (identity.last_login_at or identity.created_at, identity.picture_url)
        for identity in user.identities
        if identity.picture_url
    ]
    return max(pictures)[1] if pictures else None


async def update_profile(
    db: AsyncSession,
    user: User,
    *,
    username: str | None = None,
    display_name: str | None = None,
    avatar: Literal["provider", "none"] | None = None,
) -> User:
    if username is not None:
        if await username_exists(db, username, exclude_user_id=user.id):
            raise UsernameTakenError
        user.username = username
        # Choosing (or confirming) a username completes registration.
        if user.onboarded_at is None:
            user.onboarded_at = utcnow()
    if display_name is not None:
        user.display_name = display_name
    if avatar == "none":
        user.avatar_url = None
    elif avatar == "provider":
        user.avatar_url = provider_avatar(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        # Lost a race with another user claiming the same username.
        await db.rollback()
        raise UsernameTakenError from exc
    return user
