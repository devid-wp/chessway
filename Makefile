.DEFAULT_GOAL := help
SHELL := /bin/sh

# Native development is the default. Docker targets at the bottom are optional.
PYTHON ?= python3
PNPM ?= pnpm
# Must match "packageManager" in frontend/package.json.
PNPM_VERSION := 12.26.0
# Gentoo PostgreSQL slot (dev-db/postgresql:17, OpenRC service postgresql-17).
PG_SLOT ?= 17

BACKEND_VENV := backend/.venv
VENV_BIN := $(BACKEND_VENV)/bin
# PostgreSQL helper (scripts/pgctl): never migrates, resets or drops anything.
PGCTL := PG_SLOT="$(PG_SLOT)" scripts/pgctl
# Only watch app code for reloads (not .venv) — far fewer inotify watches, less CPU.
UVICORN := .venv/bin/uvicorn app.main:app --reload --reload-dir app

.PHONY: help env install backend backend-lite play frontend db-setup db-verify db-status db-start db-stop migrate migration test test-postgres create-test-user reset-test-user-password smoke lint format \
	check check-python check-pnpm check-venv run-backend dev dev-stop up down logs docker-db docker-reset-db

help: ## Show available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  \033[1m%-16s\033[0m %s\n", $$1, $$2}'

env: ## Create .env from .env.example (if missing)
	@test -f .env || (cp .env.example .env && echo "Created .env - review the values.")

# --- Setup ------------------------------------------------------------------
check-python:
	@$(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 12))' \
		|| { echo "Python 3.12+ required ($(PYTHON) is $$($(PYTHON) --version 2>&1))."; exit 1; }

check-pnpm:
	@command -v $(PNPM) >/dev/null 2>&1 || { \
		echo "pnpm not found. Install it for your user (no root, no corepack):"; \
		echo "  npm install -g pnpm@$(PNPM_VERSION)"; \
		echo "and make sure npm's global bin dir (npm config get prefix)/bin is on PATH."; \
		exit 1; }

check-venv:
	@test -x $(VENV_BIN)/python || { echo "backend/.venv missing - run 'make install'"; exit 1; }

install: check-python check-pnpm ## Install backend (venv) and frontend (pnpm) dependencies
	test -x $(VENV_BIN)/python || $(PYTHON) -m venv $(BACKEND_VENV)
	$(VENV_BIN)/pip install -e "./backend[dev]"
	cd frontend && $(PNPM) install --frozen-lockfile

# --- Native development -----------------------------------------------------
backend: check-venv ## Run the backend with reload (needs PostgreSQL running; reports pending migrations, never applies them)
	@$(PGCTL) ensure --no-start
	@$(PGCTL) migrations; rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 2 ]
	@$(MAKE) --no-print-directory run-backend

run-backend: check-venv
	cd backend && exec $(UVICORN)

dev: ## Start everything: PostgreSQL (if stopped), backend + frontend in one terminal; pending migrations are reported, not applied
	@PNPM="$(PNPM)" PG_SLOT="$(PG_SLOT)" exec scripts/dev.sh

dev-stop: ## Stop a running 'make dev' (Ctrl+C in its terminal works too)
	@scripts/dev.sh --stop

backend-lite: check-venv ## Run the backend without PostgreSQL (no migrations; /health reports "degraded")
	@echo "Lightweight mode: no database, no migrations. DB-backed endpoints will fail."
	cd backend && exec $(UVICORN)

play: check-venv ## Run the backend on a local SQLite file (no PostgreSQL; for trying the app)
	@echo "Play mode: SQLite database backend/.play.db (delete it to start over)."
	cd backend && export SQLITE_PATH=.play.db && .venv/bin/alembic upgrade head && exec $(UVICORN)

frontend: check-pnpm ## Run the Next.js dev server (http://localhost:3000)
	@test -d frontend/node_modules || { echo "frontend/node_modules missing - run 'make install'"; exit 1; }
	cd frontend && \
		API_PROXY_TARGET="$${API_PROXY_TARGET:-$$(sed -n 's/^API_PROXY_TARGET=//p' ../.env 2>/dev/null | tail -n 1)}" && \
		API_PROXY_TARGET="$${API_PROXY_TARGET:-http://localhost:8000}" \
		NEXT_TELEMETRY_DISABLED=1 exec $(PNPM) dev

db-setup: check-venv ## Guided setup: start PostgreSQL if stopped, verify dev + test DB and roles, offer to create the test DB (asks first)
	@$(PGCTL) setup

db-verify: check-venv ## Verify the test target, run make test-postgres, report passed/failed/skipped
	@$(PGCTL) verify

db-status: check-venv ## Report PostgreSQL: service, dev + test databases, pending migrations (read-only, no sudo)
	@$(PGCTL) status

db-start: check-venv ## Start PostgreSQL via OpenRC if it is stopped (uses sudo; a running server is left alone)
	@$(PGCTL) ensure

db-stop: check-venv ## Stop the PostgreSQL service (uses sudo; refuses while 'make dev' is running)
	@scripts/dev.sh --status >/dev/null 2>&1 && { echo "make dev is running: stop it first (make dev-stop)."; exit 1; } || true
	@$(PGCTL) stop

migrate: check-venv ## Apply migrations to the DEVELOPMENT database (explicit; never run automatically)
	@$(PGCTL) ensure --no-start
	cd backend && .venv/bin/alembic upgrade head

migration: check-venv ## Create a migration: make migration m="add users table"
	cd backend && .venv/bin/alembic revision --autogenerate -m "$(m)"

# --- Quality ----------------------------------------------------------------
test: check-venv ## Run backend tests (no database needed)
	cd backend && .venv/bin/pytest

test-postgres: check-venv ## Run PostgreSQL integration tests against <POSTGRES_DB>_test only (refuses anything else)
	@$(PGCTL) check-test
	cd backend && CHESSWAY_PG_TESTS=1 .venv/bin/pytest tests/integration -v

create-test-user: check-venv ## Create the local test account (idempotent; prints a random password once)
	cd backend && .venv/bin/python -m app.devtools.dev_user create

reset-test-user-password: check-venv ## Set a NEW random password for the local test account (dev only)
	cd backend && .venv/bin/python -m app.devtools.dev_user reset-password

smoke: check-venv ## End-to-end auth smoke test against the running stack (make backend + make frontend)
	$(VENV_BIN)/python scripts/auth_smoke.py

lint: check-venv check-pnpm ## Lint and type-check backend and frontend
	cd backend && .venv/bin/ruff check . && .venv/bin/mypy app tests
	cd frontend && $(PNPM) run lint && $(PNPM) run typecheck

format: check-venv check-pnpm ## Format backend and frontend code
	cd backend && .venv/bin/ruff check --fix . && .venv/bin/ruff format .
	cd frontend && $(PNPM) run format

check: ## Run all checks (mirrors CI; no database needed)
	PNPM="$(PNPM)" scripts/check.sh

# --- Docker (optional; not needed for native development) -------------------
up: env ## [Docker] Start the full stack (db, backend, frontend)
	docker compose up --build

down: ## [Docker] Stop the stack
	docker compose down

logs: ## [Docker] Follow logs
	docker compose logs -f

docker-db: env ## [Docker] Start only PostgreSQL in a container
	docker compose up -d db

docker-reset-db: ## [Docker] Stop the stack AND delete the database volume (destructive)
	docker compose down -v
