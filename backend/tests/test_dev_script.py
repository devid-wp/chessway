"""`scripts/dev.sh`: lock handling and cleanup, with fake `pgctl` and `make` programs.

Nothing here touches PostgreSQL, sudo, node or the real services: the script's seams
(CHESSWAY_PGCTL, MAKE, CHESSWAY_DEV_LOCK, CHESSWAY_DEV_SKIP_CHECKS, the ports) point at tiny
shell fakes that log what they were asked to do.
"""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "dev.sh"

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not Path("/proc/self/stat").exists(),
    reason="dev.sh relies on Linux /proc",
)

FAKE_PGCTL = """#!/usr/bin/env bash
echo "pgctl $*" >> "$FAKE_LOG"
cmd=$1; shift
marker=""
while [ $# -gt 0 ]; do [ "$1" = --marker ] && marker=$2; shift; done
case "$cmd" in
  ensure)
    case "$FAKE_PG" in
      started) echo postgresql-17 > "$marker" ;;
      running) ;;
      fail) exit 1 ;;
      started_then_fail) echo postgresql-17 > "$marker"; exit 1 ;;
      hang) echo postgresql-17 > "$marker"; echo "ensure-hanging" >> "$FAKE_LOG"; exec sleep 60 ;;
    esac ;;
  migrations) exit "${FAKE_MIGRATIONS:-0}" ;;
  stop)
    if [ -e "$marker" ]; then echo stop-performed >> "$FAKE_LOG"; rm -f "$marker"
    else echo stop-skipped >> "$FAKE_LOG"; fi ;;
esac
"""

FAKE_MAKE = """#!/usr/bin/env bash
echo "make $*" >> "$FAKE_LOG"
case "$2" in
  run-backend | frontend) echo $$ >> "$FAKE_PIDS"; echo "service $2 up"; exec sleep 300 ;;
esac
"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for(condition: Callable[[], bool], timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def proc_start(pid: int) -> str:
    stat = Path(f"/proc/{pid}/stat").read_text()
    return stat.rsplit(") ", 1)[1].split()[19]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # a zombie is as good as dead
        return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1][0] != "Z"
    except FileNotFoundError:
        return False


class DevEnv:
    def __init__(self, tmp: Path, pg: str = "started", migrations: int = 0) -> None:
        self.tmp = tmp
        self.log = tmp / "calls.log"
        self.pids = tmp / "service.pids"
        self.out = tmp / "output.log"
        self.lock = tmp / "dev.lock"
        for name, body in (("fake_pgctl", FAKE_PGCTL), ("fake_make", FAKE_MAKE)):
            path = tmp / name
            path.write_text(body)
            path.chmod(0o755)
        for path in (self.log, self.pids):
            path.touch()
        self.env = {
            **os.environ,
            "CHESSWAY_DEV_LOCK": str(self.lock),
            "CHESSWAY_PGCTL": str(tmp / "fake_pgctl"),
            "MAKE": str(tmp / "fake_make"),
            "CHESSWAY_DEV_SKIP_CHECKS": "1",
            "BACKEND_PORT": str(free_port()),
            "FRONTEND_PORT": str(free_port()),
            "STOP_TIMEOUT": "3",
            "FAKE_LOG": str(self.log),
            "FAKE_PIDS": str(self.pids),
            "FAKE_PG": pg,
            "FAKE_MIGRATIONS": str(migrations),
        }
        self.procs: list[subprocess.Popen[bytes]] = []

    def start(self, *args: str, out: Path | None = None) -> subprocess.Popen[bytes]:
        handle = (out or self.out).open("ab")
        proc = subprocess.Popen(
            ["bash", str(SCRIPT), *args],
            cwd=REPO,
            env=self.env,
            stdout=handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.procs.append(proc)
        return proc

    def output(self) -> str:
        return self.out.read_text()

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()

    def service_pids(self) -> list[int]:
        return [int(p) for p in self.pids.read_text().split()]

    def wait_running(self, proc: subprocess.Popen[bytes]) -> None:
        assert wait_for(lambda: "Chessway is starting" in self.output() or proc.poll() is not None)
        assert proc.poll() is None, self.output()
        assert wait_for(lambda: len(self.service_pids()) == 2)

    def cleanup(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        for pid in self.service_pids():
            if alive(pid):
                os.kill(pid, signal.SIGKILL)


@pytest.fixture
def dev(tmp_path: Path) -> Iterator[DevEnv]:
    env = DevEnv(tmp_path)
    yield env
    env.cleanup()


def make_env(tmp_path: Path, **kw: str | int) -> DevEnv:
    return DevEnv(tmp_path, **kw)  # type: ignore[arg-type]


# --- Cleanup -----------------------------------------------------------------------------------


def test_ctrl_c_stops_services_and_the_postgresql_it_started(dev: DevEnv) -> None:
    proc = dev.start()
    dev.wait_running(proc)
    services = dev.service_pids()

    proc.send_signal(signal.SIGINT)

    assert proc.wait(timeout=20) == 130
    assert "stop-performed" in dev.calls()
    assert wait_for(lambda: not any(alive(p) for p in services))
    assert not dev.lock.exists()


def test_ctrl_c_does_not_stop_a_postgresql_that_was_already_running(tmp_path: Path) -> None:
    dev = make_env(tmp_path, pg="running")
    try:
        proc = dev.start()
        dev.wait_running(proc)

        proc.send_signal(signal.SIGINT)

        assert proc.wait(timeout=20) == 130
        assert "stop-performed" not in dev.calls()
        # No marker (pgctl did not start it), so dev.sh does not even ask pgctl to stop it.
        assert not any(c.startswith("pgctl stop") for c in dev.calls())
        assert not dev.lock.exists()
    finally:
        dev.cleanup()


def test_services_dying_stops_postgresql_started_by_the_run(dev: DevEnv) -> None:
    proc = dev.start()
    dev.wait_running(proc)

    os.kill(dev.service_pids()[0], signal.SIGKILL)

    assert proc.wait(timeout=20) != 0
    assert "stop-performed" in dev.calls()
    assert "exited unexpectedly" in dev.output()


def test_sigterm_during_a_hanging_start_cleans_up(tmp_path: Path) -> None:
    dev = make_env(tmp_path, pg="hang")
    try:
        proc = dev.start()
        assert wait_for(lambda: "ensure-hanging" in dev.calls())

        proc.send_signal(signal.SIGTERM)  # what `make dev-stop` sends

        assert proc.wait(timeout=20) == 130
        assert "stop-performed" in dev.calls()  # it had started the service before hanging
        assert not any("run-backend" in c for c in dev.calls())  # services never started
        assert not dev.lock.exists()
    finally:
        dev.cleanup()


# --- Startup failures --------------------------------------------------------------------------


def test_startup_failure_starts_no_services_and_releases_the_lock(tmp_path: Path) -> None:
    dev = make_env(tmp_path, pg="fail")
    try:
        proc = dev.start()

        assert proc.wait(timeout=20) == 1
        assert "PostgreSQL is not ready" in dev.output()
        assert not any(c.startswith("make") for c in dev.calls())
        assert "stop-performed" not in dev.calls()  # nothing was started, nothing to stop
        assert not dev.lock.exists()
    finally:
        dev.cleanup()


def test_failure_after_starting_postgresql_still_stops_it(tmp_path: Path) -> None:
    dev = make_env(tmp_path, pg="started_then_fail")
    try:
        proc = dev.start()

        assert proc.wait(timeout=20) == 1
        assert "stop-performed" in dev.calls()
        assert not any(c.startswith("make") for c in dev.calls())
    finally:
        dev.cleanup()


# --- Migrations ----------------------------------------------------------------------------------


def test_pending_migrations_are_reported_and_never_applied(tmp_path: Path) -> None:
    dev = make_env(tmp_path, pg="running", migrations=2)
    try:
        proc = dev.start()
        dev.wait_running(proc)

        assert "NOT applied automatically" in dev.output()
        assert not any("migrate" in c for c in dev.calls() if c.startswith("make"))
        assert "pgctl migrations" in dev.calls()

        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=20)
    finally:
        dev.cleanup()


# --- Lock ----------------------------------------------------------------------------------------


def test_stale_lock_of_a_dead_process_is_removed(dev: DevEnv) -> None:
    gone = subprocess.Popen(["true"])
    gone.wait()
    dev.lock.write_text(f"{gone.pid} 1\n")

    proc = dev.start()
    dev.wait_running(proc)

    assert "Removing stale lock" in dev.output()
    assert dev.lock.read_text().split()[0] == str(proc.pid)  # now ours
    proc.send_signal(signal.SIGINT)
    assert proc.wait(timeout=20) == 130
    assert not dev.lock.exists()


def test_lock_with_a_reused_pid_is_stale(dev: DevEnv) -> None:
    # This very process is alive, but its start time differs from the one recorded.
    dev.lock.write_text(f"{os.getpid()} {int(proc_start(os.getpid())) + 12345}\n")

    proc = dev.start()
    dev.wait_running(proc)

    assert "Removing stale lock" in dev.output()
    proc.send_signal(signal.SIGINT)
    proc.wait(timeout=20)


def test_corrupt_lock_is_stale(dev: DevEnv) -> None:
    dev.lock.write_text("garbage\n")

    proc = dev.start()
    dev.wait_running(proc)

    assert "Removing stale lock" in dev.output()
    proc.send_signal(signal.SIGINT)
    proc.wait(timeout=20)


def test_a_live_lock_refuses_a_second_instance_and_is_left_alone(dev: DevEnv) -> None:
    holder = subprocess.Popen(["sleep", "30"])
    try:
        content = f"{holder.pid} {proc_start(holder.pid)}\n"
        dev.lock.write_text(content)

        proc = dev.start()

        assert proc.wait(timeout=20) == 1
        assert f"already running (pid {holder.pid})" in dev.output()
        assert dev.lock.read_text() == content
        assert dev.calls() == []  # no PostgreSQL work, no services
    finally:
        holder.kill()
        holder.wait()


def test_status_and_stop_handle_a_stale_lock(dev: DevEnv) -> None:
    gone = subprocess.Popen(["true"])
    gone.wait()
    dev.lock.write_text(f"{gone.pid} 1\n")

    status = subprocess.run(
        ["bash", str(SCRIPT), "--status"], env=dev.env, capture_output=True, text=True, check=False
    )
    assert status.returncode == 1
    assert "stale lock" in status.stdout

    stop = subprocess.run(
        ["bash", str(SCRIPT), "--stop"], env=dev.env, capture_output=True, text=True, check=False
    )
    assert stop.returncode == 0
    assert "No running 'make dev' found" in stop.stdout
    assert not dev.lock.exists()


def test_dev_stop_stops_a_running_instance(dev: DevEnv) -> None:
    proc = dev.start()
    dev.wait_running(proc)
    services = dev.service_pids()

    status = subprocess.run(
        ["bash", str(SCRIPT), "--status"], env=dev.env, capture_output=True, text=True, check=False
    )
    assert status.returncode == 0

    stop = subprocess.run(
        ["bash", str(SCRIPT), "--stop"],
        env=dev.env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert stop.returncode == 0, stop.stdout + stop.stderr
    assert "Stopped." in stop.stdout
    assert proc.wait(timeout=20) == 130
    assert "stop-performed" in dev.calls()
    assert wait_for(lambda: not any(alive(p) for p in services))
    assert not dev.lock.exists()
