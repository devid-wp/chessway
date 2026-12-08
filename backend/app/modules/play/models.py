"""Games played inside Chessway against Stockfish.

Deliberately separate from `ImportedGame`: these have no Chess.com identity, ratings or
URLs. The server owns the truth: `moves` is the only source of the game; the current FEN,
PGN, result and every evaluation are derived or produced server-side, never accepted from
the client.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Enum, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow

JSONType = JSON().with_variant(JSONB(), "postgresql")
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class PlayStatus(enum.StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class PlayColor(enum.StrEnum):
    WHITE = "white"
    BLACK = "black"


class PlayResult(enum.StrEnum):
    WHITE_WIN = "1-0"
    BLACK_WIN = "0-1"
    DRAW = "1/2-1/2"


class Termination(enum.StrEnum):
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    INSUFFICIENT_MATERIAL = "insufficient_material"
    FIVEFOLD_REPETITION = "fivefold_repetition"
    SEVENTYFIVE_MOVES = "seventyfive_moves"
    THREEFOLD_REPETITION = "threefold_repetition"  # claimed
    FIFTY_MOVES = "fifty_moves"  # claimed
    DRAW_AGREED = "draw_agreed"  # engine accepted an offer
    RESIGNATION = "resignation"
    ABANDONED = "abandoned"


def _enum(cls: type[enum.StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda e: [m.value for m in e],
    )


class PlayGame(Base):
    __tablename__ = "play_games"
    __table_args__ = (
        Index("ix_play_games_user_status", "user_id", "status", "updated_at"),
        # At most one unfinished game per user, enforced by the database (two tabs racing
        # to start a game cannot both win).
        Index(
            "uq_play_games_one_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
        CheckConstraint("skill_level BETWEEN 0 AND 20", name="skill_level_range"),
        CheckConstraint("uci_elo IS NULL OR uci_elo BETWEEN 1320 AND 3190", name="uci_elo_range"),
        CheckConstraint(
            "status <> 'completed' OR (result IS NOT NULL AND termination IS NOT NULL)",
            name="completed_has_result",
        ),
        CheckConstraint("status <> 'active' OR result IS NULL", name="active_has_no_result"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[PlayStatus] = mapped_column(
        _enum(PlayStatus, "play_status", 16), default=PlayStatus.ACTIVE
    )
    player_color: Mapped[PlayColor] = mapped_column(_enum(PlayColor, "play_color", 8))

    # Engine strength as requested and as configured. `uci_elo` is a Stockfish UCI_Elo
    # target (an approximation calibrated by Stockfish, not a guaranteed rating); null means
    # full strength. `skill_level` is Stockfish's own 0-20 Skill Level. `move_time_ms`
    # bounds the engine's thinking time per move.
    strength_label: Mapped[str] = mapped_column(String(24))
    skill_level: Mapped[int] = mapped_column(Integer)
    uci_elo: Mapped[int | None] = mapped_column(Integer)
    move_time_ms: Mapped[int] = mapped_column(Integer)
    engine_name: Mapped[str | None] = mapped_column(String(64))

    start_fen: Mapped[str] = mapped_column(String(100), default=START_FEN)
    # Current position and move count are derived from `moves` and kept in step with it.
    fen: Mapped[str] = mapped_column(String(100), default=START_FEN)
    # [{ply, uci, san, color, by: "user"|"engine"}], the whole game in order.
    moves: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    ply_count: Mapped[int] = mapped_column(Integer, default=0)
    # Engine evaluations in the shape of GameAnalysis.positions (ply 0..n), so the existing
    # annotation and review code can read them unchanged. Filled move by move by the server.
    positions: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    # classify_moves() output for the moves analysed so far (user and engine moves).
    classifications: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    # Raw record of each engine reply: {ply, move_uci, time_ms, ...}.
    engine_responses: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)

    result: Mapped[PlayResult | None] = mapped_column(_enum(PlayResult, "play_result", 8))
    termination: Mapped[Termination | None] = mapped_column(
        _enum(Termination, "play_termination", 24)
    )
    pgn: Mapped[str | None] = mapped_column(Text)

    # Optimistic-concurrency counter, managed by SQLAlchemy (see __mapper_args__).
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    # SQLAlchemy checks and bumps `version` on every UPDATE: a stale or concurrent writer
    # gets StaleDataError instead of silently overwriting the other one's move.
    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012
