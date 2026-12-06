# Chessway

**Your way to better chess.** — *PLAY. ANALYZE. IMPROVE.*

Chessway is a responsive web chess platform for desktop and mobile. This repository holds the
initial foundation: a Next.js frontend, a FastAPI backend, PostgreSQL and the tooling around them.
No chess features exist yet. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Stack

| Layer    | Technology                                                                 |
| -------- | -------------------------------------------------------------------------- |
| Frontend | Next.js 16 (App Router), TypeScript (strict), Tailwind CSS v4, shadcn/ui   |
| Backend  | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), Alembic        |
| Database | PostgreSQL 17                                                              |
| Chess    | python-chess (installed; used from the gameplay stage onward)              |
| AI       | OpenRouter through the backend only (later stage; no local models)        |
| Tooling  | Native dev (Make, pnpm, venv); optional Docker Compose; GitHub Actions CI  |

## Repository layout

```
.
├── frontend/          Next.js app (see docs/ARCHITECTURE.md)
├── backend/           FastAPI app, Alembic migrations, tests
├── docs/              Architecture, roadmap, development guide
├── infrastructure/    Reserved for deployment assets
├── scripts/           Developer scripts (check.sh)
├── .github/workflows/ CI
├── docker-compose.yml Optional containerised stack (not needed for native dev)
├── Makefile           Common commands (`make help`)
└── .env.example       All configuration, with placeholder values
```

## Native development on Gentoo (default, no Docker)

Requirements: Python 3.12+ (tested with 3.14), Node.js 22+ (tested with 26), pnpm 12
and PostgreSQL 17. Redis and other services are **not** needed.

### 1. pnpm (no corepack needed)

The version is pinned in `frontend/package.json` (`packageManager`). Install it for your user:

```bash
npm config get prefix                # must be user-owned, e.g. ~/.local/npm, with its bin/ on PATH
npm install -g pnpm@12.26.0
pnpm --version                       # 12.26.0
```

If the prefix is `/usr`, set a user prefix first: `npm config set prefix ~/.local/npm` and add
`~/.local/npm/bin` to `PATH`.

### 2. PostgreSQL 17 (one-time, needs root)

```bash
sudo emerge --ask dev-db/postgresql:17
sudo eselect postgresql set 17               # psql, createdb, ... on PATH

# Recommended before initialising: password auth over TCP (Gentoo's default is "trust").
sudo sed -i 's/^PG_INITDB_OPTS=.*/PG_INITDB_OPTS="--encoding=UTF8 --auth-local=peer --auth-host=scram-sha-256"/' \
    /etc/conf.d/postgresql-17

sudo emerge --config dev-db/postgresql:17    # initdb into /var/lib/postgresql/17/data
sudo rc-service postgresql-17 start
```

To save battery, **don't** add it to a runlevel. Start it when you work on Chessway, and run
`sudo rc-service postgresql-17 stop` when you're done. (If you want it at boot:
`sudo rc-update add postgresql-17 default`.)

### 3. Create the role and database (one-time)

```bash
sudo -u postgres createuser --pwprompt chessway    # type the POSTGRES_PASSWORD from .env
sudo -u postgres createdb --owner=chessway chessway
sudo -u postgres createdb --owner=chessway chessway_test   # only for make test-postgres
```

(`doas -u postgres …` works the same way.)

### 4. Install and run

```bash
make env          # creates .env from .env.example; set POSTGRES_PASSWORD
make install      # backend/.venv (pip) + frontend/node_modules (pnpm)
make db-setup     # guided: start, verify dev + test DB, offer to create chessway_test (asks first)
make db-verify    # runs the PostgreSQL integration tests and reports passed/failed/skipped
make db-start     # starts PostgreSQL through OpenRC if it is stopped (sudo)
make db-status    # server, dev + test databases, pending migrations
make migrate      # explicit: apply migrations to the development database
make dev          # everything in one terminal: PostgreSQL (if stopped), backend, frontend
make backend      # http://localhost:8000 (reports pending migrations, reloads on change)
make frontend     # http://localhost:3000 (in a second terminal)
```

- App: http://localhost:3000
- API health: http://localhost:8000/api/v1/health
- API docs: http://localhost:8000/api/v1/docs

### Lightweight mode (no PostgreSQL running)

```bash
make backend-lite   # no DB, no migrations; /health answers 503 "degraded"
make frontend
```

`make test` and `make check` never need a database. They run on SQLite. To verify against
the real PostgreSQL server (create `chessway_test` once, as in step 3:
`sudo -u postgres createdb --owner=chessway chessway_test`):

```bash
make test-postgres   # migrations, auth flows and concurrency on PostgreSQL
make smoke           # with make backend + make frontend running: end-to-end auth via the proxy
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#verifying-the-database-and-authentication) for
what each covers and the manual browser checklist. Signing in **does** need PostgreSQL, because
sessions and users live there. In lite mode, only `/login` and the public API endpoints work.

### Sign-in (email + password, Google)

Accounts sign in with email + password or with Google. For Google, put `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET` and `SECRET_KEY` in `.env`. Email sign-up works locally with no setup:
with `MAIL_BACKEND=outbox` (the development default), password reset emails are written
as `.eml` files to `backend/.mail-outbox/` instead of being sent. Production needs SMTP
credentials. Both setups are covered in [`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md).

### Your Chess.com games

Chessway is a personal analysis tool built around your own Chess.com history. Open **My Games**,
enter your Chess.com username, and it imports your public games through Chess.com's Published-Data
API (no password, no private data), then lets you review any game move by move. For engine
evaluation install Stockfish on the machine (`sudo emerge --ask games-board/stockfish`; it is
optional). Chessway is an independent product and is not affiliated with Chess.com. Details in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Optional: Docker Compose

`docker-compose.yml` and the Dockerfiles are kept for other developers and future deployment.
Native development doesn't use them. With Docker installed: `make up`, `make down`,
`make logs`, `make docker-db` (PostgreSQL only), `make docker-reset-db` (deletes the volume).

## Quality checks

```bash
make check       # ruff, mypy, pytest, eslint, tsc, prettier, vitest — same as CI
make test        # backend tests only
```

More detail: [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) ·
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) ·
[`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md) · [`docs/RATINGS.md`](docs/RATINGS.md)
