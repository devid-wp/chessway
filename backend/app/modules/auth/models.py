"""SQLAlchemy ORM models for the auth module."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow

if TYPE_CHECKING:
    from app.modules.users.models import User


class AuthProvider(enum.StrEnum):
    GOOGLE = "google"
    # Email address + password. `subject` is the normalized email address.
    PASSWORD = "password"


class AuthIdentity(Base):
    """A way to sign in to a Chessway user: a Google account or email + password.

    `(provider, subject)` is globally unique: one external account can belong to
    exactly one user, which is what prevents duplicate accounts on repeated
    callbacks. For `password` identities the subject is the normalized email,
    so the same constraint makes email/password accounts unique per address,
    race-free. A user may hold several identities.
    """

    __tablename__ = "auth_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_auth_identities_provider"),
        # A password hash exists exactly for password identities.
        CheckConstraint(
            "(provider = 'password' AND password_hash IS NOT NULL) OR "
            "(provider <> 'password' AND password_hash IS NULL)",
            name="password_hash_matches_provider",
        ),
        # A password identity's subject is its (normalized) email address.
        CheckConstraint(
            "provider <> 'password' OR (email IS NOT NULL AND subject = email)",
            name="password_subject_is_email",
        ),
        # Email collision checks between sign-in methods (never used to merge).
        Index("ix_auth_identities_email_lower", text("lower(email)")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[AuthProvider] = mapped_column(
        Enum(
            AuthProvider,
            name="auth_provider",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    # Provider's stable account id (OIDC `sub`). Never the email.
    subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    picture_url: Mapped[str | None] = mapped_column(String(2048))
    # Argon2id PHC string (`$argon2id$v=19$m=...`). Password identities only.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    password_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    user: Mapped[User] = relationship(back_populates="identities")


class TokenPurpose(enum.StrEnum):
    # Legacy: sign-up no longer issues these. The member stays because the
    # `token_purpose` CHECK constraint and any old rows still use the value.
    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"


class AuthToken(Base):
    """A single-use, expiring token sent by email (password reset).

    Only a SHA-256 of the token is stored. The token is 256 bits of randomness,
    so a plain hash is enough: a database leak yields nothing usable. A token is
    bound to one identity and to the address it was sent to.
    """

    __tablename__ = "auth_tokens"
    __table_args__ = (Index("ix_auth_tokens_identity_purpose", "identity_id", "purpose"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    identity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth_identities.id", ondelete="CASCADE")
    )
    purpose: Mapped[TokenPurpose] = mapped_column(
        Enum(
            TokenPurpose,
            name="token_purpose",
            native_enum=False,
            create_constraint=True,
            length=32,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The address the token was mailed to; must still match when it is used.
    email: Mapped[str] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    # Set when used *or* superseded by a newer token; never cleared.
    consumed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class UserSession(Base):
    """A server-side login session. Only a SHA-256 of the cookie token is stored."""

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Synchronizer CSRF token, bound to this session. Useless without the
    # session cookie, so it is stored as-is and returned by /auth/me.
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    # Sliding idle expiry, capped by `absolute_expires_at`.
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    absolute_expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    user_agent: Mapped[str | None] = mapped_column(String(512))
    ip_address: Mapped[str | None] = mapped_column(String(64))

    user: Mapped[User] = relationship(back_populates="sessions", lazy="joined")
