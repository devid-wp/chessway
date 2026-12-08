"""Play & Learn: games played against Stockfish inside Chessway.

Purely additive: one new table, no existing table or row is touched. Downgrade drops
`play_games` and therefore every stored Chessway game.

Revision ID: d9b3f2a60e41
Revises: c7a2e9f15b38
Create Date: 2026-12-08 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

TS = sa.DateTime(timezone=True)
JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "d9b3f2a60e41"
down_revision: str | None = "c7a2e9f15b38"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, length: int, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=length)


def upgrade() -> None:
    op.create_table(
        "play_games",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status", _enum("play_status", 16, "active", "completed", "abandoned"), nullable=False
        ),
        sa.Column("player_color", _enum("play_color", 8, "white", "black"), nullable=False),
        sa.Column("strength_label", sa.String(length=24), nullable=False),
        sa.Column("skill_level", sa.Integer(), nullable=False),
        sa.Column("uci_elo", sa.Integer(), nullable=True),
        sa.Column("move_time_ms", sa.Integer(), nullable=False),
        sa.Column("engine_name", sa.String(length=64), nullable=True),
        sa.Column("start_fen", sa.String(length=100), nullable=False),
        sa.Column("fen", sa.String(length=100), nullable=False),
        sa.Column("moves", JSONType, nullable=False),
        sa.Column("ply_count", sa.Integer(), nullable=False),
        sa.Column("positions", JSONType, nullable=False),
        sa.Column("classifications", JSONType, nullable=False),
        sa.Column("engine_responses", JSONType, nullable=False),
        sa.Column("result", _enum("play_result", 8, "1-0", "0-1", "1/2-1/2"), nullable=True),
        sa.Column(
            "termination",
            _enum(
                "play_termination",
                24,
                "checkmate",
                "stalemate",
                "insufficient_material",
                "fivefold_repetition",
                "seventyfive_moves",
                "threefold_repetition",
                "fifty_moves",
                "draw_agreed",
                "resignation",
                "abandoned",
            ),
            nullable=True,
        ),
        sa.Column("pgn", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("completed_at", TS, nullable=True),
        sa.CheckConstraint(
            "skill_level BETWEEN 0 AND 20", name=op.f("ck_play_games_skill_level_range")
        ),
        sa.CheckConstraint(
            "uci_elo IS NULL OR uci_elo BETWEEN 1320 AND 3190",
            name=op.f("ck_play_games_uci_elo_range"),
        ),
        sa.CheckConstraint(
            "status <> 'completed' OR (result IS NOT NULL AND termination IS NOT NULL)",
            name=op.f("ck_play_games_completed_has_result"),
        ),
        sa.CheckConstraint(
            "status <> 'active' OR result IS NULL", name=op.f("ck_play_games_active_has_no_result")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_play_games_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_play_games")),
    )
    op.create_index(
        "ix_play_games_user_status", "play_games", ["user_id", "status", "updated_at"], unique=False
    )
    op.create_index(
        "uq_play_games_one_active_per_user",
        "play_games",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("uq_play_games_one_active_per_user", table_name="play_games")
    op.drop_index("ix_play_games_user_status", table_name="play_games")
    op.drop_table("play_games")
