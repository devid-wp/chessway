"""AI Coach conversations.

- `coach_sessions`: one conversation about one of the user's games.
- `coach_messages`: the turns of a session, ordered by `position`.

Purely additive: no existing table is touched. Downgrade drops both tables and
therefore every stored coaching conversation.

Revision ID: b4f1d6a07c92
Revises: 5d7e2a91c4f3
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

TS = sa.DateTime(timezone=True)

revision: str = "b4f1d6a07c92"
down_revision: str | None = "5d7e2a91c4f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coach_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("game_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["imported_games.id"],
            name=op.f("fk_coach_sessions_game_id_imported_games"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_coach_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_sessions")),
    )
    op.create_index(op.f("ix_coach_sessions_game_id"), "coach_sessions", ["game_id"])
    op.create_index(
        "ix_coach_sessions_user_game", "coach_sessions", ["user_id", "game_id", "updated_at"]
    )
    op.create_table(
        "coach_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "user",
                "assistant",
                name="coach_message_role",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("ply", sa.Integer(), nullable=True),
        sa.Column("engine_depth", sa.Integer(), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["coach_sessions.id"],
            name=op.f("fk_coach_messages_session_id_coach_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coach_messages")),
        sa.UniqueConstraint("session_id", "position", name="uq_coach_messages_position"),
    )
    op.create_index(op.f("ix_coach_messages_session_id"), "coach_messages", ["session_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_coach_messages_session_id"), table_name="coach_messages")
    op.drop_table("coach_messages")
    op.drop_index("ix_coach_sessions_user_game", table_name="coach_sessions")
    op.drop_index(op.f("ix_coach_sessions_game_id"), table_name="coach_sessions")
    op.drop_table("coach_sessions")
