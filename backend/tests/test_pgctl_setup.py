"""`pgctl setup` and `pgctl verify` (make db-setup / make db-verify), all against mocks."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.devtools import pgctl
from app.devtools.pgctl import (
    Conn,
    PgctlError,
    UnsafeTestDatabase,
    create_test_database,
    main,
    parse_pytest_summary,
    run_verify,
)
from tests.test_pgctl import PASSWORD, FakeServer, messages, settings
from tests.test_pgctl import _revisions as revisions

RC = "/usr/bin/rc-service"
GOOD_RUN = "=== 29 passed, 3 skipped, 2 warnings in 12.3s ==="


@pytest.fixture
def server(tmp_path: Path) -> FakeServer:
    fake = FakeServer(tmp_path, up=True)
    fake.alembic_rows = [(revisions()[0],)]  # migrated to head
    return fake


def run(server: FakeServer, command: str, env: dict[str, str] | None = None) -> tuple[int, str]:
    code = main(
        [command], deps=server.deps(), settings=settings(), env={"PG_SLOT": "17", **(env or {})}
    )
    return code, messages(server)


def dbs_touched(server: FakeServer) -> set[str]:
    return {c["dbname"] for c in server.connects}


# --- setup: happy path and service handling -------------------------------------------------


def test_setup_on_a_running_server_changes_nothing(server: FakeServer) -> None:
    code, out = run(server, "setup")

    assert code == 0
    assert server.commands == []  # no start, no restart, no createdb
    assert server.statements == []
    assert "already running and was left untouched" in out
    assert "Alembic configuration is valid" in out
    assert "up to date" in out
    assert PASSWORD not in out
    assert "Result: complete" in out


def test_setup_starts_a_stopped_server_and_leaves_it_running(
    tmp_path: Path,
) -> None:
    server = FakeServer(tmp_path, up=False)
    server.alembic_rows = [(revisions()[0],)]

    code, out = run(server, "setup")

    assert code == 0
    assert server.commands == [["/usr/bin/sudo", RC, "postgresql-17", "start"]]
    assert not any(c[-1] == "stop" for c in server.commands)  # never stopped by setup
    assert "left running" in out


def test_startup_failure_stops_setup_with_the_manual_command(tmp_path: Path) -> None:
    server = FakeServer(tmp_path, up=False)
    server.start_exit = 1

    code, out = run(server, "setup")

    assert code == 1
    assert f"sudo {RC} postgresql-17 start" in out
    assert "[FAIL" in out
    assert server.connects[-1]["dbname"] == "chessway"  # only probes; nothing was created
    assert server.statements == []


def test_connection_failure_and_timeout_are_reported_not_hidden(tmp_path: Path) -> None:
    server = FakeServer(tmp_path, up=True)
    server.timeout = True

    code, out = run(server, "setup")

    assert code == 1
    assert "did not accept connections" in out
    assert "timeout expired" in out
    assert PASSWORD not in out


def test_wrong_password_is_a_failure_and_no_role_is_touched(server: FakeServer) -> None:
    server.password_ok = False

    code, out = run(server, "setup")

    assert code == 1
    assert "auth_failed" in out
    assert "POSTGRES_PASSWORD" in out
    assert server.statements == [] and server.commands == []


# --- setup: the test database ---------------------------------------------------------------


def test_missing_test_database_declined_creates_nothing(server: FakeServer) -> None:
    server.databases.discard("chessway_test")
    server.answers = [False]

    code, out = run(server, "setup")

    assert code == 1
    assert len(server.questions) == 1
    assert "creation declined" in out
    assert "sudo -u postgres createdb --owner=chessway chessway_test" in out
    assert server.statements == [] and server.commands == []
    assert "chessway_test" not in server.databases


def test_the_confirmation_shows_the_exact_command(server: FakeServer) -> None:
    server.databases.discard("chessway_test")
    server.answers = [False]

    _, out = run(server, "setup")

    assert "Will run: /usr/bin/sudo -u postgres /usr/bin/createdb --port 5432" in out
    assert "--owner=chessway chessway_test" in out
    assert "'chessway', existing roles and passwords are not touched" in out


def test_accepted_confirmation_creates_the_test_database_through_postgres_user(
    server: FakeServer,
) -> None:
    server.databases.discard("chessway_test")
    server.answers = [True]

    code, out = run(server, "setup")

    assert code == 0
    assert server.commands == [
        [
            "/usr/bin/sudo",
            "-u",
            "postgres",
            "/usr/bin/createdb",
            "--port",
            "5432",
            "--owner=chessway",
            "chessway_test",
        ]
    ]
    assert "chessway_test" in server.databases
    assert "Created test database 'chessway_test'" in out


def test_role_with_createdb_uses_sql_and_needs_no_sudo(server: FakeServer) -> None:
    server.databases.discard("chessway_test")
    server.role_createdb = True
    server.answers = [True]

    code, _ = run(server, "setup")

    assert code == 0
    assert server.statements == ['CREATE DATABASE "chessway_test"']
    assert server.commands == []


def test_failed_creation_is_reported_with_the_manual_command(server: FakeServer) -> None:
    server.databases.discard("chessway_test")
    server.answers = [True]
    server.createdb_exit = 2

    code, out = run(server, "setup")

    assert code == 1
    assert "createdb failed (exit 2)" in out
    assert "chessway_test" not in server.databases


def test_without_a_terminal_confirmation_defaults_to_no(
    server: FakeServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert pgctl.ask_yes_no("Create?") is False
    assert "treating it as 'no'" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("typed", "expected"),
    [("y", True), ("YES", True), ("", False), ("n", False), ("yep", False)],
)
def test_only_y_or_yes_confirms(
    monkeypatch: pytest.MonkeyPatch, typed: str, expected: bool
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: typed)
    assert pgctl.ask_yes_no("Create?") is expected


def test_ctrl_c_at_the_prompt_exits_130_and_creates_nothing(server: FakeServer) -> None:
    server.databases.discard("chessway_test")

    def interrupt(question: str) -> bool:
        raise KeyboardInterrupt

    deps = server.deps()
    deps.ask = interrupt
    code = main(["setup"], deps=deps, settings=settings(), env={"PG_SLOT": "17"})

    assert code == 130
    assert server.statements == [] and server.commands == []
    assert "Interrupted" in messages(server)


# --- setup: development database protection ------------------------------------------------------


def test_missing_development_database_is_never_created(server: FakeServer) -> None:
    server.databases.discard("chessway")
    server.answers = [True]  # even a "yes" lying around must not matter

    code, out = run(server, "setup")

    assert code == 1
    assert "Setup never creates it" in out
    assert "sudo -u postgres createdb --owner=chessway chessway" in out
    assert server.statements == [] and server.commands == []
    assert server.questions == []  # not even offered


@pytest.mark.parametrize(
    "name", ["chessway", "chessway_test_x", "other_test", "Chessway_test", "x; drop"]
)
def test_create_refuses_anything_but_the_derived_test_name(server: FakeServer, name: str) -> None:
    dev = Conn("localhost", 5432, "chessway", PASSWORD, "chessway")
    with pytest.raises(UnsafeTestDatabase):
        create_test_database(dev, dev.with_db(name), None, server.deps())
    assert server.questions == [] and server.statements == [] and server.commands == []


def test_create_refuses_another_server_or_role(server: FakeServer) -> None:
    dev = Conn("localhost", 5432, "chessway", PASSWORD, "chessway")
    for other in (
        Conn("db.example.com", 5432, "chessway", PASSWORD, "chessway_test"),
        Conn("localhost", 5433, "chessway", PASSWORD, "chessway_test"),
        Conn("localhost", 5432, "postgres", PASSWORD, "chessway_test"),
    ):
        with pytest.raises(UnsafeTestDatabase):
            create_test_database(dev, other, None, server.deps())


def test_wrong_explicit_test_url_stops_setup_before_any_connection(server: FakeServer) -> None:
    env = {pgctl.TEST_URL_ENV: "postgresql+psycopg://u:p@localhost/chessway"}

    code, out = run(server, "setup", env)

    assert code == 1
    assert "must end in '_test'" in out
    assert server.connects == [] and server.commands == []


def test_non_default_test_database_is_not_created_by_setup(server: FakeServer) -> None:
    env = {pgctl.TEST_URL_ENV: "postgresql+psycopg://chessway:p@localhost:5432/other_test"}

    code, out = run(server, "setup", env)

    assert code == 1
    assert "will not create it" in out
    assert server.questions == [] and server.statements == []


# --- setup: roles and migrations ---------------------------------------------------------------


def test_test_role_without_create_permission_fails_but_dev_only_warns(server: FakeServer) -> None:
    server.can_create = False

    code, out = run(server, "setup")

    assert code == 1
    assert "[WARN  ] development chessway: role 'chessway' cannot CREATE" in out
    assert "[FAIL  ] test chessway_test: role 'chessway' cannot CREATE" in out


def test_superuser_role_is_reported_but_never_changed(server: FakeServer) -> None:
    server.role_superuser = True

    code, out = run(server, "setup")

    assert code == 0
    assert "SUPERUSER" in out
    assert server.commands == [] and server.statements == []


def test_pending_migrations_are_reported_and_never_applied(server: FakeServer) -> None:
    server.alembic_rows = [(revisions()[1],)]

    code, out = run(server, "setup")

    assert code == 0  # a warning, not a failure
    assert "1 pending migration" in out
    assert "make migrate" in out
    assert server.statements == [] and server.commands == []


def test_broken_alembic_configuration_is_a_failure(server: FakeServer, tmp_path: Path) -> None:
    head, problems = pgctl.alembic_config_problems(tmp_path / "missing.ini")
    assert head is None and "not found" in problems[0]


def test_setup_never_connects_to_other_databases_than_the_three_it_names(
    server: FakeServer,
) -> None:
    server.databases.discard("chessway_test")
    server.answers = [True]
    server.role_createdb = True

    run(server, "setup")

    assert dbs_touched(server) <= {"chessway", "chessway_test", "postgres"}


# --- verify -------------------------------------------------------------------------------------


def test_verify_runs_make_test_postgres_and_reports_counts(server: FakeServer) -> None:
    server.stream_result = (0, GOOD_RUN)

    code, out = run(server, "verify")

    assert code == 0
    assert server.streamed == [["/usr/bin/make", "--no-print-directory", "test-postgres"]]
    assert "29 passed, 0 failed, 3 skipped" in out
    assert "3 test(s) were skipped" in out
    assert dbs_touched(server) == {"chessway_test"}  # the development database is never opened


def test_verify_reports_failures(server: FakeServer) -> None:
    server.stream_result = (1, "=== 2 failed, 20 passed, 1 skipped in 3s ===")

    code, out = run(server, "verify")

    assert code == 1
    assert "20 passed, 2 failed, 1 skipped" in out
    assert "[FAIL" in out


def test_verify_fails_when_nothing_really_ran(server: FakeServer) -> None:
    server.stream_result = (0, "=== 29 skipped in 1s ===")
    code, out = run(server, "verify")
    assert code == 1
    assert "did not really run" in out


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@localhost/chessway",  # development database
        "postgresql+psycopg://u:p@localhost/other_test",  # a test db, but not chessway_test
        "postgresql+psycopg://u:p@db.example.com/chessway_test",  # not local
        "sqlite:///chessway_test",
    ],
)
def test_verify_refuses_a_wrong_test_url_without_running_anything(
    server: FakeServer, url: str
) -> None:
    code, out = run(server, "verify", {pgctl.TEST_URL_ENV: url})

    assert code == 1
    assert server.streamed == [] and server.connects == []
    assert "[FAIL" in out


def test_verify_with_postgresql_down_does_not_start_it_or_run_tests(tmp_path: Path) -> None:
    server = FakeServer(tmp_path, up=False)

    code, out = run(server, "verify")

    assert code == 1
    assert "make db-setup" in out
    assert server.commands == [] and server.streamed == []


def test_verify_with_a_missing_test_database_points_to_setup(server: FakeServer) -> None:
    server.databases.discard("chessway_test")
    code, out = run(server, "verify")
    assert code == 1
    assert "createdb --owner=chessway chessway_test" in out
    assert server.streamed == []


def test_verify_timeout_and_ctrl_c(server: FakeServer) -> None:
    def timeout(argv: list[str], t: float, cwd: Path) -> tuple[int, str]:
        raise PgctlError("`make test-postgres` did not finish within 1800s and was stopped.")

    deps = server.deps()
    deps.stream = timeout
    assert run_verify(settings(), deps, env={}) == 1

    def interrupt(argv: list[str], t: float, cwd: Path) -> tuple[int, str]:
        raise KeyboardInterrupt

    deps.stream = interrupt
    with pytest.raises(KeyboardInterrupt):
        run_verify(settings(), deps, env={})
    assert "Interrupted" in messages(server)


def test_summary_parser() -> None:
    assert parse_pytest_summary("noise\n" + GOOD_RUN + "\n") == {
        "passed": 29,
        "skipped": 3,
        "warning": 2,
    }
    assert parse_pytest_summary("=== 1 failed, 2 errors, 5 passed in 1s ===")["error"] == 2
    assert parse_pytest_summary("no summary here") == {}
