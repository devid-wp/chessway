"""Pydantic request/response schemas for the users module."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from app.modules.auth.models import AuthProvider
from app.modules.ratings.models import RatingPool
from app.modules.ratings.schemas import RatingRead
from app.modules.users.models import AccountStatus, User
from app.modules.users.service import (
    UsernameProblem,
    normalize_display_name,
    username_format_problem,
)

POOL_ORDER = {pool: index for index, pool in enumerate(RatingPool)}


def validated_username(value: str) -> str:
    """Strip and check format/reserved names (availability is checked separately)."""
    value = value.strip()
    problem = username_format_problem(value)
    if problem == "invalid":
        raise ValueError(
            "Username must be 3-20 characters: letters, digits, '_' or '-', starting with a letter"
        )
    if problem == "reserved":
        raise ValueError("This username is reserved")
    return value


class IdentityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: AuthProvider
    email: str | None
    email_verified: bool
    created_at: datetime
    last_login_at: datetime | None


class UserRead(BaseModel):
    id: uuid.UUID
    username: str
    display_name: str
    email: str | None
    email_verified: bool
    avatar_url: str | None
    status: AccountStatus
    created_at: datetime
    onboarded: bool
    ratings: list[RatingRead]
    identities: list[IdentityRead]

    @classmethod
    def from_user(cls, user: User) -> UserRead:
        return cls(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            email=user.email,
            email_verified=user.email_verified,
            avatar_url=user.avatar_url,
            status=user.status,
            created_at=user.created_at,
            onboarded=user.onboarded_at is not None,
            ratings=[
                RatingRead.model_validate(r)
                for r in sorted(user.ratings, key=lambda r: POOL_ORDER[r.pool])
            ],
            identities=[IdentityRead.model_validate(i) for i in user.identities],
        )


class UserUpdate(BaseModel):
    """Partial profile update. Omitted fields are left unchanged."""

    model_config = ConfigDict(extra="forbid")

    username: str | None = None
    display_name: str | None = None
    # "provider": use the picture from the linked sign-in provider;
    # "none": show initials. Arbitrary avatar URLs are not accepted.
    avatar: Literal["provider", "none"] | None = None

    @field_validator("username")
    @classmethod
    def _username(cls, value: str | None) -> str | None:
        return None if value is None else validated_username(value)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str | None) -> str | None:
        return None if value is None else normalize_display_name(value)


class UsernameAvailability(BaseModel):
    username: str
    available: bool
    reason: UsernameProblem | None = None
