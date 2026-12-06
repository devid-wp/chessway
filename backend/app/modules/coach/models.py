"""Stored coaching conversations: one session per (user, game) thread, many messages."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class CoachSession(Base):
    """A conversation about one of the user's games.

    Deleting the user or the game deletes the conversation with it.
    """

    __tablename__ = "coach_sessions"
    __table_args__ = (Index("ix_coach_sessions_user_game", "user_id", "game_id", "updated_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    game_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("imported_games.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class CoachMessage(Base):
    """One turn. `position` orders messages within the session (and makes two
    concurrent writers to one session collide instead of interleaving)."""

    __tablename__ = "coach_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "position", name="uq_coach_messages_position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("coach_sessions.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[MessageRole] = mapped_column(
        SAEnum(
            MessageRole,
            name="coach_message_role",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    content: Mapped[str] = mapped_column(Text)
    # The board position (ply) the user was looking at, and the Stockfish depth the
    # answer was grounded in (null = no completed analysis was available).
    ply: Mapped[int | None] = mapped_column(Integer)
    engine_depth: Mapped[int | None] = mapped_column(Integer)
    # Model that produced an assistant message, as reported by OpenRouter.
    model: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
