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
DB_READY := $(VENV_BIN)/python scripts/db_ready.py
# Only watch app code for reloads (not .venv) — far fewer inotify watches, less CPU.
UVICORN := .venv/bin/uvicorn app.main:app --reload --reload-dir app

.PHONY: help env install backend backend-lite frontend db migrate migration test lint format \
	check check-python check-pnpm check-venv up down logs docker-db docker-reset-db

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
backend: check-venv ## Run the backend with reload (needs PostgreSQL; applies migrations first)
	@$(DB_READY) || { \
		echo; \
		echo "Start PostgreSQL first:  sudo rc-service postgresql-$(PG_SLOT) start"; \
		echo "Not installed yet? See 'Native development on Gentoo' in README.md."; \
		echo "Or run without a database:  make backend-lite"; \
		exit 1; }
	cd backend && .venv/bin/alembic upgrade head && exec $(UVICORN)

backend-lite: check-venv ## Run the backend without PostgreSQL (no migrations; /health reports "degraded")
	@echo "Lightweight mode: no database, no migrations. DB-backed endpoints will fail."
	cd backend && exec $(UVICORN)

frontend: check-pnpm ## Run the Next.js dev server (http://localhost:3000)
	@test -d frontend/node_modules || { echo "frontend/node_modules missing - run 'make install'"; exit 1; }
	cd frontend && \
		API_PROXY_TARGET="$${API_PROXY_TARGET:-$$(sed -n 's/^API_PROXY_TARGET=//p' ../.env 2>/dev/null | tail -n 1)}" && \
		API_PROXY_TARGET="$${API_PROXY_TARGET:-http://localhost:8000}" \
		NEXT_TELEMETRY_DISABLED=1 exec $(PNPM) dev

db: check-venv ## Verify the native PostgreSQL is installed and reachable, then apply migrations
	@{ command -v postgres >/dev/null 2>&1 || ls /usr/lib*/postgresql-*/bin/postgres >/dev/null 2>&1; } || { \
		echo "PostgreSQL is not installed. On Gentoo:"; \
		echo "  sudo emerge --ask dev-db/postgresql:$(PG_SLOT)"; \
		echo "then follow 'Native development on Gentoo' in README.md."; \
		exit 1; }
	@$(DB_READY) || { \
		echo; \
		echo "PostgreSQL is installed but not reachable with the settings in .env."; \
		echo "  Start it:            sudo rc-service postgresql-$(PG_SLOT) start"; \
		echo "  Role/db missing?     see README.md, step 'Create the role and database'"; \
		exit 1; }
	cd backend && .venv/bin/alembic upgrade head

migrate: check-venv ## Apply database migrations
	cd backend && .venv/bin/alembic upgrade head

migration: check-venv ## Create a migration: make migration m="add users table"
	cd backend && .venv/bin/alembic revision --autogenerate -m "$(m)"

# --- Quality ----------------------------------------------------------------
test: check-venv ## Run backend tests (no database needed)
	cd backend && .venv/bin/pytest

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
