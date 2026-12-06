"""AI Trainer persistence: sessions, exercises, attempts, conversation and the profile cache.

Isolation is enforced by the database, not only by queries: every child row repeats its
owner's `user_id` and references its parent through a composite `(id, user_id)` foreign
key, so a session, exercise, attempt or message can never point at another user's parent.
Deleting a user deletes everything of theirs. Deleting an imported game only detaches it
from exercises (`game_id` becomes NULL): an exercise keeps its own FEN and engine facts,
so practice history survives.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow

Json = JSON().with_variant(JSONB(), "postgresql")


def _str_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )


class SessionMode(enum.StrEnum):
    PERSONALIZED = "personalized"  # the trainer picked the user's main weakness
    WEAKNESS = "weakness"  # the user chose a topic to practise
    POSITION = "position"  # explaining a chosen position
    FREE = "free"  # open conversation with the trainer
    GENERAL = "general"  # beginner exercises for users without game history


class SessionStatus(enum.StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class ExerciseSource(enum.StrEnum):
    GAME = "game"  # a real position from the user's own analysed game
    SYNTHETIC = "synthetic"  # generated; always labelled as such in the UI


class ExerciseStatus(enum.StrEnum):
    PENDING = "pending"  # shown, no attempt yet
    IN_PROGRESS = "in_progress"  # at least one attempt, not solved
    SOLVED = "solved"  # the user found the best or an acceptable move
    REVEALED = "revealed"  # the user asked for the answer
    SKIPPED = "skipped"


class MoveVerdict(enum.StrEnum):
    BEST = "best"  # Stockfish's first choice
    PLAYABLE = "playable"  # acceptable: within the engine's tolerance of the best
    INCORRECT = "incorrect"  # a legal move that the engine data does not support


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class TrainerSession(Base):
    """One training conversation. An `active` session can be resumed."""

    __tablename__ = "trainer_sessions"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_trainer_sessions_id_user"),
        Index("ix_trainer_sessions_user_status", "user_id", "status", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    mode: Mapped[SessionMode] = mapped_column(_str_enum(SessionMode, "trainer_session_mode"))
    status: Mapped[SessionStatus] = mapped_column(
        _str_enum(SessionStatus, "trainer_session_status"), default=SessionStatus.ACTIVE
    )
    # Weakness topic id (see themes.TOPICS) this session focuses on, if any.
    topic: Mapped[str | None] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(120))
    # Game the user is asking about (position explanations, free questions).
    game_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("imported_games.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class TrainerExercise(Base):
    """One position to work on. Self-contained: FEN and engine facts are copied in."""

    __tablename__ = "trainer_exercises"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_trainer_exercises_id_user"),
        UniqueConstraint("session_id", "position", name="uq_trainer_exercises_position"),
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["trainer_sessions.id", "trainer_sessions.user_id"],
            name="fk_trainer_exercises_session_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("hints_used >= 0", name="hints_non_negative"),
        CheckConstraint("attempt_count >= 0", name="attempts_non_negative"),
        CheckConstraint("position >= 0", name="position_non_negative"),
        Index("ix_trainer_exercises_user_topic", "user_id", "topic", "created_at"),
        Index("ix_trainer_exercises_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[uuid.UUID] = mapped_column()
    # Order within the session.
    position: Mapped[int] = mapped_column(Integer)
    topic: Mapped[str] = mapped_column(String(40))
    source: Mapped[ExerciseSource] = mapped_column(
        _str_enum(ExerciseSource, "trainer_exercise_source")
    )
    status: Mapped[ExerciseStatus] = mapped_column(
        _str_enum(ExerciseStatus, "trainer_exercise_status"), default=ExerciseStatus.PENDING
    )
    game_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("imported_games.id", ondelete="SET NULL"), index=True
    )
    # Ply of the move that was played from this position in the source game.
    ply: Mapped[int | None] = mapped_column(Integer)
    fen: Mapped[str] = mapped_column(String(100))
    # The side the user plays in the exercise (= the side to move in `fen`).
    user_color: Mapped[str] = mapped_column(String(5))
    played_move_uci: Mapped[str | None] = mapped_column(String(5))
    played_move_san: Mapped[str | None] = mapped_column(String(16))
    best_move_uci: Mapped[str | None] = mapped_column(String(5))
    best_move_san: Mapped[str | None] = mapped_column(String(16))
    # Moves that count as correct: [{"uci", "san", "tier": "best"|"playable"}], decided from
    # the stored engine data when the exercise is created. Empty = nothing is certified.
    accepted_moves: Mapped[list[dict[str, Any]]] = mapped_column(Json, default=list)
    # Facts the trainer may cite: {"depth", "cp"/"mate", "pv", "alt_move_san", ...}.
    engine: Mapped[dict[str, Any] | None] = mapped_column(Json)
    # False when the underlying analysis was shallow or lacked runner-up lines.
    engine_complete: Mapped[bool] = mapped_column(Boolean, default=False)
    hints_used: Mapped[int] = mapped_column(Integer, default=0)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class TrainerAttempt(Base):
    """One move the user tried in an exercise, and how it was judged."""

    __tablename__ = "trainer_attempts"
    __table_args__ = (
        UniqueConstraint("exercise_id", "number", name="uq_trainer_attempts_number"),
        ForeignKeyConstraint(
            ["exercise_id", "user_id"],
            ["trainer_exercises.id", "trainer_exercises.user_id"],
            name="fk_trainer_attempts_exercise_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("hints_before >= 0", name="hints_non_negative"),
        Index("ix_trainer_attempts_user_created", "user_id", "created_at"),
        Index("ix_trainer_attempts_user_topic", "user_id", "topic", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    exercise_id: Mapped[uuid.UUID] = mapped_column(index=True)
    # 1, 2, 3... within the exercise.
    number: Mapped[int] = mapped_column(Integer)
    # Copied from the exercise so progress queries need no join.
    topic: Mapped[str] = mapped_column(String(40))
    move_uci: Mapped[str] = mapped_column(String(5))
    move_san: Mapped[str] = mapped_column(String(16))
    verdict: Mapped[MoveVerdict] = mapped_column(_str_enum(MoveVerdict, "trainer_move_verdict"))
    correct: Mapped[bool] = mapped_column(Boolean)
    # Winning-chance points lost against the best move, when the engine data allows it.
    win_chance_loss: Mapped[float | None] = mapped_column()
    # Hints the user had asked for before making this attempt.
    hints_before: Mapped[int] = mapped_column(Integer, default=0)
    # The user's own explanation of the idea, when they gave one.
    reasoning: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class TrainerMessage(Base):
    """One turn of the trainer conversation (same rules as the coach's messages)."""

    __tablename__ = "trainer_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "position", name="uq_trainer_messages_position"),
        ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["trainer_sessions.id", "trainer_sessions.user_id"],
            name="fk_trainer_messages_session_owner",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[uuid.UUID] = mapped_column(index=True)
    # The exercise being discussed, if any (kept if the exercise is later removed).
    exercise_id: Mapped[uuid.UUID | None] = mapped_column()
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[MessageRole] = mapped_column(_str_enum(MessageRole, "trainer_message_role"))
    content: Mapped[str] = mapped_column(Text)
    engine_depth: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class TrainerProfileCache(Base):
    """The last computed weakness profile of a user, reused while the evidence is unchanged.

    `signature` identifies the analysed games it was computed from (and the rules version);
    a different signature means the cache is stale and is recomputed.
    """

    __tablename__ = "trainer_profile_cache"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    signature: Mapped[str] = mapped_column(String(64))
    profile: Mapped[dict[str, Any]] = mapped_column(Json)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
