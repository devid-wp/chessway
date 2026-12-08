"""The Alembic migration builds exactly the schema the ORM models describe."""

from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from alembic import command
from app.db.models import Base

BACKEND = Path(__file__).resolve().parents[1]


def _config(url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["configure_logger"] = False
    return config


# SQLite can't reflect expression indexes (lower(username), lower(email)); expected noise.
@pytest.mark.filterwarnings("ignore:.*expression-based index.*")
def test_upgrade_matches_models_and_downgrade_is_clean(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'migrations.db'}"
    config = _config(url)

    command.upgrade(config, "head")
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
            # SQLite can't reflect expression indexes; ignore those entries.
            expression_indexes = ("uq_users_username_lower", "ix_auth_identities_email_lower")
            diff = [d for d in diff if not any(name in repr(d) for name in expression_indexes)]
            assert diff == []
            tables = {
                "users",
                "auth_identities",
                "user_sessions",
                "ratings",
                "auth_tokens",
                "chesscom_accounts",
                "chesscom_archive_syncs",
                "imported_games",
                "game_analyses",
                "coach_sessions",
                "coach_messages",
                "trainer_sessions",
                "trainer_exercises",
                "trainer_attempts",
                "trainer_messages",
                "trainer_profile_cache",
                "play_games",
            }
            assert tables <= set(inspect(conn).get_table_names())

        command.downgrade(config, "base")
        with engine.connect() as conn:
            assert set(inspect(conn).get_table_names()) == {"alembic_version"}
    finally:
        engine.dispose()


@pytest.mark.filterwarnings("ignore:.*expression-based index.*")
def test_password_migration_keeps_google_data_and_enforces_constraints(tmp_path: Path) -> None:
    import sqlalchemy as sa

    url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    config = _config(url)
    user_id, identity_id = "a" * 32, "b" * 32
    insert_identity = sa.text(
        "INSERT INTO auth_identities (id, user_id, provider, subject, email, email_verified, "
        "created_at) VALUES (:id, :user, :provider, :subject, :email, 1, '2026-01-01')"
    )

    command.upgrade(config, "3f9a1c2b7d10")
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, username, display_name, email_verified, status, "
                    "created_at, updated_at) VALUES (:id, 'ada', 'Ada', 0, 'active', "
                    "'2026-01-01', '2026-01-01')"
                ),
                {"id": user_id},
            )
            conn.execute(
                insert_identity,
                {
                    "id": identity_id,
                    "user": user_id,
                    "provider": "google",
                    "subject": "sub",
                    "email": "a@example.com",
                },
            )

        command.upgrade(config, "head")
        with engine.connect() as conn:
            rows = conn.execute(sa.text("SELECT provider, subject FROM auth_identities")).all()
            assert rows == [("google", "sub")]
            # A password identity without a hash violates the CHECK constraint.
            with pytest.raises(sa.exc.IntegrityError):
                conn.execute(
                    insert_identity,
                    {
                        "id": "c" * 32,
                        "user": user_id,
                        "provider": "password",
                        "subject": "a@example.com",
                        "email": "a@example.com",
                    },
                )
            conn.rollback()

        command.downgrade(config, "3f9a1c2b7d10")
        with engine.connect() as conn:
            rows = conn.execute(sa.text("SELECT provider, subject FROM auth_identities")).all()
            assert rows == [("google", "sub")]
    finally:
        engine.dispose()


def test_migration_scripts_load_outside_a_migration_run() -> None:
    """`alembic heads/history/current` import every script without an active
    migration context, so module-level `op.*` calls would crash them."""
    script = ScriptDirectory.from_config(_config("sqlite://"))
    assert script.get_heads() == ["d9b3f2a60e41"]
    revisions = [rev.revision for rev in script.walk_revisions()]
    assert revisions == [
        "d9b3f2a60e41",
        "c7a2e9f15b38",
        "b4f1d6a07c92",
        "5d7e2a91c4f3",
        "8c2e5d4a9b31",
        "3f9a1c2b7d10",
    ]
