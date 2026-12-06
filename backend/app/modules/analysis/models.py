"""Stored Stockfish analyses, reused instead of re-running the engine."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow


class AnalysisStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class GameAnalysis(Base):
    """Engine evaluation of every position of one imported game at one depth.

    `positions` is only meaningful when `status` is `completed`: a game is
    never presented as analysed before the engine has finished.
    """

    __tablename__ = "game_analyses"
    __table_args__ = (
        UniqueConstraint("game_id", "depth", name="uq_game_analyses_game_depth"),
        CheckConstraint("depth > 0", name="depth_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    game_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("imported_games.id", ondelete="CASCADE"), index=True
    )
    depth: Mapped[int] = mapped_column(Integer)
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(
            AnalysisStatus,
            name="analysis_status",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=AnalysisStatus.PENDING,
    )
    # Engine identification as reported over UCI, e.g. "Stockfish 17".
    engine: Mapped[str | None] = mapped_column(String(64))
    # One entry per position (start position + after every move); see engine.py.
    positions: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql")
    )
    positions_done: Mapped[int] = mapped_column(Integer, default=0)
    positions_total: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(500))
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
