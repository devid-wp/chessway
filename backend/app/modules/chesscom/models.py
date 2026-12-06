"""Chess.com account connection and per-month archive synchronization state."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow

if TYPE_CHECKING:
    from app.modules.users.models import User


def _str_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )


class ImportStatus(enum.StrEnum):
    """Account-level import state. `running` is claimed with a heartbeat."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class ArchiveStatus(enum.StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


class ChessComAccount(Base):
    """The Chess.com username a Chessway user imports games from (one per user).

    Only public profile data is stored; Chess.com has no credentials here.
    The same Chess.com username may be connected by several Chessway users:
    the data is public and nothing proves ownership, so exclusivity would only
    let anyone block the real player.
    """

    __tablename__ = "chesscom_accounts"
    __table_args__ = (
        CheckConstraint("archives_done >= 0 AND archives_total >= 0", name="progress_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    # Lower-case (the PubAPI is case-insensitive and returns lower case).
    username: Mapped[str] = mapped_column(String(25), index=True)
    player_id: Mapped[int | None] = mapped_column(Integer)
    display_name: Mapped[str | None] = mapped_column(String(100))
    avatar_url: Mapped[str | None] = mapped_column(String(2048))
    profile_url: Mapped[str | None] = mapped_column(String(2048))
    title: Mapped[str | None] = mapped_column(String(8))
    joined_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    connected_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    profile_refreshed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    # --- Import job ------------------------------------------------------------
    import_status: Mapped[ImportStatus] = mapped_column(
        _str_enum(ImportStatus, "chesscom_import_status"), default=ImportStatus.PENDING
    )
    import_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    import_finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # Refreshed while a job runs; a stale heartbeat means the job died.
    import_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    import_error_code: Mapped[str | None] = mapped_column(String(64))
    import_error: Mapped[str | None] = mapped_column(String(500))
    archives_total: Mapped[int] = mapped_column(Integer, default=0)
    archives_done: Mapped[int] = mapped_column(Integer, default=0)
    games_added_last_run: Mapped[int] = mapped_column(Integer, default=0)
    # End of the last run that processed every archive without error.
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    user: Mapped[User] = relationship(lazy="raise")
    archives: Mapped[list[GameArchiveSync]] = relationship(
        back_populates="account", cascade="all, delete-orphan", passive_deletes=True, lazy="raise"
    )


class GameArchiveSync(Base):
    """Synchronization state of one monthly archive (`/games/{YYYY}/{MM}`)."""

    __tablename__ = "chesscom_archive_syncs"
    __table_args__ = (
        UniqueConstraint("account_id", "year", "month", name="uq_chesscom_archive_syncs_month"),
        CheckConstraint("month BETWEEN 1 AND 12", name="month_valid"),
        CheckConstraint("games_imported >= 0 AND games_skipped >= 0", name="counts_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chesscom_accounts.id", ondelete="CASCADE")
    )
    year: Mapped[int] = mapped_column(SmallInteger)
    month: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[ArchiveStatus] = mapped_column(
        _str_enum(ArchiveStatus, "chesscom_archive_status"), default=ArchiveStatus.PENDING
    )
    # Games from this archive stored in Chessway / left out (variants, bad PGN).
    games_imported: Mapped[int] = mapped_column(Integer, default=0)
    games_skipped: Mapped[int] = mapped_column(Integer, default=0)
    # HTTP validators for conditional re-fetching.
    etag: Mapped[str | None] = mapped_column(String(255))
    last_modified: Mapped[str | None] = mapped_column(String(64))
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    error_code: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(String(500))

    account: Mapped[ChessComAccount] = relationship(back_populates="archives")
