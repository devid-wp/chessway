#!/usr/bin/env bash
# One-command Chessway development environment (native; no Docker).
#
#   make dev          make sure PostgreSQL is up, then run backend + frontend
#   make dev-stop     stop a running `make dev` from another terminal
#   scripts/dev.sh --status    exit 0 if a `make dev` is running
#
# What it does, in order:
#   1. checks Node, pnpm, the Python venv, node_modules, .env
#   2. scripts/pgctl ensure: PostgreSQL is started through its OpenRC service ONLY if it is
#      stopped (an already-running server is never touched or restarted); both the
#      development and the test database are verified
#   3. REPORTS pending migrations of the development database. It never applies them:
#      run `make migrate` yourself after reviewing.
#   4. runs backend and frontend together, logs labelled in this terminal
#
# Ctrl+C (or either service dying) stops both services and waits for them. PostgreSQL is
# stopped again on exit only if this run started it. The database is never initialised,
# migrated, reset or deleted.
#
# The single-instance lock holds "<pid> <process start time>", so a lock left by a crashed
# run is recognised as stale (its pid is gone or reused) and removed with a message.
#
# Test seams (used by backend/tests/test_dev_script.py): CHESSWAY_DEV_LOCK, CHESSWAY_PGCTL,
# CHESSWAY_DEV_SKIP_CHECKS, BACKEND_PORT, FRONTEND_PORT, STOP_TIMEOUT, MAKE.
set -uo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root" || exit 1

PNPM="${PNPM:-pnpm}"
MAKE="${MAKE:-make}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
STOP_TIMEOUT="${STOP_TIMEOUT:-15}"
# `make dev-stop` also waits for a possible `sudo` password prompt when PostgreSQL is stopped.
PG_STOP_GRACE=70
PGCTL="${CHESSWAY_PGCTL:-$root/scripts/pgctl}"

lock_file="${CHESSWAY_DEV_LOCK:-${XDG_RUNTIME_DIR:-/tmp}/chessway-dev-$(id -u)-$(printf '%s' "$root" | cksum | cut -d' ' -f1).lock}"

if [ -t 1 ]; then
  c_reset=$'\033[0m' c_bold=$'\033[1m' c_red=$'\033[31m' c_green=$'\033[32m'
  c_cyan=$'\033[36m' c_magenta=$'\033[35m'
else
  c_reset='' c_bold='' c_red='' c_green='' c_cyan='' c_magenta=''
fi

info() { printf '%s==>%s %s\n' "$c_bold" "$c_reset" "$*"; }
die() {
  printf '%sError:%s %s\n' "$c_red" "$c_reset" "$*" >&2
  exit 1
}

# --- Lock: "<pid> <start time>" with an atomic create ---------------------------------
proc_start() { # start time (clock ticks since boot) of a pid; fails if it does not exist
  local stat
  stat="$(cat "/proc/$1/stat" 2>/dev/null)" || return 1
  stat="${stat##*) }" # drop "pid (comm) ", comm may contain spaces
  # shellcheck disable=SC2086
  set -- $stat
  printf '%s' "${20}"
}

lock_pid=""
lock_alive() { # sets lock_pid; succeeds only if that exact process is still running
  local start now
  lock_pid=""
  [ -r "$lock_file" ] || return 1
  read -r lock_pid start <"$lock_file" || return 1
  case "$lock_pid" in '' | *[!0-9]*) lock_pid="" && return 1 ;; esac
  now="$(proc_start "$lock_pid")" || return 1
  [ -n "$start" ] && [ "$now" = "$start" ]
}

acquire_lock() {
  local me attempt
  me="$(proc_start $$)" || die "Cannot read this process's start time from /proc."
  for attempt in 1 2; do
    if (
      set -o noclobber
      printf '%s %s\n' "$$" "$me" >"$lock_file"
    ) 2>/dev/null; then
      return 0
    fi
    [ -s "$lock_file" ] || sleep 0.3 # another instance may be writing it right now
    if lock_alive; then
      die "make dev is already running (pid $lock_pid). Stop it with 'make dev-stop' or Ctrl+C in its terminal."
    fi
    info "Removing stale lock $lock_file (its owner${lock_pid:+ pid $lock_pid} is no longer running)"
    rm -f "$lock_file"
  done
  die "Could not take the lock $lock_file (is another 'make dev' starting right now?)."
}

release_lock() {
  local pid
  [ -r "$lock_file" ] || return 0
  read -r pid _ <"$lock_file" || return 0
  [ "$pid" = "$$" ] && rm -f "$lock_file"
  return 0
}

# --- make dev-stop / --status ---------------------------------------------------------
case "${1:-}" in
  --status)
    if lock_alive; then
      echo "make dev is running (pid $lock_pid)."
      exit 0
    fi
    [ -e "$lock_file" ] && echo "stale lock $lock_file (no process); the next 'make dev' removes it." \
      || echo "make dev is not running."
    exit 1
    ;;
  --stop)
    if ! lock_alive; then
      if [ -e "$lock_file" ]; then
        info "Removing stale lock $lock_file (its owner is no longer running)"
        rm -f "$lock_file"
      fi
      echo "No running 'make dev' found."
      exit 0
    fi
    pid="$lock_pid"
    info "Stopping make dev (pid $pid)..."
    kill -TERM "$pid" 2>/dev/null || true
    ticks=0 # half seconds
    limit=$(((STOP_TIMEOUT + PG_STOP_GRACE) * 2))
    while lock_alive && [ "$lock_pid" = "$pid" ]; do
      if [ "$ticks" -ge "$limit" ]; then
        die "pid $pid did not exit within $((limit / 2))s. Look at the terminal running 'make dev': it may be
  waiting for your sudo password to stop PostgreSQL (Ctrl+C there leaves PostgreSQL running).
  Last resort: kill -KILL $pid   (then 'pgrep -af uvicorn' / 'pgrep -af next' for leftovers)."
      fi
      [ "$ticks" -eq 20 ] && echo "    still stopping (PostgreSQL shutdown may be waiting for a sudo password in the other terminal)..."
      sleep 0.5
      ticks=$((ticks + 1))
    done
    echo "Stopped."
    exit 0
    ;;
  "") ;;
  *) die "Unknown option: $1 (use --stop or --status)" ;;
esac

# --- Single instance ------------------------------------------------------------------
acquire_lock

pids=()
names=()
child=""
stopping=""
pg_dir=""
pg_marker=""

group_alive() { kill -0 -- "-$1" 2>/dev/null; }

stop_pg() { # stop PostgreSQL only if this run started it (the marker says so)
  [ -n "$pg_dir" ] || return 0
  if [ -e "$pg_marker" ]; then
    # Default signal handling in the subshell so Ctrl+C can abort a sudo prompt.
    (
      trap - INT TERM HUP
      "$PGCTL" stop --marker "$pg_marker"
    ) || echo "    PostgreSQL is still running. Stop it with: make db-stop" >&2
  fi
  rm -rf "$pg_dir"
  pg_dir=""
}

stop_all() {
  [ -z "$stopping" ] || return 0
  stopping=1
  trap '' INT TERM HUP
  local pid i
  if [ -n "$child" ]; then # a pgctl call is in flight: let it end
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null
    child=""
  fi
  if [ "${#pids[@]}" -gt 0 ]; then
    echo
    info "Stopping services..."
    for ((i = ${#pids[@]} - 1; i >= 0; i--)); do
      kill -TERM -- "-${pids[i]}" 2>/dev/null || true
    done
    local deadline=$((SECONDS + STOP_TIMEOUT))
    for pid in "${pids[@]}"; do
      while group_alive "$pid" && [ $SECONDS -lt $deadline ]; do sleep 0.2; done
      if group_alive "$pid"; then
        echo "    forcing kill of process group $pid" >&2
        kill -KILL -- "-$pid" 2>/dev/null || true
      fi
    done
    wait 2>/dev/null
  fi
  stop_pg
  release_lock
}

on_signal() {
  stop_all
  exit 130
}
trap on_signal INT TERM HUP
trap 'stop_all' EXIT

run_interruptible() { # run a command so INT/TERM are handled while it runs, not after
  "$@" 0<&0 &
  child=$!
  local rc
  wait "$child"
  rc=$?
  child=""
  return $rc
}

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# --- 1. Dependencies --------------------------------------------------------------------
if [ -z "${CHESSWAY_DEV_SKIP_CHECKS:-}" ]; then
  info "Checking dependencies"
  command -v node >/dev/null 2>&1 || die "Node.js not found. Install it (Gentoo: sudo emerge net-libs/nodejs)."
  command -v "$PNPM" >/dev/null 2>&1 || die "pnpm not found on PATH. Run: npm install -g pnpm   (user prefix; make sure \$(npm config get prefix)/bin is on PATH)"
  [ -x backend/.venv/bin/python ] || die "backend/.venv is missing. Run: make install"
  [ -d frontend/node_modules ] || die "frontend/node_modules is missing. Run: make install"
  if [ ! -f .env ]; then
    "$MAKE" --no-print-directory env || die "Could not create .env from .env.example."
  fi
fi

for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
  port_busy "$port" && die "Port $port is already in use (another Chessway instance or service?). Stop it first."
done

# --- 2. PostgreSQL ----------------------------------------------------------------------
info "Checking PostgreSQL"
pg_dir="$(mktemp -d)"
pg_marker="$pg_dir/started-by-make-dev"
# pgctl creates the marker only when IT started the service; an already-running server is
# left alone and, because there is no marker, is never stopped at exit.
run_interruptible "$PGCTL" ensure --marker "$pg_marker" \
  || die "PostgreSQL is not ready (see above)."

# --- 3. Migrations: report only ---------------------------------------------------------
run_interruptible "$PGCTL" migrations
case $? in
  0) ;;
  2) echo "    ${c_bold}Pending migrations are NOT applied automatically.${c_reset} Review them, then run: make migrate" ;;
  *) echo "    Could not read the migration state (see above); continuing." >&2 ;;
esac

# --- 4. Run both services ---------------------------------------------------------------
# Each service is its own session (setsid), so Ctrl+C in the terminal does not reach it
# directly and shutdown can signal the whole tree (uvicorn's reload worker, Next.js's
# children) through the process group.
label() { # label <name> <color>: prefix every line read from stdin
  local prefix="$2[$1]$c_reset"
  while IFS= read -r line || [ -n "$line" ]; do
    printf '%s %s\n' "$prefix" "$line"
  done
}

start_service() { # start_service <name> <color> <make-target>
  setsid "$MAKE" --no-print-directory "$3" > >(label "$1" "$2") 2>&1 &
  pids+=($!)
  names+=("$1")
}

start_service backend "$c_cyan" run-backend
start_service frontend "$c_magenta" frontend

cat <<EOF

${c_green}${c_bold}Chessway is starting${c_reset}
  Frontend:           http://localhost:$FRONTEND_PORT
  Backend:            http://localhost:$BACKEND_PORT
  API documentation:  http://localhost:$BACKEND_PORT/api/v1/docs
Press Ctrl+C to stop everything.

EOF

# Return as soon as either service exits; that is a failure (they run forever).
wait -n
code=$?
for i in "${!pids[@]}"; do
  if ! group_alive "${pids[i]}" || ! kill -0 "${pids[i]}" 2>/dev/null; then
    dead="${names[i]}"
    break
  fi
done
printf '%sError:%s %s exited unexpectedly (code %s). Stopping the other service.\n' \
  "$c_red" "$c_reset" "${dead:-a service}" "$code" >&2
stop_all
[ "$code" -ne 0 ] || code=1
exit "$code"
