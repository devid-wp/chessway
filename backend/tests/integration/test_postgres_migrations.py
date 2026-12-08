"""Alembic history against a real PostgreSQL server.

Covers what SQLite can't: native types (uuid, timestamptz), expression indexes,
in-place ALTER of CHECK constraints, and upgrading a Google-only database that
already holds data.
"""

from __future__ import annotations

import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.db.models import Base
from tests.integration.conftest import alembic_config, drop_everything

GOOGLE_ONLY = "3f9a1c2b7d10"
HEAD = "d9b3f2a60e41"
TABLES = {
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


def _version(conn: Connection) -> str | None:
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _column_types(conn: Connection, table: str) -> dict[str, str]:
    rows = conn.execute(
        text(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = :t"
        ),
        {"t": table},
    )
    return {name: data_type for name, data_type in rows}


def _index_defs(conn: Connection) -> dict[str, str]:
    rows = conn.execute(
        text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema()")
    )
    return {name: definition for name, definition in rows}


def _checks(conn: Connection, table: str) -> set[str]:
    rows = conn.execute(
        text("SELECT conname FROM pg_constraint WHERE contype = 'c' AND conrelid = (:t)::regclass"),
        {"t": table},
    )
    return {name for (name,) in rows}


def test_empty_database_to_head_matches_models(pg_url: str, pg_engine: Engine) -> None:
    drop_everything(pg_engine)
    command.upgrade(alembic_config(pg_url), "head")

    with pg_engine.connect() as conn:
        assert _version(conn) == HEAD
        assert set(inspect(conn).get_table_names()) >= TABLES

        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        # Expression indexes are verified explicitly below; autogenerate's
        # comparison of them differs between Alembic versions.
        expression_indexes = ("uq_users_username_lower", "ix_auth_identities_email_lower")
        diff = [d for d in diff if not any(name in repr(d) for name in expression_indexes)]
        assert diff == []

        # Native PostgreSQL types, not SQLite's stand-ins.
        assert _column_types(conn, "users")["id"] == "uuid"
        assert _column_types(conn, "users")["created_at"] == "timestamp with time zone"
        assert _column_types(conn, "auth_tokens")["expires_at"] == "timestamp with time zone"
        assert _column_types(conn, "auth_identities")["user_id"] == "uuid"

        indexes = _index_defs(conn)
        assert "UNIQUE INDEX uq_users_username_lower" in indexes["uq_users_username_lower"]
        assert "lower((username)::text)" in indexes["uq_users_username_lower"]
        assert "lower((email)::text)" in indexes["ix_auth_identities_email_lower"]
        assert "UNIQUE" in indexes["uq_auth_tokens_token_hash"]

        assert _checks(conn, "auth_identities") >= {
            "ck_auth_identities_auth_provider",
            "ck_auth_identities_password_hash_matches_provider",
            "ck_auth_identities_password_subject_is_email",
        }


def test_downgrade_to_base_and_upgrade_again(pg_url: str, pg_engine: Engine) -> None:
    config = alembic_config(pg_url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    with pg_engine.connect() as conn:
        assert set(inspect(conn).get_table_names()) == {"alembic_version"}
        assert _version(conn) is None
    command.upgrade(config, "head")
    with pg_engine.connect() as conn:
        assert _version(conn) == HEAD


def _insert_user(conn: Connection, username: str) -> uuid.UUID:
    user_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO users (id, username, display_name, email, email_verified, status, "
            "created_at, updated_at, onboarded_at) VALUES (:id, :u, :u, :email, true, "
            "'active', now(), now(), now())"
        ),
        {"id": user_id, "u": username, "email": f"{username.lower()}@example.com"},
    )
    for pool in ("bullet", "blitz", "rapid", "classical"):
        conn.execute(
            text(
                "INSERT INTO ratings (user_id, pool, rating, deviation, volatility, "
                "rated_games, created_at, updated_at) "
                "VALUES (:id, :pool, 1500, 350, 0.06, 0, now(), now())"
            ),
            {"id": user_id, "pool": pool},
        )
    return user_id


def test_google_only_database_upgrades_with_data_intact(pg_url: str, pg_engine: Engine) -> None:
    drop_everything(pg_engine)
    config = alembic_config(pg_url)
    command.upgrade(config, GOOGLE_ONLY)

    with pg_engine.begin() as conn:
        user_id = _insert_user(conn, "Ada")
        conn.execute(
            text(
                "INSERT INTO auth_identities (id, user_id, provider, subject, email, "
                "email_verified, created_at) "
                "VALUES (:id, :user, 'google', 'google-sub-1', 'ada@example.com', true, now())"
            ),
            {"id": uuid.uuid4(), "user": user_id},
        )
        conn.execute(
            text(
                "INSERT INTO user_sessions (id, user_id, token_hash, csrf_token, created_at, "
                "last_seen_at, expires_at, absolute_expires_at) VALUES (:id, :user, :hash, "
                "'csrf', now(), now(), now() + interval '1 day', now() + interval '30 days')"
            ),
            {"id": uuid.uuid4(), "user": user_id, "hash": "a" * 64},
        )

    command.upgrade(config, "head")

    with pg_engine.connect() as conn:
        assert _version(conn) == HEAD
        identity = conn.execute(
            text("SELECT provider, subject, password_hash FROM auth_identities")
        ).one()
        assert tuple(identity) == ("google", "google-sub-1", None)
        assert conn.execute(text("SELECT count(*) FROM ratings")).scalar() == 4
        assert conn.execute(text("SELECT count(*) FROM user_sessions")).scalar() == 1
        assert conn.execute(text("SELECT username FROM users")).scalar() == "Ada"

    def insert_identity(conn: Connection, **values: object) -> None:
        params = {
            "id": uuid.uuid4(),
            "user": user_id,
            "provider": "password",
            "subject": "ada@example.com",
            "email": "ada@example.com",
            "hash": "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA",
            **values,
        }
        conn.execute(
            text(
                "INSERT INTO auth_identities (id, user_id, provider, subject, email, "
                "email_verified, password_hash, created_at) "
                "VALUES (:id, :user, :provider, :subject, :email, false, :hash, now())"
            ),
            params,
        )

    # New CHECK constraints are enforced by PostgreSQL itself.
    for bad in (
        {"hash": None},  # password identity without a hash
        {"subject": "other@example.com"},  # subject must equal the email
        {"provider": "google", "subject": "sub-2"},  # Google identity with a hash
        {"provider": "github", "hash": None},  # unknown provider
    ):
        with pg_engine.connect() as conn, pytest.raises(IntegrityError):
            insert_identity(conn, **bad)

    with pg_engine.begin() as conn:
        insert_identity(conn)
    # (provider, subject) stays unique: one password account per address.
    with pg_engine.connect() as conn, pytest.raises(IntegrityError):
        insert_identity(conn)
    # Usernames are unique regardless of case (expression index).
    with pg_engine.connect() as conn, pytest.raises(IntegrityError):
        _insert_user(conn, "ADA")

    command.downgrade(config, GOOGLE_ONLY)
    with pg_engine.connect() as conn:
        rows = conn.execute(text("SELECT provider, subject FROM auth_identities")).all()
        assert [tuple(r) for r in rows] == [("google", "google-sub-1")]
        assert "auth_tokens" not in inspect(conn).get_table_names()
        assert conn.execute(text("SELECT count(*) FROM ratings")).scalar() == 4

    command.upgrade(config, "head")
    with pg_engine.connect() as conn:
        assert _version(conn) == HEAD


def test_play_games_migration_downgrades_one_step_and_is_additive(
    pg_url: str, pg_engine: Engine
) -> None:
    config = alembic_config(pg_url)
    command.upgrade(config, "head")
    with pg_engine.connect() as conn:
        assert "play_games" in inspect(conn).get_table_names()
        assert {"ix_play_games_user_status", "uq_play_games_one_active_per_user"} <= {
            ix["name"] for ix in inspect(conn).get_indexes("play_games")
        }
        assert _checks(conn, "play_games") >= {
            "ck_play_games_skill_level_range",
            "ck_play_games_uci_elo_range",
            "ck_play_games_completed_has_result",
            "ck_play_games_active_has_no_result",
        }
    command.downgrade(config, "c7a2e9f15b38")
    with pg_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert "play_games" not in tables
        assert TABLES - {"play_games"} <= tables
        assert _version(conn) == "c7a2e9f15b38"
    command.upgrade(config, "head")
