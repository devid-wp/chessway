"""Pydantic request/response schemas for the Chess.com connection."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.chesscom.client import InvalidUsernameError, PlayerProfile, normalize_username
from app.modules.chesscom.models import ArchiveStatus, ImportStatus

DISCLAIMER = (
    "Chessway is an independent product and is not affiliated with, endorsed or "
    "sponsored by Chess.com. Game data comes from Chess.com's public Published-Data API."
)


class ConnectRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)

    @field_validator("username")
    @classmethod
    def _valid(cls, value: str) -> str:
        try:
            return normalize_username(value)
        except InvalidUsernameError as exc:
            raise ValueError(str(exc)) from None


class ProfileRead(BaseModel):
    username: str
    display_name: str | None
    avatar_url: str | None
    profile_url: str | None
    title: str | None
    joined_at: datetime | None

    @classmethod
    def from_profile(cls, profile: PlayerProfile) -> ProfileRead:
        return cls(
            username=profile.username,
            display_name=profile.name,
            avatar_url=profile.avatar_url,
            profile_url=profile.profile_url,
            title=profile.title,
            joined_at=profile.joined_at,
        )


class ImportProgress(BaseModel):
    status: ImportStatus
    started_at: datetime | None
    finished_at: datetime | None
    archives_total: int
    archives_done: int
    games_added: int
    error_code: str | None
    error: str | None


class ConnectionRead(BaseModel):
    username: str
    display_name: str | None
    avatar_url: str | None
    profile_url: str | None
    title: str | None
    connected_at: datetime
    last_synced_at: datetime | None
    games_imported: int
    archives_known: int
    archives_failed: int
    sync: ImportProgress
    # Seconds until "Sync now" is allowed again; null when allowed.
    sync_available_in: int | None
    disclaimer: str = DISCLAIMER


class ConnectionStatus(BaseModel):
    """`GET /chesscom/account`: the connection, or null when none exists."""

    connection: ConnectionRead | None
    disclaimer: str = DISCLAIMER


class ArchiveRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    year: int
    month: int
    status: ArchiveStatus
    games_imported: int
    games_skipped: int
    last_synced_at: datetime | None
    error_code: str | None
    error: str | None
