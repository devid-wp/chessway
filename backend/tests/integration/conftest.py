"""PostgreSQL integration tests: same fixtures as the unit suite, real server.

Enabled only on request, so `make test` / CI never need a database:

    make test-postgres                       # derives the URL from .env (<POSTGRES_DB>_test)
    CHESSWAY_TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost:5432/chessway_test \\
        .venv/bin/pytest tests/integration

Safety, enforced here in code (not only documented):

* The target comes from `app.devtools.pgctl.resolve_test_url`: a local PostgreSQL database whose
  name ends in `_test` and differs from the development database. Anything else aborts the run.
* The live connection is re-checked with `SELECT current_database()` before any table is
  dropped or truncated.
* The application's own engine (the development database) is blocked by tests/conftest.py.

When enabled, an unreachable server is an error, not a skip: a green run must mean the tests
really ran against PostgreSQL.
"""

from __future__ import annotations

import email
import email.policy
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.config import get_settings
from app.core.mail import OutboxMailer, OutgoingEmail
from app.db.models import Base
from app.devtools.pgctl import (
    TEST_URL_ENV,
    UnsafeTestDatabase,
    assert_test_database,
    resolve_test_url,
)
from tests.conftest import TOKEN_RE, make_settings

BACKEND = Path(__file__).resolve().parents[2]
INTEGRATION_DIR = Path(__file__).resolve().parent
URL_ENV = TEST_URL_ENV
ENABLE_ENV = "CHESSWAY_PG_TESTS"


def _database_url() -> str | None:
    """The one database these tests may use, or None when they are not requested."""
    explicit = os.environ.get(URL_ENV)
    if not explicit and os.environ.get(ENABLE_ENV) != "1":
        return None
    try:
        return resolve_test_url(get_settings(), explicit).render_as_string(hide_password=False)
    except UnsafeTestDatabase as exc:
        pytest.exit(f"Refusing to run the PostgreSQL tests: {exc}", returncode=2)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    enabled = _database_url() is not None
    skip = pytest.mark.skip(
        reason=f"PostgreSQL integration tests: run `make test-postgres` or set {URL_ENV}"
    )
    for item in items:
        if INTEGRATION_DIR in Path(str(item.fspath)).resolve().parents:
            item.add_marker(pytest.mark.postgres)
            if not enabled:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def pg_url() -> str:
    url = _database_url()
    if url is None:  # pragma: no cover - collection already skipped these
        pytest.skip("PostgreSQL integration tests are disabled")
    parsed = make_url(url)
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SHOW server_version")).scalar()
            # The connection itself must be the test database, whatever the URL said.
            assert_test_database(conn, get_settings())
    except UnsafeTestDatabase as exc:
        pytest.exit(f"Refusing to run: {exc}", returncode=2)
    except Exception as exc:
        # Explicitly requested but unreachable: fail, never silently skip.
        pytest.exit(
            f"PostgreSQL test database {parsed.render_as_string(hide_password=True)} "
            f"is not reachable: {type(exc).__name__}: {str(exc).splitlines()[0]}. "
            "Start it with `make db-start`; create it with the command in `make db-status`.",
            returncode=1,
        )
    finally:
        engine.dispose()
    print(f"\n[integration] PostgreSQL {version} at {parsed.render_as_string(hide_password=True)}")
    return url


@pytest.fixture(scope="session")
def pg_engine(pg_url: str) -> Iterator[Engine]:
    engine = create_engine(pg_url, poolclass=NullPool)
    yield engine
    engine.dispose()


def alembic_config(url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["configure_logger"] = False
    return config


def drop_everything(engine: Engine) -> None:
    """Remove every Chessway table (and Alembic's) without needing schema ownership."""
    names = [*Base.metadata.tables, "alembic_version"]
    with engine.begin() as conn:
        assert_test_database(conn, get_settings())  # never drop tables anywhere else
        for name in names:
            conn.execute(text(f'DROP TABLE IF EXISTS "{name}" CASCADE'))


@pytest.fixture
def migrated(pg_url: str, pg_engine: Engine) -> str:
    """A database at the latest migration with no rows in it."""
    command.upgrade(alembic_config(pg_url), "head")
    tables = ", ".join(f'"{name}"' for name in Base.metadata.tables)
    with pg_engine.begin() as conn:
        assert_test_database(conn, get_settings())
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    return pg_url


# Overrides tests/conftest.py's SQLite engine; `db`, `session_factory` and `api`
# then run against PostgreSQL unchanged.
@pytest.fixture
async def engine(migrated: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated, pool_size=10, max_overflow=0)
    yield engine
    await engine.dispose()


class OutboxReader(OutboxMailer):
    """The real development outbox, plus helpers to read what it wrote."""

    def __init__(self, directory: Path) -> None:
        super().__init__(make_settings(mail_outbox_dir=str(directory)))

    def files(self) -> list[Path]:
        if not self.directory.exists():
            return []
        return sorted(self.directory.glob("*.eml"))

    @property
    def sent(self) -> list[OutgoingEmail]:
        messages = []
        for path in self.files():
            parsed: Any = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
            messages.append(
                OutgoingEmail(
                    to=str(parsed["To"]),
                    subject=str(parsed["Subject"]),
                    text=parsed.get_content(),
                    template=str(parsed["X-Chessway-Template"]),
                )
            )
        return messages

    def to(self, address: str, template: str | None = None) -> list[OutgoingEmail]:
        return [
            m for m in self.sent if m.to == address and (template is None or m.template == template)
        ]

    def token(self, address: str, template: str) -> str:
        messages = self.to(address, template)
        assert messages, f"no {template} email to {address} in {self.directory}"
        match = TOKEN_RE.search(messages[-1].text)
        assert match, messages[-1].text
        return match.group(1)


@pytest.fixture
def mailer(tmp_path: Path) -> OutboxReader:
    return OutboxReader(tmp_path / "outbox")
