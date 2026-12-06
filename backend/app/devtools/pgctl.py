"""Local PostgreSQL lifecycle and database-safety checks for development.

    python -m app.devtools.pgctl status             # read-only report (never needs root)
    python -m app.devtools.pgctl ensure             # start the OpenRC service if it is stopped
    python -m app.devtools.pgctl ensure --no-start  # only verify, with a hint when it is down
    python -m app.devtools.pgctl stop               # stop the OpenRC service
    python -m app.devtools.pgctl check-test         # is the *test* database safe and ready?
    python -m app.devtools.pgctl migrations         # pending migrations of the dev DB (read-only)
    python -m app.devtools.pgctl setup              # start, verify, offer to create the test DB
    python -m app.devtools.pgctl verify             # run `make test-postgres` and report the counts

(Normally used through `scripts/pgctl` and the `make db-*` targets.)

Rules this module enforces in code:

* A running server is never restarted. With `--marker FILE`, `ensure` records the
  service only when *it* started it, and `stop --marker FILE` stops only such a service.
* `setup` may create exactly one database, `<POSTGRES_DB>_test`, after an explicit
  confirmation that shows the command. It never creates, drops or alters the development
  database, roles or passwords, and never stops the server.
* Migrations are never applied here (only compared with the Alembic heads), and no
  database is ever created, dropped or reset.
* The integration tests may only touch `<POSTGRES_DB>_test` on a local server
  (`resolve_test_url`), which the test fixtures re-verify with `current_database()`.
* Privilege: one `rc-service` call through `sudo` (or directly as root), with the absolute
  path so a narrow sudoers rule can match it. Without a terminal `sudo -n` is used, so a
  password prompt can never hang a non-interactive run. Passwords are never printed.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import psycopg
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from app.core.config import Settings, get_settings

LOCAL_HOSTS = frozenset({"", "localhost", "127.0.0.1", "::1"})
SERVICE_RE = re.compile(r"^postgresql-\d+(\.\d+)?$")
DEFAULT_SLOT = "17"
CONNECT_TIMEOUT = 3
POLL_INTERVAL = 0.5
DEFAULT_START_TIMEOUT = 30.0
START_COMMAND_TIMEOUT = 120.0  # includes time to type a sudo password
STOP_COMMAND_TIMEOUT = 60.0
BACKEND_DIR = Path(__file__).resolve().parents[2]
TEST_URL_ENV = "CHESSWAY_TEST_DATABASE_URL"


class PgctlError(Exception):
    """A failure to report to the developer (exit code 1)."""


class UnsafeTestDatabase(PgctlError):
    """The test database target is not provably separate from the development one."""


# --- Targets --------------------------------------------------------------------------


@dataclass(frozen=True)
class Conn:
    host: str
    port: int
    user: str
    password: str = field(repr=False)
    dbname: str

    @classmethod
    def from_url(cls, url: URL) -> Conn:
        return cls(
            host=url.host or "localhost",
            port=url.port or 5432,
            user=url.username or "",
            password=url.password or "",
            dbname=url.database or "",
        )

    def with_db(self, dbname: str) -> Conn:
        return Conn(self.host, self.port, self.user, self.password, dbname)

    @property
    def label(self) -> str:
        """`user@host:port/db`, never the password."""
        return f"{self.user}@{self.host}:{self.port}/{self.dbname}"


def dev_conn(settings: Settings) -> Conn:
    if settings.sqlite_path:
        raise PgctlError("SQLITE_PATH is set (play mode): there is no PostgreSQL to manage.")
    return Conn(
        settings.postgres_host,
        settings.postgres_port,
        settings.postgres_user,
        settings.postgres_password.get_secret_value(),
        settings.postgres_db,
    )


def resolve_test_url(settings: Settings, explicit: str | None = None) -> URL:
    """The only database the integration tests may use, or `UnsafeTestDatabase`.

    Derived from `.env` as `<POSTGRES_DB>_test`, or taken from `explicit`
    (`CHESSWAY_TEST_DATABASE_URL`). Either way the name must end in `_test`, differ from the
    development database, and live on a local server. Nothing else is accepted.
    """
    if settings.sqlite_path:
        raise UnsafeTestDatabase("SQLITE_PATH is set; the PostgreSQL tests need PostgreSQL.")
    dev_name = settings.postgres_db
    if explicit:
        try:
            url = make_url(explicit)
        except ArgumentError:
            raise UnsafeTestDatabase(f"{TEST_URL_ENV} is not a valid database URL.") from None
    else:
        url = URL.create(
            "postgresql+psycopg",
            username=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            host=settings.postgres_host,
            port=settings.postgres_port,
            database=f"{dev_name}_test",
        )
    shown = url.render_as_string(hide_password=True)
    if url.get_backend_name() != "postgresql":
        raise UnsafeTestDatabase(f"Refusing {shown}: not a PostgreSQL URL.")
    name = url.database or ""
    if not name.endswith("_test"):
        raise UnsafeTestDatabase(
            f"Refusing {shown}: the test database name must end in '_test' "
            "(the tests drop and recreate tables)."
        )
    if name == dev_name:
        raise UnsafeTestDatabase(f"Refusing {shown}: that is the development database.")
    host = (url.host or "").lower()
    if host not in LOCAL_HOSTS and not host.startswith("/"):
        raise UnsafeTestDatabase(f"Refusing {shown}: the test database must be on this machine.")
    return url


# --- Injectable environment (replaced by mocks in tests) -------------------------------

Connector = Callable[..., AbstractContextManager[Any]]
Runner = Callable[[list[str], float], int]


def run_command(argv: list[str], timeout: float) -> int:
    """Run `argv` with the terminal attached (so a sudo prompt is visible)."""
    try:
        return subprocess.run(argv, timeout=timeout, check=False).returncode
    except subprocess.TimeoutExpired:
        raise PgctlError(f"`{' '.join(argv)}` did not finish within {timeout:.0f}s.") from None
    except OSError as exc:
        raise PgctlError(f"Could not run {argv[0]}: {exc}") from exc


def run_streaming(argv: list[str], timeout: float, cwd: Path) -> tuple[int, str]:
    """Run `argv`, echo its output live and also return (the tail of) it.

    Ctrl+C reaches the child through the shared process group; here we make sure it ends.
    """
    proc = subprocess.Popen(
        argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1
    )
    timed_out = threading.Event()

    def expire() -> None:
        timed_out.set()
        proc.terminate()

    watchdog = threading.Timer(timeout, expire)
    watchdog.start()
    tail: deque[str] = deque(maxlen=400)
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
            tail.append(line)
        code = proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        raise
    finally:
        watchdog.cancel()
    if timed_out.is_set():
        raise PgctlError(
            f"`{' '.join(argv)}` did not finish within {timeout:.0f}s and was stopped."
        )
    return code, "".join(tail)


def ask_yes_no(question: str) -> bool:
    """Explicit confirmation. Anything but y/yes, EOF or a missing terminal means no."""
    if not sys.stdin.isatty():
        print("No terminal to ask for confirmation: treating it as 'no'.", file=sys.stderr)
        return False
    try:
        return input(f"{question} [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False


Streamer = Callable[[list[str], float, Path], tuple[int, str]]


@dataclass
class Deps:
    connect: Connector = psycopg.connect
    runner: Runner = run_command
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    is_root: Callable[[], bool] = lambda: os.geteuid() == 0
    has_tty: Callable[[], bool] = lambda: sys.stdin.isatty() and sys.stderr.isatty()
    which: Callable[[str], str | None] = shutil.which
    init_dir: Path = Path("/etc/init.d")
    started_dir: Path = Path("/run/openrc/started")
    out: Callable[[str], None] = print
    ask: Callable[[str], bool] = ask_yes_no
    stream: Streamer = run_streaming

    def say(self, message: str) -> None:
        self.out(message)


# --- Probing ---------------------------------------------------------------------------


class DbState(StrEnum):
    OK = "ok"
    MISSING = "missing"  # server answers, database does not exist
    AUTH = "auth_failed"  # server answers, role/password rejected
    STARTING = "starting"  # server is up but not accepting yet (startup/recovery)
    TIMEOUT = "timeout"  # nothing answered in time
    UNREACHABLE = "unreachable"  # refused, no route, socket missing, ...


@dataclass(frozen=True)
class DbCheck:
    state: DbState
    detail: str = ""
    version: str | None = None

    @property
    def server_up(self) -> bool:
        """The server accepted a connection (even if this database or role is wrong)."""
        return self.state in (DbState.OK, DbState.MISSING, DbState.AUTH)


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def probe(conn: Conn, deps: Deps) -> DbCheck:
    """Open a connection to `conn.dbname` and classify the outcome."""
    try:
        with deps.connect(
            host=conn.host,
            port=conn.port,
            dbname=conn.dbname,
            user=conn.user,
            password=conn.password,
            connect_timeout=CONNECT_TIMEOUT,
        ) as session:
            version = session.info.server_version
    except psycopg.Error as exc:
        message = _redact((str(exc).strip().splitlines() or [type(exc).__name__])[0], conn.password)
        sqlstate = getattr(exc, "sqlstate", None)
        lowered = message.lower()
        if sqlstate == "3D000" or ("does not exist" in lowered and "database" in lowered):
            return DbCheck(DbState.MISSING, message)
        if sqlstate in ("28P01", "28000") or "password authentication failed" in lowered:
            return DbCheck(DbState.AUTH, message)
        if sqlstate == "57P03" or "starting up" in lowered or "in recovery" in lowered:
            return DbCheck(DbState.STARTING, message)
        if "timeout expired" in lowered or isinstance(exc, TimeoutError):
            return DbCheck(DbState.TIMEOUT, message)
        return DbCheck(DbState.UNREACHABLE, message)
    major, minor = divmod(int(version), 10000)
    return DbCheck(DbState.OK, version=f"{major}.{minor}")


# --- Service ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Service:
    name: str
    started_link: Path

    def running(self) -> bool:
        """OpenRC's own record (world-readable), so no root and no `su` prompt is needed."""
        return os.path.lexists(self.started_link)


def find_service(deps: Deps, env: Mapping[str, str] | None = None) -> Service | None:
    environ: Mapping[str, str] = os.environ if env is None else env
    override = environ.get("PG_SERVICE")
    if override:
        names = [override]
    else:
        slot = environ.get("PG_SLOT", DEFAULT_SLOT)
        names = [f"postgresql-{slot}"]
    for name in names:
        if not SERVICE_RE.match(name):
            raise PgctlError(f"Refusing service name {name!r} (expected postgresql-<major>).")
        if (deps.init_dir / name).exists():
            return Service(name, deps.started_dir / name)
    if override:
        return None
    found = sorted(
        (p.name for p in deps.init_dir.glob("postgresql-*") if SERVICE_RE.match(p.name)),
        key=lambda n: [int(x) for x in re.findall(r"\d+", n)],
    )
    return Service(found[-1], deps.started_dir / found[-1]) if found else None


def _rc_command(service: Service, action: str, deps: Deps) -> tuple[list[str], str]:
    """(argv, manual equivalent). Absolute `rc-service` path so a narrow sudoers rule matches."""
    rc = deps.which("rc-service")
    if rc is None:
        raise PgctlError(
            "rc-service not found: this is not an OpenRC system. Manage PostgreSQL yourself."
        )
    manual = f"sudo {rc} {service.name} {action}"
    if deps.is_root():
        return [rc, service.name, action], manual
    sudo = deps.which("sudo")
    if sudo is None:
        raise PgctlError(f"sudo not found. As root run: {rc} {service.name} {action}")
    # No terminal = no one can type a password: fail instead of hanging.
    prefix = [sudo] if deps.has_tty() else [sudo, "-n"]
    return [*prefix, rc, service.name, action], manual


def control_service(service: Service, action: str, deps: Deps, timeout: float) -> None:
    argv, manual = _rc_command(service, action, deps)
    code = deps.runner(argv, timeout)
    if code != 0:
        raise PgctlError(
            f"`rc-service {service.name} {action}` failed (exit {code}).\n"
            f"  Run it yourself: {manual}\n"
            "  (Without a terminal sudo cannot ask for a password; see docs/DEVELOPMENT.md for the "
            "optional narrow sudoers rule.)"
        )


def wait_for(conn: Conn, deps: Deps, timeout: float, *, want_up: bool = True) -> DbCheck:
    """Poll until the server (does not) accept connections or `timeout` passes."""
    deadline = deps.clock() + timeout
    while True:
        check = probe(conn, deps)
        if check.server_up == want_up:
            return check
        if deps.clock() >= deadline:
            return check
        deps.sleep(POLL_INTERVAL)


# --- Commands -------------------------------------------------------------------------------


def _write_marker(marker: Path | None, service: Service) -> None:
    if marker is not None:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(service.name + "\n")
        marker.chmod(0o600)


def ensure_running(
    target: Conn,
    deps: Deps,
    *,
    timeout: float = DEFAULT_START_TIMEOUT,
    start: bool = True,
    marker: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Make sure the server accepts connections. Returns True only if *we* started it.

    A server that already answers is left strictly alone. The marker file (if given) is
    written as soon as the start command succeeded, before waiting, so an interrupted run
    can still clean up what it started.
    """
    check = probe(target, deps)
    if check.server_up:
        deps.say("PostgreSQL is already running (left untouched).")
        return False
    service = find_service(deps, env)
    if service is None:
        raise PgctlError(
            "No OpenRC service postgresql-<major> found in /etc/init.d: PostgreSQL is not "
            "installed (sudo emerge --ask dev-db/postgresql:17) or set PG_SERVICE."
        )
    started_by_us = False
    if service.running():
        deps.say(f"{service.name} is started but not accepting connections yet; waiting...")
    elif not start:
        raise PgctlError(
            f"PostgreSQL is not running ({check.detail or check.state.value}).\n"
            "  Start it with: make db-start"
        )
    else:
        deps.say(f"Starting {service.name} (the runlevel is not changed)...")
        try:
            control_service(service, "start", deps, START_COMMAND_TIMEOUT)
        except PgctlError:
            if service.running():  # a partial start we are responsible for
                _write_marker(marker, service)
            raise
        started_by_us = True
        _write_marker(marker, service)
    after = wait_for(target, deps, timeout)
    if not after.server_up:
        raise PgctlError(
            f"{service.name} did not accept connections within {timeout:.0f}s: "
            f"{after.detail or after.state.value}.\n"
            "  Check the server log (under /var/log/postgresql/ or in the data directory)."
        )
    deps.say(
        f"PostgreSQL {after.version} is accepting connections."
        if after.version
        else "PostgreSQL is accepting connections."
    )
    return started_by_us


def stop_service(
    target: Conn,
    deps: Deps,
    *,
    marker: Path | None = None,
    timeout: float = DEFAULT_START_TIMEOUT,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Stop the service. With `marker`, only if a marker says this run started it."""
    service: Service | None
    if marker is not None:
        if not marker.exists():
            deps.say("PostgreSQL was already running before this session: leaving it running.")
            return False
        name = marker.read_text().strip()
        if not SERVICE_RE.match(name):
            marker.unlink(missing_ok=True)
            raise PgctlError(f"Ignoring a marker with an invalid service name: {name!r}.")
        service = Service(name, deps.started_dir / name)
    else:
        service = find_service(deps, env)
        if service is None:
            raise PgctlError("No OpenRC service postgresql-<major> found in /etc/init.d.")
    if not service.running() and not probe(target, deps).server_up:
        deps.say(f"{service.name} is already stopped.")
        if marker is not None:
            marker.unlink(missing_ok=True)
        return False
    deps.say(
        f"Stopping {service.name} (sudo may ask for your password; Ctrl+C leaves it running)..."
    )
    control_service(service, "stop", deps, STOP_COMMAND_TIMEOUT)
    if marker is not None:
        marker.unlink(missing_ok=True)
    after = wait_for(target, deps, timeout, want_up=False)
    if after.server_up:
        raise PgctlError(f"{service.name} was asked to stop but still accepts connections.")
    deps.say(f"{service.name} stopped.")
    return True


@dataclass(frozen=True)
class MigrationStatus:
    state: str  # current | pending | unmigrated | unknown
    current: str | None
    head: str | None
    pending: int | None = None

    @property
    def message(self) -> str:
        if self.state == "current":
            return f"up to date ({self.current})"
        if self.state == "pending":
            return f"{self.pending} pending migration(s) (at {self.current}, head {self.head})"
        if self.state == "unmigrated":
            return f"no migrations applied yet (head {self.head})"
        return (
            f"database is at revision {self.current}, unknown to this checkout (head {self.head})"
        )


def migration_status(conn: Conn, deps: Deps, ini: Path | None = None) -> MigrationStatus:
    """Compare the database's Alembic revision with the heads on disk. Read-only."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(Config(str(ini or BACKEND_DIR / "alembic.ini")))
    head = script.get_current_head()
    current: str | None = None
    with deps.connect(
        host=conn.host,
        port=conn.port,
        dbname=conn.dbname,
        user=conn.user,
        password=conn.password,
        connect_timeout=CONNECT_TIMEOUT,
        options="-c default_transaction_read_only=on",
    ) as session:
        try:
            row = session.execute("SELECT version_num FROM alembic_version").fetchone()
            current = row[0] if row else None
        except psycopg.errors.UndefinedTable:
            current = None
    if current is None:
        return MigrationStatus("unmigrated", None, head)
    if current == head:
        return MigrationStatus("current", current, head)
    known = {rev.revision for rev in script.walk_revisions()}
    if current not in known:
        return MigrationStatus("unknown", current, head)
    pending = len(list(script.walk_revisions(current, "head"))) - 1
    return MigrationStatus("pending", current, head, pending)


def _hint_for(check: DbCheck, conn: Conn, *, test: bool) -> str:
    if check.state is DbState.MISSING:
        return f"create it once: sudo -u postgres createdb --owner={conn.user} {conn.dbname}"
    if check.state is DbState.AUTH:
        return "the role or password in .env is wrong (POSTGRES_USER / POSTGRES_PASSWORD)"
    if check.state is DbState.STARTING:
        return "the server is still starting; try again in a few seconds"
    return "start it with: make db-start"


def report_status(settings: Settings, deps: Deps, env: Mapping[str, str] | None = None) -> int:
    dev = dev_conn(settings)
    test_url = resolve_test_url(settings, (env or os.environ).get(TEST_URL_ENV))
    test = Conn.from_url(test_url)
    service = find_service(deps, env)
    dev_check, test_check = probe(dev, deps), probe(test, deps)
    up = dev_check.server_up or test_check.server_up
    service_note = (
        "no OpenRC service found"
        if service is None
        else f"{service.name}: {'started' if service.running() else 'stopped'}"
    )
    version = dev_check.version or test_check.version
    deps.say(
        f"Server        {'accepting connections' if up else 'NOT reachable'}"
        f"{f' (PostgreSQL {version})' if version else ''} on {dev.host}:{dev.port}; {service_note}"
    )
    problems = 0
    for role, conn, check in (("development", dev, dev_check), ("test", test, test_check)):
        line = f"{role:<13} {conn.label:<40} {check.state.value}"
        if check.state is not DbState.OK:
            problems += 1
            line += f" - {_hint_for(check, conn, test=role == 'test')}"
        deps.say(line)
    if dev_check.state is DbState.OK:
        try:
            deps.say(
                f"migrations    {dev.dbname}: {migration_status(dev, deps).message}"
                " (never applied automatically; run `make migrate`)"
            )
        except psycopg.Error as exc:
            deps.say(f"migrations    could not be read: {type(exc).__name__}")
            problems += 1
    if not up:
        problems = max(problems, 1)
    return 0 if problems == 0 else 1


def check_test_database(
    settings: Settings, deps: Deps, env: Mapping[str, str] | None = None
) -> Conn:
    """Preflight for `make test-postgres`: safe target, server up, database exists."""
    url = resolve_test_url(settings, (env or os.environ).get(TEST_URL_ENV))
    conn = Conn.from_url(url)
    check = probe(conn, deps)
    if check.state is not DbState.OK:
        raise PgctlError(
            f"Test database {conn.label} is not usable: {check.state.value} "
            f"({check.detail}).\n  {_hint_for(check, conn, test=True)}"
        )
    with deps.connect(
        host=conn.host,
        port=conn.port,
        dbname=conn.dbname,
        user=conn.user,
        password=conn.password,
        connect_timeout=CONNECT_TIMEOUT,
    ) as session:
        actual = session.execute("SELECT current_database()").fetchone()
    if not actual or actual[0] != conn.dbname:
        raise UnsafeTestDatabase(
            f"Connected to {actual[0] if actual else None!r}, expected {conn.dbname!r}. Refusing."
        )
    deps.say(
        f"Test database OK: {conn.label} (development database "
        f"{settings.postgres_db!r} will not be touched)."
    )
    return conn


def assert_test_database(connection: Any, settings: Settings) -> None:
    """Fixture-level guard: the live connection really is the `_test` database."""
    name = connection.execute(text("SELECT current_database()")).scalar()
    if not isinstance(name, str) or not name.endswith("_test") or name == settings.postgres_db:
        raise UnsafeTestDatabase(f"Refusing to run: connected to database {name!r}.")


# --- setup / verify ---------------------------------------------------------------------------

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
VERIFY_TIMEOUT = 1800.0
ROLE_SQL = "SELECT rolsuper, rolcreatedb, rolcanlogin FROM pg_roles WHERE rolname = current_user"
PRIV_SQL = (
    "SELECT has_database_privilege(current_user, current_database(), 'CONNECT'), "
    "has_schema_privilege(current_user, 'public', 'CREATE'), pg_get_userbyid(datdba) "
    "FROM pg_database WHERE datname = current_database()"
)


@dataclass
class Report:
    """Final summary of setup/verify: OK, WARN (fine, look at it), ACTION/FAIL (not done)."""

    items: list[tuple[str, str]] = field(default_factory=list)

    def ok(self, message: str) -> None:
        self.items.append(("OK", message))

    def warn(self, message: str) -> None:
        self.items.append(("WARN", message))

    def action(self, message: str) -> None:
        self.items.append(("ACTION", message))

    def fail(self, message: str) -> None:
        self.items.append(("FAIL", message))

    @property
    def incomplete(self) -> bool:
        return any(level in ("ACTION", "FAIL") for level, _ in self.items)

    def render(self, deps: Deps, title: str) -> int:
        deps.say(f"\n== {title} ==")
        for level, message in self.items:
            first, *rest = message.splitlines() or [""]
            deps.say(f"[{level:<6}] {first}")
            for line in rest:
                deps.say(f"         {line}")
        counts = {
            lvl: sum(1 for x, _ in self.items if x == lvl) for lvl in ("WARN", "ACTION", "FAIL")
        }
        if self.incomplete:
            deps.say(
                f"Result: NOT complete ({counts['FAIL']} failed, "
                f"{counts['ACTION']} manual action(s) required)."
            )
            return 1
        deps.say(f"Result: complete ({counts['WARN']} warning(s)).")
        return 0


@dataclass(frozen=True)
class DbAccess:
    role: str
    superuser: bool
    createdb: bool
    can_login: bool
    can_connect: bool
    can_create: bool  # CREATE in schema public: needed to migrate / run the tests
    owner: str | None


def database_access(conn: Conn, deps: Deps) -> DbAccess:
    """What the configured role may do in `conn.dbname`. Read-only queries."""
    with deps.connect(
        host=conn.host,
        port=conn.port,
        dbname=conn.dbname,
        user=conn.user,
        password=conn.password,
        connect_timeout=CONNECT_TIMEOUT,
        options="-c default_transaction_read_only=on",
    ) as session:
        role = session.execute(ROLE_SQL).fetchone()
        priv = session.execute(PRIV_SQL).fetchone()
    if role is None or priv is None:
        raise PgctlError(f"Could not read role {conn.user!r} / privileges in {conn.dbname}.")
    return DbAccess(
        conn.user,
        bool(role[0]),
        bool(role[1]),
        bool(role[2]),
        bool(priv[0]),
        bool(priv[1]),
        priv[2],
    )


def alembic_config_problems(ini: Path | None = None) -> tuple[str | None, list[str]]:
    """(the single head revision, problems) of the Alembic setup. Reads files only."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    path = ini or BACKEND_DIR / "alembic.ini"
    if not path.is_file():
        return None, [f"{path.name} not found at {path}"]
    try:
        script = ScriptDirectory.from_config(Config(str(path)))
        heads = script.get_heads()
    except Exception as exc:
        return None, [f"Alembic configuration is invalid ({type(exc).__name__})"]
    if len(heads) != 1:
        return None, [
            f"{len(heads)} migration heads (expected exactly 1): {', '.join(heads) or '-'}"
        ]
    return heads[0], []


def manual_createdb(conn: Conn, owner: str) -> str:
    return f"sudo -u postgres createdb --owner={owner} {conn.dbname}"


def _createdb_argv(test: Conn, owner: str, deps: Deps) -> list[str]:
    createdb = deps.which("createdb")
    if createdb is None:
        raise PgctlError("createdb not found on PATH (Gentoo: sudo eselect postgresql set 17).")
    tail = [createdb, "--port", str(test.port), f"--owner={owner}", test.dbname]
    if deps.is_root():
        runuser = deps.which("runuser")
        if runuser is None:
            raise PgctlError("runuser not found; run: " + manual_createdb(test, owner))
        return [runuser, "-u", "postgres", "--", *tail]
    sudo = deps.which("sudo")
    if sudo is None:
        raise PgctlError("sudo not found; as root run: " + manual_createdb(test, owner))
    return [sudo, *([] if deps.has_tty() else ["-n"]), "-u", "postgres", *tail]


def create_test_database(dev: Conn, test: Conn, access: DbAccess | None, deps: Deps) -> bool:
    """Create `test` after an explicit confirmation. Returns False if the user declined.

    The only database this can ever create is `<dev>_test` on the development server. The
    development database is never a valid target, whatever the caller passes.
    """
    name = test.dbname
    if name == dev.dbname or not name.endswith("_test") or not NAME_RE.match(name):
        raise UnsafeTestDatabase(f"Refusing to create database {name!r}.")
    if (test.host, test.port, test.user) != (
        dev.host,
        dev.port,
        dev.user,
    ) or name != f"{dev.dbname}_test":
        raise UnsafeTestDatabase(
            "Refusing to create a database other than <POSTGRES_DB>_test here."
        )
    use_sql = access is not None and (access.superuser or access.createdb)
    if use_sql:
        command = (
            f'CREATE DATABASE "{name}"  '
            f'(as role {dev.user!r}, via the maintenance database "postgres")'
        )
    else:
        command = " ".join(_createdb_argv(test, dev.user, deps)).replace(" -n ", " ")
    deps.say(
        f"\nThe test database {name!r} does not exist. It is where `make test-postgres` drops and "
        f"recreates tables.\n  Will run: {command}\n"
        f"  Nothing else changes: {dev.dbname!r}, existing roles and passwords are not touched."
    )
    if not deps.ask(f"Create database {name!r}?"):
        return False
    if use_sql:
        with deps.connect(
            host=dev.host,
            port=dev.port,
            dbname="postgres",
            user=dev.user,
            password=dev.password,
            connect_timeout=CONNECT_TIMEOUT,
            autocommit=True,
        ) as session:
            session.execute(f'CREATE DATABASE "{name}"')
    else:
        code = deps.runner(_createdb_argv(test, dev.user, deps), START_COMMAND_TIMEOUT)
        if code != 0:
            raise PgctlError(
                f"createdb failed (exit {code}). Run it yourself: {manual_createdb(test, dev.user)}"
            )
    return True


def _report_access(report: Report, label: str, access: DbAccess, *, needs_create: str) -> None:
    detail = f"role {access.role!r}, owner {access.owner!r}"
    if not access.can_connect:
        report.fail(f"{label}: role {access.role!r} may not connect.")
        return
    if not access.can_login:
        report.warn(f"{label}: role {access.role!r} has no LOGIN attribute.")
    if access.can_create:
        report.ok(f"{label}: connect + CREATE in schema public allowed ({detail}).")
    elif needs_create == "required":
        report.fail(
            f"{label}: role {access.role!r} cannot CREATE in schema public ({detail}); "
            "the tests need it."
        )
    else:
        report.warn(
            f"{label}: role {access.role!r} cannot CREATE in schema public ({detail}); "
            "migrations will fail."
        )
    if access.superuser:
        report.warn(
            f"{label}: role {access.role!r} is a SUPERUSER (works, but is not "
            "least-privilege). Not changed."
        )


def run_setup(
    settings: Settings,
    deps: Deps,
    *,
    timeout: float = DEFAULT_START_TIMEOUT,
    env: Mapping[str, str] | None = None,
) -> int:
    """Start PostgreSQL if needed, verify both databases, offer to create the test one."""
    environ: Mapping[str, str] = os.environ if env is None else env
    report = Report()
    dev = dev_conn(settings)
    try:
        test = Conn.from_url(resolve_test_url(settings, environ.get(TEST_URL_ENV)))
    except UnsafeTestDatabase as exc:
        report.fail(str(exc))
        return report.render(deps, "PostgreSQL setup")
    try:
        service = find_service(deps, environ)
        if service is None:
            report.fail(
                "No OpenRC service postgresql-<major> in /etc/init.d: PostgreSQL is not "
                "installed (sudo emerge --ask dev-db/postgresql:17)."
            )
            return report.render(deps, "PostgreSQL setup")
        report.ok(f"OpenRC service {service.name} found.")
        try:
            started = ensure_running(
                dev, deps, timeout=timeout, start=True, marker=None, env=environ
            )
        except PgctlError as exc:
            report.fail(str(exc))
            return report.render(deps, "PostgreSQL setup")
        report.ok(
            f"PostgreSQL accepts connections on {dev.host}:{dev.port}; "
            + (
                "started now and left running (stop it later with: make db-stop)."
                if started
                else "it was already running and was left untouched."
            )
        )

        dev_check = probe(dev, deps)
        dev_access: DbAccess | None = None
        if dev_check.state is DbState.OK:
            report.ok(f"Development database {dev.label} is reachable (never modified by setup).")
            dev_access = database_access(dev, deps)
            _report_access(report, f"development {dev.dbname}", dev_access, needs_create="warn")
        elif dev_check.state is DbState.MISSING:
            report.action(
                f"Development database {dev.dbname!r} does not exist. Setup never creates it. "
                "Create it once yourself:\n"
                f"{manual_createdb(dev, dev.user)}"
            )
        else:
            report.fail(
                f"Development database {dev.label}: {dev_check.state.value} "
                f"({dev_check.detail}). {_hint_for(dev_check, dev, test=False)}"
            )

        test_check = probe(test, deps)
        if test_check.state is DbState.MISSING:
            test_check = _create_missing_test_db(report, dev, test, dev_access, deps)
        if test_check.state is DbState.OK:
            report.ok(f"Test database {test.label} is reachable.")
            _report_access(
                report, f"test {test.dbname}", database_access(test, deps), needs_create="required"
            )
        elif test_check.state is not DbState.MISSING:
            report.fail(
                f"Test database {test.label}: {test_check.state.value} "
                f"({test_check.detail}). {_hint_for(test_check, test, test=True)}"
            )

        head, problems = alembic_config_problems()
        for problem in problems:
            report.fail(problem)
        if head:
            report.ok(f"Alembic configuration is valid (single head {head}).")
        if head and dev_check.state is DbState.OK:
            migrations = migration_status(dev, deps)
            if migrations.state == "current":
                report.ok(f"Migrations of {dev.dbname}: {migrations.message}.")
            else:
                report.warn(
                    f"Migrations of {dev.dbname}: {migrations.message}.\n"
                    "Never applied automatically. When you are ready: make migrate"
                )
    except KeyboardInterrupt:
        deps.say(
            "\nInterrupted. Nothing further was changed; PostgreSQL stays in whatever state it is "
            "now (check with: make db-status)."
        )
        raise
    except psycopg.Error as exc:
        report.fail(f"Database error during setup ({type(exc).__name__}); see `make db-status`.")
    except PgctlError as exc:
        report.fail(str(exc))
    return report.render(deps, "PostgreSQL setup")


def _create_missing_test_db(
    report: Report, dev: Conn, test: Conn, access: DbAccess | None, deps: Deps
) -> DbCheck:
    manual = manual_createdb(test, dev.user)
    if (test.host, test.port, test.user) != (
        dev.host,
        dev.port,
        dev.user,
    ) or test.dbname != f"{dev.dbname}_test":
        report.action(
            f"Test database {test.dbname!r} does not exist and is not the default "
            f"<POSTGRES_DB>_test, so setup will not create it. Create it yourself:\n{manual}"
        )
        return DbCheck(DbState.MISSING)
    try:
        created = create_test_database(dev, test, access, deps)
    except PgctlError as exc:
        report.fail(str(exc))
        return DbCheck(DbState.MISSING)
    except psycopg.Error as exc:
        report.fail(f"CREATE DATABASE failed ({type(exc).__name__}). Create it yourself:\n{manual}")
        return DbCheck(DbState.MISSING)
    if not created:
        report.action(
            f"Test database {test.dbname!r} is missing (creation declined). "
            f"Create it, then re-run `make db-setup`:\n{manual}"
        )
        return DbCheck(DbState.MISSING)
    after = probe(test, deps)
    if after.state is DbState.OK:
        report.ok(f"Created test database {test.dbname!r} (owner {dev.user!r}).")
    else:
        report.fail(
            f"Created {test.dbname!r} but it is not reachable: "
            f"{after.state.value} ({after.detail})."
        )
    return after


def parse_pytest_summary(output: str) -> dict[str, int]:
    """Counts from pytest's final `=== 3 passed, 1 skipped in 2s ===` line."""
    for line in reversed(output.splitlines()):
        if line.startswith("=") and re.search(r"\d+ (passed|failed|skipped|errors?)", line):
            counts: dict[str, int] = {}
            for number, kind in re.findall(
                r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected|warnings?)", line
            ):
                counts[kind.rstrip("s") if kind in ("errors", "warnings") else kind] = int(number)
            return counts
    return {}


def run_verify(
    settings: Settings,
    deps: Deps,
    *,
    env: Mapping[str, str] | None = None,
    timeout: float = VERIFY_TIMEOUT,
) -> int:
    """Confirm the test target is `<POSTGRES_DB>_test` on this machine, then run the tests.

    Only the test database is ever contacted here; the development database is not.
    """
    environ: Mapping[str, str] = os.environ if env is None else env
    report = Report()
    expected = f"{settings.postgres_db}_test"
    try:
        url = resolve_test_url(settings, environ.get(TEST_URL_ENV))
        if url.database != expected:
            raise UnsafeTestDatabase(
                f"db-verify only runs against {expected!r}, not {url.database!r}."
            )
    except UnsafeTestDatabase as exc:
        report.fail(str(exc))
        return report.render(deps, "PostgreSQL verification")
    test = Conn.from_url(url)
    report.ok(f"Test URL points to the local database {test.label}.")
    try:
        check_test_database(settings, deps, environ)
    except PgctlError as exc:
        report.fail(f"{exc}\nTry: make db-setup")
        return report.render(deps, "PostgreSQL verification")
    report.ok("PostgreSQL is available and the test database is usable.")
    make = deps.which("make")
    if make is None:
        report.fail("make not found.")
        return report.render(deps, "PostgreSQL verification")
    deps.say("\nRunning: make test-postgres\n")
    try:
        code, output = deps.stream(
            [make, "--no-print-directory", "test-postgres"], timeout, BACKEND_DIR.parent
        )
    except KeyboardInterrupt:
        deps.say("\nInterrupted: the test run was stopped.")
        raise
    except PgctlError as exc:
        report.fail(str(exc))
        return report.render(deps, "PostgreSQL verification")
    counts = parse_pytest_summary(output)
    passed, failed = counts.get("passed", 0), counts.get("failed", 0) + counts.get("error", 0)
    skipped = counts.get("skipped", 0)
    summary = f"{passed} passed, {failed} failed, {skipped} skipped"
    if code != 0 or failed:
        report.fail(f"make test-postgres exited with code {code}: {summary}.")
    elif passed == 0:
        report.fail(f"No integration test passed ({summary}); they did not really run.")
    else:
        report.ok(f"Integration tests: {summary}.")
    if skipped and not failed and passed:
        report.warn(f"{skipped} test(s) were skipped.")
    return report.render(deps, "PostgreSQL verification")


# --- CLI -----------------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pgctl", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="report server, databases and pending migrations")
    ensure = sub.add_parser("ensure", help="start PostgreSQL if it is stopped")
    ensure.add_argument("--no-start", action="store_true", help="verify only")
    ensure.add_argument("--marker", type=Path, help="record a service this run started")
    ensure.add_argument("--timeout", type=float, default=None)
    stop = sub.add_parser("stop", help="stop the PostgreSQL service")
    stop.add_argument("--marker", type=Path, help="stop only if this marker says we started it")
    sub.add_parser("check-test", help="preflight for make test-postgres")
    sub.add_parser("migrations", help="compare the dev database with the Alembic heads")
    setup = sub.add_parser(
        "setup", help="start, verify both databases, offer to create the test DB"
    )
    setup.add_argument("--timeout", type=float, default=None)
    sub.add_parser("verify", help="run make test-postgres and report passed/failed/skipped")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    deps: Deps | None = None,
    settings: Settings | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    args = _parser().parse_args(argv)
    deps = deps or Deps()
    environ = os.environ if env is None else env
    timeout = float(environ.get("PG_START_TIMEOUT", DEFAULT_START_TIMEOUT))
    try:
        settings = settings or get_settings()
        if args.command == "status":
            return report_status(settings, deps, env)
        if args.command == "check-test":
            check_test_database(settings, deps, env)
            return 0
        if args.command == "verify":
            return run_verify(settings, deps, env=env)
        dev = dev_conn(settings)
        if args.command == "setup":
            return run_setup(settings, deps, timeout=args.timeout or timeout, env=env)
        if args.command == "ensure":
            ensure_running(
                dev,
                deps,
                timeout=args.timeout or timeout,
                start=not args.no_start,
                marker=args.marker,
                env=env,
            )
            check = probe(dev, deps)
            if check.state is not DbState.OK:
                raise PgctlError(
                    f"Server is up but {dev.label} is {check.state.value} "
                    f"({check.detail}).\n  {_hint_for(check, dev, test=False)}"
                )
            test_check = probe(dev.with_db(f"{dev.dbname}_test"), deps)
            if test_check.state is not DbState.OK:
                deps.say(
                    f"note: test database {dev.dbname}_test is {test_check.state.value}: "
                    f"`make test-postgres` will fail ({_hint_for(test_check, dev, test=True)})."
                )
            return 0
        if args.command == "stop":
            stop_service(dev, deps, marker=args.marker, timeout=timeout, env=env)
            return 0
        if args.command == "migrations":
            status = migration_status(dev, deps)
            deps.say(f"{dev.dbname}: {status.message}")
            if status.state != "current":
                deps.say(
                    "Migrations are never applied automatically. Review, then run: make migrate"
                )
            return 0 if status.state == "current" else 2
    except PgctlError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except psycopg.Error as exc:
        print(f"error: database error ({type(exc).__name__})", file=sys.stderr)
        return 1
    except Exception as exc:  # configuration problems etc.: report, never hide
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
