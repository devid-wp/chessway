#!/usr/bin/env bash
# Start the Chessway dev stack natively (backend + frontend) in one terminal.
# Ctrl-C stops everything. No Docker, no sudo, no background services left behind.
#
# Usage: ./start.sh [--lite | --db]
#   (default)  use PostgreSQL if it's reachable, otherwise fall back to lite mode
#   --lite     never touch the database (make backend-lite)
#   --db       require PostgreSQL; exit if it isn't reachable (make backend)
set -euo pipefail

root="$(cd "$(dirname "$0")" && pwd)"
cd "$root"

mode=auto
case "${1:-}" in
  "") ;;
  --lite) mode=lite ;;
  --db) mode=db ;;
  -h | --help)
    sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
    ;;
  *)
    echo "Unknown option: $1 (try --help)" >&2
    exit 2
    ;;
esac

# --- Preflight ---------------------------------------------------------------
[ -f .env ] || make --no-print-directory env

missing=()
[ -x backend/.venv/bin/python ] || missing+=("backend/.venv")
[ -d frontend/node_modules ] || missing+=("frontend/node_modules")
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing: ${missing[*]} - run 'make install' first." >&2
  exit 1
fi
command -v "${PNPM:-pnpm}" >/dev/null 2>&1 || {
  echo "pnpm not found on PATH (expected in ~/.local/npm/bin)." >&2
  exit 1
}

backend_target=backend-lite
if [ "$mode" != lite ]; then
  if backend/.venv/bin/python scripts/db_ready.py; then
    backend_target=backend
  elif [ "$mode" = db ]; then
    echo "Start it with: sudo rc-service postgresql-17 start" >&2
    exit 1
  else
    echo "-> Falling back to lite mode (no database). Use --db to require PostgreSQL."
  fi
fi

# --- Run ---------------------------------------------------------------------
# Each service gets its own process group (setsid) so shutdown also reaches
# uvicorn's reload worker and Next.js's child processes.
pids=()

cleanup() {
  trap - INT TERM EXIT
  echo
  echo "Stopping..."
  for pid in "${pids[@]}"; do
    kill -TERM -- "-$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

setsid make --no-print-directory "$backend_target" &
pids+=($!)
setsid make --no-print-directory frontend &
pids+=($!)

echo "Backend ($backend_target): http://localhost:8000/api/v1/docs"
echo "Frontend:                http://localhost:3000"
echo "Press Ctrl-C to stop."

# Exit (and stop the other service) as soon as either one dies.
set +e
wait -n
status=$?
exit "$status"
