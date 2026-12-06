"""AI Trainer: sessions, exercises, attempts, conversation and the profile cache.

Purely additive: no existing table is touched and no row is read or changed. Child tables
reference their parent through composite (id, user_id) foreign keys so one user's rows can
never attach to another user's. Downgrade drops the five trainer tables and therefore all
stored training history.

Revision ID: c7a2e9f15b38
Revises: b4f1d6a07c92
Create Date: 2026-12-06 15:56:36.948160
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

TS = sa.DateTime(timezone=True)

revision: str = "c7a2e9f15b38"
down_revision: str | None = "b4f1d6a07c92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trainer_profile_cache",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("signature", sa.String(length=64), nullable=False),
        sa.Column(
            "profile", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False
        ),
        sa.Column("computed_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_trainer_profile_cache_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_trainer_profile_cache")),
    )
    op.create_table(
        "trainer_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum(
                "personalized",
                "weakness",
                "position",
                "free",
                "general",
                name="trainer_session_mode",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "completed",
                "abandoned",
                name="trainer_session_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("topic", sa.String(length=40), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("game_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("completed_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["imported_games.id"],
            name=op.f("fk_trainer_sessions_game_id_imported_games"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_trainer_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trainer_sessions")),
        sa.UniqueConstraint("id", "user_id", name="uq_trainer_sessions_id_user"),
    )
    op.create_index(
        op.f("ix_trainer_sessions_game_id"), "trainer_sessions", ["game_id"], unique=False
    )
    op.create_index(
        "ix_trainer_sessions_user_status",
        "trainer_sessions",
        ["user_id", "status", "updated_at"],
        unique=False,
    )
    op.create_table(
        "trainer_exercises",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(length=40), nullable=False),
        sa.Column(
            "source",
            sa.Enum(
                "game",
                "synthetic",
                name="trainer_exercise_source",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "in_progress",
                "solved",
                "revealed",
                "skipped",
                name="trainer_exercise_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("game_id", sa.Uuid(), nullable=True),
        sa.Column("ply", sa.Integer(), nullable=True),
        sa.Column("fen", sa.String(length=100), nullable=False),
        sa.Column("user_color", sa.String(length=5), nullable=False),
        sa.Column("played_move_uci", sa.String(length=5), nullable=True),
        sa.Column("played_move_san", sa.String(length=16), nullable=True),
        sa.Column("best_move_uci", sa.String(length=5), nullable=True),
        sa.Column("best_move_san", sa.String(length=16), nullable=True),
        sa.Column(
            "accepted_moves",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column(
            "engine", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
        ),
        sa.Column("engine_complete", sa.Boolean(), nullable=False),
        sa.Column("hints_used", sa.Integer(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("completed_at", TS, nullable=True),
        sa.CheckConstraint(
            "attempt_count >= 0", name=op.f("ck_trainer_exercises_attempts_non_negative")
        ),
        sa.CheckConstraint("hints_used >= 0", name=op.f("ck_trainer_exercises_hints_non_negative")),
        sa.CheckConstraint(
            "position >= 0", name=op.f("ck_trainer_exercises_position_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["imported_games.id"],
            name=op.f("fk_trainer_exercises_game_id_imported_games"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["trainer_sessions.id", "trainer_sessions.user_id"],
            name="fk_trainer_exercises_session_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_trainer_exercises_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trainer_exercises")),
        sa.UniqueConstraint("id", "user_id", name="uq_trainer_exercises_id_user"),
        sa.UniqueConstraint("session_id", "position", name="uq_trainer_exercises_position"),
    )
    op.create_index(
        op.f("ix_trainer_exercises_game_id"), "trainer_exercises", ["game_id"], unique=False
    )
    op.create_index(
        "ix_trainer_exercises_user_status", "trainer_exercises", ["user_id", "status"], unique=False
    )
    op.create_index(
        "ix_trainer_exercises_user_topic",
        "trainer_exercises",
        ["user_id", "topic", "created_at"],
        unique=False,
    )
    op.create_table(
        "trainer_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("exercise_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "user",
                "assistant",
                name="trainer_message_role",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("engine_depth", sa.Integer(), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id", "user_id"],
            ["trainer_sessions.id", "trainer_sessions.user_id"],
            name="fk_trainer_messages_session_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_trainer_messages_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trainer_messages")),
        sa.UniqueConstraint("session_id", "position", name="uq_trainer_messages_position"),
    )
    op.create_index(
        op.f("ix_trainer_messages_session_id"), "trainer_messages", ["session_id"], unique=False
    )
    op.create_table(
        "trainer_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("exercise_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(length=40), nullable=False),
        sa.Column("move_uci", sa.String(length=5), nullable=False),
        sa.Column("move_san", sa.String(length=16), nullable=False),
        sa.Column(
            "verdict",
            sa.Enum(
                "best",
                "playable",
                "incorrect",
                name="trainer_move_verdict",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("win_chance_loss", sa.Double(), nullable=True),
        sa.Column("hints_before", sa.Integer(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint(
            "hints_before >= 0", name=op.f("ck_trainer_attempts_hints_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["exercise_id", "user_id"],
            ["trainer_exercises.id", "trainer_exercises.user_id"],
            name="fk_trainer_attempts_exercise_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_trainer_attempts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trainer_attempts")),
        sa.UniqueConstraint("exercise_id", "number", name="uq_trainer_attempts_number"),
    )
    op.create_index(
        op.f("ix_trainer_attempts_exercise_id"), "trainer_attempts", ["exercise_id"], unique=False
    )
    op.create_index(
        "ix_trainer_attempts_user_created",
        "trainer_attempts",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_trainer_attempts_user_topic",
        "trainer_attempts",
        ["user_id", "topic", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_trainer_attempts_user_topic", table_name="trainer_attempts")
    op.drop_index("ix_trainer_attempts_user_created", table_name="trainer_attempts")
    op.drop_index(op.f("ix_trainer_attempts_exercise_id"), table_name="trainer_attempts")
    op.drop_table("trainer_attempts")
    op.drop_index(op.f("ix_trainer_messages_session_id"), table_name="trainer_messages")
    op.drop_table("trainer_messages")
    op.drop_index("ix_trainer_exercises_user_topic", table_name="trainer_exercises")
    op.drop_index("ix_trainer_exercises_user_status", table_name="trainer_exercises")
    op.drop_index(op.f("ix_trainer_exercises_game_id"), table_name="trainer_exercises")
    op.drop_table("trainer_exercises")
    op.drop_index("ix_trainer_sessions_user_status", table_name="trainer_sessions")
    op.drop_index(op.f("ix_trainer_sessions_game_id"), table_name="trainer_sessions")
    op.drop_table("trainer_sessions")
    op.drop_table("trainer_profile_cache")
