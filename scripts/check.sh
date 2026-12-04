#!/usr/bin/env bash
# Run every local quality check (mirrors CI). Usage: scripts/check.sh
# Needs neither Docker nor PostgreSQL.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
pnpm="${PNPM:-pnpm}"

echo "==> Backend"
cd "$root/backend"
bin=".venv/bin"
if [ ! -x "$bin/python" ]; then
  echo "backend/.venv missing — run 'make install'"
  exit 1
fi
"$bin/ruff" check . ../scripts
"$bin/ruff" format --check . ../scripts
"$bin/mypy" app tests
"$bin/pytest" -q

echo "==> Frontend"
cd "$root/frontend"
if ! command -v "$pnpm" >/dev/null 2>&1; then
  echo "pnpm not found — see README.md ('npm install -g pnpm@<version from package.json>')"
  exit 1
fi
"$pnpm" run -s lint
"$pnpm" run -s typecheck
"$pnpm" run -s format:check
"$pnpm" run -s test

echo "All checks passed."
