"""Games imported from external platforms (Chess.com today)."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow


class GameSource(enum.StrEnum):
    CHESSCOM = "chesscom"


class PlayerColor(enum.StrEnum):
    WHITE = "white"
    BLACK = "black"


class GameOutcome(enum.StrEnum):
    """From the Chessway user's point of view."""

    WIN = "win"
    DRAW = "draw"
    LOSS = "loss"


def _str_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )


class ImportedGame(Base):
    """One game as published by the source, plus normalized metadata.

    `(user_id, source, external_id)` is unique: re-importing an archive, a
    resumed import or two overlapping runs can never store a game twice.
    """

    __tablename__ = "imported_games"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "external_id", name="uq_imported_games_external"),
        CheckConstraint("ply_count >= 0", name="ply_count_non_negative"),
        # "My Games": newest first, optionally filtered by result / time class.
        Index("ix_imported_games_user_ended", "user_id", "ended_at"),
        Index("ix_imported_games_user_result", "user_id", "result", "ended_at"),
        Index("ix_imported_games_user_time_class", "user_id", "time_class", "ended_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Deleting the Chess.com connection deletes the games imported through it.
    chesscom_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chesscom_accounts.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[GameSource] = mapped_column(_str_enum(GameSource, "game_source"))
    # Derived from the game URL, e.g. "live/123456789" or "daily/987654".
    external_id: Mapped[str] = mapped_column(String(64))
    game_url: Mapped[str] = mapped_column(String(255))
    # Archive month the game was imported from (end month).
    archive_year: Mapped[int] = mapped_column(Integer)
    archive_month: Mapped[int] = mapped_column(Integer)

    white_username: Mapped[str] = mapped_column(String(50))
    black_username: Mapped[str] = mapped_column(String(50))
    white_rating: Mapped[int | None] = mapped_column(Integer)
    black_rating: Mapped[int | None] = mapped_column(Integer)
    # Raw per-player result codes from the source (win, resigned, timeout...).
    white_result: Mapped[str] = mapped_column(String(32))
    black_result: Mapped[str] = mapped_column(String(32))
    user_color: Mapped[PlayerColor] = mapped_column(_str_enum(PlayerColor, "player_color"))
    opponent_username: Mapped[str] = mapped_column(String(50))
    result: Mapped[GameOutcome] = mapped_column(_str_enum(GameOutcome, "game_outcome"))

    time_control: Mapped[str] = mapped_column(String(32))
    # Source classification: bullet, blitz, rapid, daily.
    time_class: Mapped[str] = mapped_column(String(16))
    rules: Mapped[str] = mapped_column(String(16))
    rated: Mapped[bool] = mapped_column(Boolean)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime] = mapped_column(UTCDateTime())

    eco: Mapped[str | None] = mapped_column(String(8))
    opening_name: Mapped[str | None] = mapped_column(String(255))
    opening_url: Mapped[str | None] = mapped_column(String(512))
    # Set only when the game did not start from the standard position.
    initial_fen: Mapped[str | None] = mapped_column(String(100))
    ply_count: Mapped[int] = mapped_column(Integer)
    pgn: Mapped[str] = mapped_column(Text)
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    @property
    def user_rating(self) -> int | None:
        return self.white_rating if self.user_color is PlayerColor.WHITE else self.black_rating

    @property
    def opponent_rating(self) -> int | None:
        return self.black_rating if self.user_color is PlayerColor.WHITE else self.white_rating
