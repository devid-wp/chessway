"""PostgreSQL lifecycle helper: every path runs against mocks, never a real server.

The fake server answers `psycopg.connect` the way PostgreSQL does (refused, timeout, missing
database, wrong password, starting up) and the fake runner stands in for `sudo rc-service`.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.devtools import pgctl
from app.devtools.pgctl import (
    Conn,
    DbState,
    Deps,
    PgctlError,
    UnsafeTestDatabase,
    assert_test_database,
    ensure_running,
    find_service,
    main,
    migration_status,
    probe,
    resolve_test_url,
    stop_service,
)
from tests.conftest import make_settings

PASSWORD = "s3cret-pw-value"
RC = "/usr/bin/rc-service"


class FakeServer:
    """A PostgreSQL stand-in plus the OpenRC service that controls it."""

    def __init__(self, tmp: Path, *, up: bool = False) -> None:
        self.up = up
        self.databases = {"chessway", "chessway_test", "postgres"}
        self.role_superuser = False
        self.role_createdb = False
        self.can_connect = True
        self.can_create = True
        self.createdb_exit = 0
        self.statements: list[str] = []
        self.answers: list[bool] = []
        self.questions: list[str] = []
        self.stream_result: tuple[int, str] = (0, "")
        self.streamed: list[list[str]] = []
        self.password_ok = True
        self.timeout = False
        self.starting_polls = 0  # answers "starting up" this many times after start
        self.never_ready = False
        self.start_exit = 0
        self.alembic_rows: list[tuple[str]] | None = [("head",)]
        self.commands: list[list[str]] = []
        self.connects: list[dict[str, Any]] = []
        self.init_dir = tmp / "init.d"
        self.started_dir = tmp / "started"
        self.init_dir.mkdir()
        self.started_dir.mkdir()
        (self.init_dir / "postgresql-17").touch()
        if up:
            self._mark_started()
        self.now = 0.0
        self.log: list[str] = []

    # -- service ---------------------------------------------------------------------
    def _mark_started(self) -> None:
        (self.started_dir / "postgresql-17").symlink_to("/etc/init.d/postgresql-17")

    def run(self, argv: list[str], timeout: float) -> int:
        self.commands.append(argv)
        if any(part.endswith("createdb") for part in argv):
            if self.createdb_exit == 0:
                self.databases.add(argv[-1])
            return self.createdb_exit
        action = argv[-1]
        link = self.started_dir / "postgresql-17"
        if action == "start":
            if self.start_exit:
                return self.start_exit
            if not link.is_symlink():
                self._mark_started()
            self.up = not self.never_ready
        elif action == "stop":
            link.unlink(missing_ok=True)
            self.up = False
        return 0

    # -- psycopg ---------------------------------------------------------------------
    @contextmanager
    def connect(self, **kwargs: Any) -> Iterator[Any]:
        self.connects.append(kwargs)
        if self.timeout:
            raise psycopg.OperationalError("connection failed: timeout expired")
        if not self.up:
            raise psycopg.OperationalError(
                f'connection failed: connection to server at "127.0.0.1", port 5432 failed: '
                f"Connection refused (password {kwargs.get('password')})"
            )
        if self.starting_polls > 0:
            self.starting_polls -= 1
            raise psycopg.errors.CannotConnectNow("the database system is starting up")
        if not self.password_ok:
            raise psycopg.errors.InvalidPassword(
                f'password authentication failed for user "{kwargs["user"]}"'
            )
        if kwargs["dbname"] not in self.databases:
            raise psycopg.errors.InvalidCatalogName(f'database "{kwargs["dbname"]}" does not exist')
        dbname = kwargs["dbname"]

        def execute(sql: str) -> Any:
            if sql.startswith("CREATE DATABASE"):
                self.statements.append(sql)
                self.databases.add(sql.split('"')[1])
                return SimpleNamespace(fetchone=lambda: None)
            if "rolsuper" in sql:
                row = (self.role_superuser, self.role_createdb, True)
                return SimpleNamespace(fetchone=lambda: row)
            if "has_database_privilege" in sql:
                priv = (self.can_connect, self.can_create, "chessway")
                return SimpleNamespace(fetchone=lambda: priv)
            if "current_database" in sql:
                return SimpleNamespace(fetchone=lambda: (dbname,))
            if self.alembic_rows is None:
                raise psycopg.errors.UndefinedTable('relation "alembic_version" does not exist')
            rows = self.alembic_rows
            return SimpleNamespace(fetchone=lambda: rows[0] if rows else None)

        yield SimpleNamespace(info=SimpleNamespace(server_version=170011), execute=execute)

    # -- deps --------------------------------------------------------------------------
    def deps(self, *, root: bool = False, tty: bool = True, sudo: bool = True) -> Deps:
        deps = Deps(
            connect=self.connect,
            runner=self.run,
            sleep=self._sleep,
            clock=lambda: self.now,
            is_root=lambda: root,
            has_tty=lambda: tty,
            which=lambda name: {
                "rc-service": RC,
                "sudo": "/usr/bin/sudo" if sudo else None,
                "createdb": "/usr/bin/createdb",
                "runuser": "/usr/bin/runuser",
                "make": "/usr/bin/make",
            }.get(name),
            init_dir=self.init_dir,
            started_dir=self.started_dir,
            out=self.log.append,
            ask=self._ask,
            stream=self._stream,
        )
        return deps

    def _ask(self, question: str) -> bool:
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else False

    def _stream(self, argv: list[str], timeout: float, cwd: Path) -> tuple[int, str]:
        self.streamed.append(argv)
        return self.stream_result

    def _sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def server(tmp_path: Path) -> FakeServer:
    return FakeServer(tmp_path)


@pytest.fixture
def target() -> Conn:
    return Conn("localhost", 5432, "chessway", PASSWORD, "chessway")


def messages(server: FakeServer) -> str:
    return "\n".join(server.log)


# --- Already running / stopped -------------------------------------------------------------


def test_running_server_is_left_alone(server: FakeServer, target: Conn, tmp_path: Path) -> None:
    server.up = True
    marker = tmp_path / "marker"

    started = ensure_running(target, server.deps(), marker=marker, env={})

    assert started is False
    assert server.commands == []  # no start, no restart
    assert not marker.exists()


def test_stopped_server_is_started_through_sudo_and_openrc(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    marker = tmp_path / "marker"

    started = ensure_running(target, server.deps(), marker=marker, env={})

    assert started is True
    assert server.commands == [["/usr/bin/sudo", RC, "postgresql-17", "start"]]
    assert marker.read_text().strip() == "postgresql-17"


def test_root_needs_no_sudo(server: FakeServer, target: Conn) -> None:
    ensure_running(target, server.deps(root=True), env={})
    assert server.commands[-1] == [RC, "postgresql-17", "start"]


def test_without_a_terminal_sudo_never_prompts(tmp_path: Path, target: Conn) -> None:
    server = FakeServer(tmp_path)
    ensure_running(target, server.deps(tty=False), env={})
    assert server.commands == [["/usr/bin/sudo", "-n", RC, "postgresql-17", "start"]]


def test_server_that_is_still_starting_is_waited_for(server: FakeServer, target: Conn) -> None:
    server.starting_polls = 3

    assert ensure_running(target, server.deps(), env={}) is True
    assert len([c for c in server.commands if c[-1] == "start"]) == 1  # started once


def test_service_started_but_not_accepting_is_not_started_again(
    server: FakeServer, target: Conn
) -> None:
    server.up = False
    server._mark_started()
    server.never_ready = True  # nothing ever answers

    with pytest.raises(PgctlError, match="did not accept connections within 30s"):
        ensure_running(target, server.deps(), env={})

    assert server.commands == []  # we never start or restart a service OpenRC says is started


def test_no_start_mode_only_reports(server: FakeServer, target: Conn) -> None:
    with pytest.raises(PgctlError, match="make db-start"):
        ensure_running(target, server.deps(), start=False, env={})
    assert server.commands == []


# --- Failures --------------------------------------------------------------------------------


def test_startup_failure_reports_the_manual_command(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    server.start_exit = 1
    marker = tmp_path / "marker"

    with pytest.raises(PgctlError) as err:
        ensure_running(target, server.deps(), marker=marker, env={})

    text = str(err.value)
    assert "failed (exit 1)" in text
    assert f"sudo {RC} postgresql-17 start" in text
    assert not marker.exists()  # nothing was started, so nothing to stop later


def test_start_that_never_accepts_connections_times_out_and_keeps_the_marker(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    server.never_ready = True
    marker = tmp_path / "marker"

    with pytest.raises(PgctlError, match="did not accept connections within 5s"):
        ensure_running(target, server.deps(), marker=marker, timeout=5, env={})

    assert marker.exists()  # the caller can still stop what we started


def test_connection_timeout_is_classified(server: FakeServer, target: Conn) -> None:
    server.up = True
    server.timeout = True
    check = probe(target, server.deps())
    assert check.state is DbState.TIMEOUT
    assert not check.server_up


def test_command_timeout_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def hang(*_: Any, **__: Any) -> Any:
        raise subprocess.TimeoutExpired("sudo", 1)

    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(PgctlError, match="did not finish within"):
        pgctl.run_command(["sudo", "x"], 1)


def test_missing_openrc_service_and_missing_sudo(server: FakeServer, target: Conn) -> None:
    (server.init_dir / "postgresql-17").unlink()
    with pytest.raises(PgctlError, match="not installed"):
        ensure_running(target, server.deps(), env={})

    (server.init_dir / "postgresql-17").touch()
    with pytest.raises(PgctlError, match="sudo not found"):
        ensure_running(target, server.deps(sudo=False), env={})


def test_service_name_override_must_look_like_a_postgresql_service(server: FakeServer) -> None:
    with pytest.raises(PgctlError, match="Refusing service name"):
        find_service(server.deps(), {"PG_SERVICE": "sshd; rm -rf /"})


@pytest.mark.parametrize(
    ("setup", "state"),
    [
        ("missing_db", DbState.MISSING),
        ("bad_password", DbState.AUTH),
        ("refused", DbState.UNREACHABLE),
    ],
)
def test_probe_classifies_failures(
    server: FakeServer, target: Conn, setup: str, state: DbState
) -> None:
    server.up = setup != "refused"
    if setup == "missing_db":
        server.databases.discard("chessway")
    if setup == "bad_password":
        server.password_ok = False

    assert probe(target, server.deps()).state is state


def test_the_password_never_appears_in_output(server: FakeServer, target: Conn) -> None:
    check = probe(target, server.deps())  # refused; the fake echoes the password in its message
    assert PASSWORD not in check.detail
    assert PASSWORD not in repr(target)


# --- Stop semantics ---------------------------------------------------------------------------


def test_service_that_was_already_running_is_never_stopped(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    server.up = True
    server._mark_started()
    marker = tmp_path / "marker"
    deps = server.deps()

    ensure_running(target, deps, marker=marker, env={})  # make dev start
    stopped = stop_service(target, deps, marker=marker, env={})  # make dev exit

    assert stopped is False
    assert server.commands == []
    assert server.up
    assert "leaving it running" in messages(server)


def test_service_started_by_us_is_stopped_and_the_marker_removed(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    marker = tmp_path / "marker"
    deps = server.deps()
    ensure_running(target, deps, marker=marker, env={})

    assert stop_service(target, deps, marker=marker, env={}) is True

    assert server.commands[-1] == ["/usr/bin/sudo", RC, "postgresql-17", "stop"]
    assert not server.up
    assert not marker.exists()


def test_stop_failure_keeps_the_marker_and_says_how_to_stop_manually(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    marker = tmp_path / "marker"
    ensure_running(target, server.deps(), marker=marker, env={})
    real_run = server.run

    def failing_stop(argv: list[str], timeout: float) -> int:
        return 1 if argv[-1] == "stop" else real_run(argv, timeout)

    server.run = failing_stop  # type: ignore[method-assign]

    with pytest.raises(PgctlError, match=f"sudo {RC} postgresql-17 stop"):
        stop_service(target, server.deps(), marker=marker, env={})

    assert marker.exists()


def test_marker_with_a_hostile_service_name_is_refused(
    server: FakeServer, target: Conn, tmp_path: Path
) -> None:
    marker = tmp_path / "marker"
    marker.write_text("sshd\n")
    with pytest.raises(PgctlError, match="invalid service name"):
        stop_service(target, server.deps(), marker=marker, env={})
    assert server.commands == []


def test_stopping_an_already_stopped_server_is_a_no_op(server: FakeServer, target: Conn) -> None:
    deps = server.deps()
    assert stop_service(target, deps, env={}) is False
    assert server.commands == []


# --- Test database safety ---------------------------------------------------------------------


def settings(**kw: Any) -> Any:
    return make_settings(postgres_db="chessway", postgres_password=PASSWORD, **kw)


def test_test_database_is_derived_from_the_dev_database_name() -> None:
    url = resolve_test_url(settings())
    assert url.database == "chessway_test"
    assert url.drivername == "postgresql+psycopg"


@pytest.mark.parametrize(
    ("explicit", "reason"),
    [
        ("postgresql+psycopg://u:p@localhost:5432/chessway", "must end in '_test'"),
        ("postgresql+psycopg://u:p@localhost:5432/production", "must end in '_test'"),
        ("postgresql+psycopg://u:p@db.example.com:5432/chessway_test", "on this machine"),
        ("postgresql+psycopg://u:p@10.0.0.5/chessway_test", "on this machine"),
        ("sqlite:///chessway_test", "not a PostgreSQL URL"),
        ("not a url", "not a valid database URL"),
        ("postgresql+psycopg://u:p@localhost/", "must end in '_test'"),
    ],
)
def test_wrong_test_database_urls_are_refused(explicit: str, reason: str) -> None:
    with pytest.raises(UnsafeTestDatabase, match=reason) as err:
        resolve_test_url(settings(), explicit)
    assert ":p@" not in str(err.value)  # credentials are never echoed


def test_the_development_database_is_refused_even_with_a_test_suffix() -> None:
    dev = make_settings(postgres_db="scratch_test", postgres_password=PASSWORD)
    with pytest.raises(UnsafeTestDatabase, match="development database"):
        resolve_test_url(dev, "postgresql+psycopg://u:p@localhost/scratch_test")


def test_local_explicit_test_url_is_accepted() -> None:
    url = resolve_test_url(settings(), "postgresql+psycopg://u:p@127.0.0.1:5433/other_test")
    assert url.database == "other_test"


def test_play_mode_cannot_run_the_postgres_tests() -> None:
    with pytest.raises(UnsafeTestDatabase, match="SQLITE_PATH"):
        resolve_test_url(settings(sqlite_path="x.db"))


def test_a_live_connection_to_chessway_is_refused_before_any_drop(
    server: FakeServer,
) -> None:
    server.up = True
    with (
        server.connect(dbname="chessway", user="u", password="p") as conn,
        pytest.raises(UnsafeTestDatabase, match="'chessway'"),
    ):
        assert_test_database(_SqlAdapter(conn), settings())
    with server.connect(dbname="chessway_test", user="u", password="p") as conn:
        assert_test_database(_SqlAdapter(conn), settings())  # no error


class _SqlAdapter:
    """Lets the SQLAlchemy-style `execute(text(...)).scalar()` run on the psycopg fake."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, statement: Any) -> Any:
        row = self._conn.execute(str(statement)).fetchone()
        return SimpleNamespace(scalar=lambda: row[0])


def test_check_test_refuses_a_missing_test_database_with_the_create_command(
    server: FakeServer,
) -> None:
    server.up = True
    server.databases.discard("chessway_test")

    with pytest.raises(PgctlError, match="createdb --owner=chessway chessway_test"):
        pgctl.check_test_database(settings(), server.deps(), {})


def test_check_test_never_connects_to_the_development_database(server: FakeServer) -> None:
    server.up = True
    pgctl.check_test_database(settings(), server.deps(), {})
    assert {c["dbname"] for c in server.connects} == {"chessway_test"}


def test_check_test_rejects_an_explicit_dev_url(server: FakeServer) -> None:
    server.up = True
    env = {pgctl.TEST_URL_ENV: "postgresql+psycopg://u:p@localhost/chessway"}
    with pytest.raises(UnsafeTestDatabase):
        pgctl.check_test_database(settings(), server.deps(), env)
    assert server.connects == []  # refused before any connection was attempted


# --- Migrations: read-only ---------------------------------------------------------------------


def _revisions() -> tuple[str, str]:
    script = ScriptDirectory.from_config(Config(str(pgctl.BACKEND_DIR / "alembic.ini")))
    revs = [r.revision for r in script.walk_revisions()]  # head first
    return revs[0], revs[1]


def test_migration_status_reports_without_applying(server: FakeServer, target: Conn) -> None:
    server.up = True
    head, previous = _revisions()

    server.alembic_rows = [(head,)]
    assert migration_status(target, server.deps()).state == "current"

    server.alembic_rows = [(previous,)]
    status = migration_status(target, server.deps())
    assert (status.state, status.pending) == ("pending", 1)

    server.alembic_rows = None  # alembic_version table does not exist
    assert migration_status(target, server.deps()).state == "unmigrated"

    server.alembic_rows = [("zzzz_unknown",)]
    assert migration_status(target, server.deps()).state == "unknown"
    # The check opens read-only sessions and never runs the migration command.
    assert all("read_only" in c["options"] for c in server.connects)
    assert server.commands == []


# --- CLI -----------------------------------------------------------------------------------------


def run_cli(server: FakeServer, *argv: str, **deps_kw: Any) -> tuple[int, str]:
    deps = server.deps(**deps_kw)
    code = main(list(argv), deps=deps, settings=settings(), env={"PG_SLOT": "17"})
    return code, messages(server)


def test_cli_ensure_no_start_fails_with_a_hint_when_stopped(
    server: FakeServer, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = run_cli(server, "ensure", "--no-start")
    assert code == 1
    assert "make db-start" in capsys.readouterr().err
    assert server.commands == []


def test_cli_ensure_checks_both_databases_without_touching_a_running_server(
    server: FakeServer,
) -> None:
    server.up = True
    server.databases.discard("chessway_test")

    code, out = run_cli(server, "ensure")

    assert code == 0  # the dev database is fine; a missing test database is only a warning
    assert "test database chessway_test is missing" in out
    assert server.commands == []


def test_cli_ensure_fails_when_the_dev_database_is_missing(
    server: FakeServer, capsys: pytest.CaptureFixture[str]
) -> None:
    server.up = True
    server.databases.discard("chessway")

    code, _ = run_cli(server, "ensure")

    assert code == 1
    assert "createdb" in capsys.readouterr().err


def test_cli_status_is_read_only_and_flags_a_missing_test_database(server: FakeServer) -> None:
    server.up = True
    server.databases.discard("chessway_test")

    code, out = run_cli(server, "status")

    assert code == 1
    assert "createdb --owner=chessway chessway_test" in out
    assert "development" in out
    assert PASSWORD not in out
    assert server.commands == []


def test_cli_status_when_stopped_does_not_start_anything(server: FakeServer) -> None:
    code, out = run_cli(server, "status")
    assert code == 1
    assert "NOT reachable" in out
    assert "stopped" in out
    assert server.commands == []


def test_cli_migrations_exit_codes(server: FakeServer) -> None:
    server.up = True
    head, previous = _revisions()
    server.alembic_rows = [(head,)]
    assert run_cli(server, "migrations")[0] == 0
    server.alembic_rows = [(previous,)]
    code, out = run_cli(server, "migrations")
    assert code == 2
    assert "never applied automatically" in out
    assert server.commands == []


def test_cli_stop_with_marker_of_an_already_running_server_does_nothing(
    server: FakeServer, tmp_path: Path
) -> None:
    server.up = True
    code, out = run_cli(server, "stop", "--marker", str(tmp_path / "absent"))
    assert code == 0
    assert "leaving it running" in out
    assert server.commands == []
