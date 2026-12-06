"""Chess.com connection, imported games, archive sync state, engine analyses.

- `chesscom_accounts`: one connected Chess.com username per Chessway user
  (public profile data only) plus the state of its import job.
- `chesscom_archive_syncs`: per-month archive state (validators for
  conditional re-fetching, counts, errors); unique per (account, year, month).
- `imported_games`: games with PGN and metadata; unique per
  (user_id, source, external_id), which makes imports idempotent.
- `game_analyses`: stored Stockfish results; unique per (game, depth).

Downgrade drops all four tables and therefore every imported game and analysis.

Revision ID: 5d7e2a91c4f3
Revises: 8c2e5d4a9b31
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

TS = sa.DateTime(timezone=True)

revision: str = "5d7e2a91c4f3"
down_revision: str | None = "8c2e5d4a9b31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chesscom_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=25), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=True),
        sa.Column("display_name", sa.String(length=100), nullable=True),
        sa.Column("avatar_url", sa.String(length=2048), nullable=True),
        sa.Column("profile_url", sa.String(length=2048), nullable=True),
        sa.Column("title", sa.String(length=8), nullable=True),
        sa.Column("joined_at", TS, nullable=True),
        sa.Column("connected_at", TS, nullable=False),
        sa.Column("profile_refreshed_at", TS, nullable=False),
        sa.Column(
            "import_status",
            sa.Enum(
                "pending",
                "running",
                "completed",
                "failed",
                "interrupted",
                name="chesscom_import_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("import_started_at", TS, nullable=True),
        sa.Column("import_finished_at", TS, nullable=True),
        sa.Column("import_heartbeat_at", TS, nullable=True),
        sa.Column("import_error_code", sa.String(length=64), nullable=True),
        sa.Column("import_error", sa.String(length=500), nullable=True),
        sa.Column("archives_total", sa.Integer(), nullable=False),
        sa.Column("archives_done", sa.Integer(), nullable=False),
        sa.Column("games_added_last_run", sa.Integer(), nullable=False),
        sa.Column("last_synced_at", TS, nullable=True),
        sa.CheckConstraint(
            "archives_done >= 0 AND archives_total >= 0",
            name=op.f("ck_chesscom_accounts_progress_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_chesscom_accounts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chesscom_accounts")),
        sa.UniqueConstraint("user_id", name=op.f("uq_chesscom_accounts_user_id")),
    )
    op.create_index(
        op.f("ix_chesscom_accounts_username"), "chesscom_accounts", ["username"], unique=False
    )
    op.create_table(
        "chesscom_archive_syncs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "completed",
                "failed",
                name="chesscom_archive_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("games_imported", sa.Integer(), nullable=False),
        sa.Column("games_skipped", sa.Integer(), nullable=False),
        sa.Column("etag", sa.String(length=255), nullable=True),
        sa.Column("last_modified", sa.String(length=64), nullable=True),
        sa.Column("last_attempt_at", TS, nullable=True),
        sa.Column("last_synced_at", TS, nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "games_imported >= 0 AND games_skipped >= 0",
            name=op.f("ck_chesscom_archive_syncs_counts_non_negative"),
        ),
        sa.CheckConstraint(
            "month BETWEEN 1 AND 12", name=op.f("ck_chesscom_archive_syncs_month_valid")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chesscom_accounts.id"],
            name=op.f("fk_chesscom_archive_syncs_account_id_chesscom_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chesscom_archive_syncs")),
        sa.UniqueConstraint("account_id", "year", "month", name="uq_chesscom_archive_syncs_month"),
    )
    op.create_table(
        "imported_games",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("chesscom_account_id", sa.Uuid(), nullable=True),
        sa.Column(
            "source",
            sa.Enum(
                "chesscom", name="game_source", native_enum=False, create_constraint=True, length=16
            ),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(length=64), nullable=False),
        sa.Column("game_url", sa.String(length=255), nullable=False),
        sa.Column("archive_year", sa.Integer(), nullable=False),
        sa.Column("archive_month", sa.Integer(), nullable=False),
        sa.Column("white_username", sa.String(length=50), nullable=False),
        sa.Column("black_username", sa.String(length=50), nullable=False),
        sa.Column("white_rating", sa.Integer(), nullable=True),
        sa.Column("black_rating", sa.Integer(), nullable=True),
        sa.Column("white_result", sa.String(length=32), nullable=False),
        sa.Column("black_result", sa.String(length=32), nullable=False),
        sa.Column(
            "user_color",
            sa.Enum(
                "white",
                "black",
                name="player_color",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("opponent_username", sa.String(length=50), nullable=False),
        sa.Column(
            "result",
            sa.Enum(
                "win",
                "draw",
                "loss",
                name="game_outcome",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("time_control", sa.String(length=32), nullable=False),
        sa.Column("time_class", sa.String(length=16), nullable=False),
        sa.Column("rules", sa.String(length=16), nullable=False),
        sa.Column("rated", sa.Boolean(), nullable=False),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("ended_at", TS, nullable=False),
        sa.Column("eco", sa.String(length=8), nullable=True),
        sa.Column("opening_name", sa.String(length=255), nullable=True),
        sa.Column("opening_url", sa.String(length=512), nullable=True),
        sa.Column("initial_fen", sa.String(length=100), nullable=True),
        sa.Column("ply_count", sa.Integer(), nullable=False),
        sa.Column("pgn", sa.Text(), nullable=False),
        sa.Column("imported_at", TS, nullable=False),
        sa.CheckConstraint("ply_count >= 0", name=op.f("ck_imported_games_ply_count_non_negative")),
        sa.ForeignKeyConstraint(
            ["chesscom_account_id"],
            ["chesscom_accounts.id"],
            name=op.f("fk_imported_games_chesscom_account_id_chesscom_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_imported_games_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_imported_games")),
        sa.UniqueConstraint("user_id", "source", "external_id", name="uq_imported_games_external"),
    )
    op.create_index(
        op.f("ix_imported_games_chesscom_account_id"),
        "imported_games",
        ["chesscom_account_id"],
        unique=False,
    )
    op.create_index(
        "ix_imported_games_user_ended", "imported_games", ["user_id", "ended_at"], unique=False
    )
    op.create_index(
        "ix_imported_games_user_result",
        "imported_games",
        ["user_id", "result", "ended_at"],
        unique=False,
    )
    op.create_index(
        "ix_imported_games_user_time_class",
        "imported_games",
        ["user_id", "time_class", "ended_at"],
        unique=False,
    )
    op.create_table(
        "game_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("game_id", sa.Uuid(), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "running",
                "completed",
                "failed",
                name="analysis_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("engine", sa.String(length=64), nullable=True),
        sa.Column(
            "positions",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("positions_done", sa.Integer(), nullable=False),
        sa.Column("positions_total", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("requested_at", TS, nullable=False),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("completed_at", TS, nullable=True),
        sa.CheckConstraint("depth > 0", name=op.f("ck_game_analyses_depth_positive")),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["imported_games.id"],
            name=op.f("fk_game_analyses_game_id_imported_games"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_game_analyses")),
        sa.UniqueConstraint("game_id", "depth", name="uq_game_analyses_game_depth"),
    )
    op.create_index(op.f("ix_game_analyses_game_id"), "game_analyses", ["game_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_game_analyses_game_id"), table_name="game_analyses")
    op.drop_table("game_analyses")
    op.drop_index("ix_imported_games_user_time_class", table_name="imported_games")
    op.drop_index("ix_imported_games_user_result", table_name="imported_games")
    op.drop_index("ix_imported_games_user_ended", table_name="imported_games")
    op.drop_index(op.f("ix_imported_games_chesscom_account_id"), table_name="imported_games")
    op.drop_table("imported_games")
    op.drop_table("chesscom_archive_syncs")
    op.drop_index(op.f("ix_chesscom_accounts_username"), table_name="chesscom_accounts")
    op.drop_table("chesscom_accounts")
