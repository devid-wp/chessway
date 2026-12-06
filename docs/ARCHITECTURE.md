# Architecture

Chessway is a **modular monolith**: one Next.js frontend and one FastAPI backend, which share a
single PostgreSQL database. Domains are separated by module boundaries in code, not by network
boundaries. We'll split out a service only when a measured need appears, for example running
Stockfish analysis on dedicated workers.

## Components and communication

```
Browser ──HTTP──▶ Next.js server (:3000)
                    │  /api/*  (rewrite proxy, server-side)
                    ▼
                 FastAPI (:8000) ──SQLAlchemy/psycopg──▶ PostgreSQL (:5432)
                    │
                    ├──HTTPS──▶ Chess.com Published-Data API (public, read-only)
                    ├──UCI────▶ Stockfish (child process of the backend)
                    └──(later)──▶ OpenRouter API
```

- **The browser only talks to the Next.js origin.** `next.config.ts` rewrites `/api/:path*` to
  `API_PROXY_TARGET`. That means:
  - No CORS in the normal flow, and future cookie-based auth stays same-site.
  - The backend URL isn't baked into client JS. It's a server-only variable
    (`http://localhost:8000` natively, `http://backend:8000` in Docker).
  - Caveat: Next resolves rewrites when the dev server starts, or at `next build` for
    production. A production image must have `API_PROXY_TARGET` set at build time.
- **All third-party AI calls go through the backend.** The OpenRouter key never reaches the
  browser. No local LLMs or local inference are used.
- The backend still has configurable CORS (`CORS_ORIGINS`) for direct API use from tools and
  local experiments.

## Backend (`backend/`)

```
app/
├── main.py            create_app(): FastAPI instance, CORS, router mount, lifespan
├── core/config.py     Settings (pydantic-settings) — the only place env vars are read
├── db/
│   ├── base.py        DeclarativeBase with a constraint naming convention
│   ├── session.py     async engine, session factory, get_db dependency, ping_database
│   └── models.py      imports all module models for Alembic autogenerate
├── api/v1/router.py   mounts every module router under /api/v1
└── modules/
    ├── health/        implemented: GET /api/v1/health
    ├── auth/          implemented: email + password, Google OIDC, sessions, CSRF (see AUTHENTICATION.md)
    ├── users/         implemented: profiles, usernames
    ├── ratings/       models only: Glicko-2 pools (see RATINGS.md)
    ├── games/ analysis/ openings/ puzzles/ coach/
    │   ├── router.py  HTTP layer (thin: validation, status codes)
    │   ├── schemas.py Pydantic request/response models
    │   ├── models.py  SQLAlchemy ORM models
    │   └── service.py business logic (no FastAPI imports)
alembic/               migrations (sync psycopg connection)
tests/                 pytest
```

Decisions:

- **Feature modules, not technical layers at the top level.** All code for a domain lives
  together. Within a module, `router → service → models` is the dependency direction.
  Routers stay thin.
- **SQLAlchemy 2.0 async with psycopg 3.** One driver (`postgresql+psycopg://`) serves both the
  async app and the synchronous Alembic environment. Async suits the future WebSocket game
  traffic.
- **Naming convention on `MetaData`.** It keeps constraint names deterministic, so Alembic
  autogenerate produces stable diffs.
- **Migrations run on dev start** (`alembic upgrade head` in `make backend`, or on container
  start with Docker). That's convenient in development. Production should run them as a
  separate deploy step.
- **Health semantics:** `GET /api/v1/health` returns `200` with `status: "ok"` when the
  database answers `SELECT 1`. If it doesn't, it returns `503` with `status: "degraded"` and
  `database: "unavailable"`. The Docker health check and the no-database lightweight dev mode
  (`make backend-lite`) rely on this.
- **Empty module routers are already mounted.** Adding an endpoint needs no wiring.

## Frontend (`frontend/src/`)

```
app/            App Router routes, layout, manifest.ts (PWA manifest)
components/
  ui/           shadcn/ui primitives (generated; edit sparingly)
  layout/       site-wide pieces (header, footer, logo)
features/       feature-scoped UI + logic (landing, system-status, …)
hooks/          reusable React hooks
services/       API client (apiFetch, ApiError) + per-resource calls
types/          shared TypeScript types (API contracts)
config/         site and API configuration
lib/            small utilities (cn)
styles/         globals.css — Tailwind v4 theme tokens
```

Decisions:

- **Server Components by default.** Client components (`"use client"`) are used only where
  interactivity is needed, such as the live status widget.
- **Feature folders** hold UI tied to one product area. Shared primitives go in `components/`.
- **Typed API layer.** `services/api-client.ts` is the single fetch wrapper. API types in
  `types/` mirror the backend's Pydantic schemas by hand for now. Generating them from
  `/api/v1/openapi.json` is a candidate once the API grows.
- **Visual identity:** warm paper and ink neutrals with a single brass accent, *Instrument
  Serif* for display type and *Geist* for UI. Theme tokens live in `styles/globals.css`.
- **PWA-ready:** web manifest and theme colour are in place. A service worker and offline
  support are deferred until there is something worth caching.
- `cacheComponents` (Next 16) is enabled as scaffolded.
- **Auth on the client.** `src/proxy.ts` redirects requests without a session cookie to
  `/login`. `features/auth/AuthProvider` mirrors `/api/v1/auth/me`, and `<AuthGuard>` (the
  `(app)` layout) is the authoritative gate. Pages under `(auth)` (`/login`, `/register`,
  `/forgot-password`, `/reset-password`, `/onboarding`) are outside the app
  shell; all but `/onboarding` are public.

## Chess.com import and game analysis

Chessway is a personal analysis product built around the user's own Chess.com history. It is an
independent product, not affiliated with Chess.com, and uses only the public Published-Data API
(no credentials, no private data). Chess.com identity is separate from sign-in: Google and
email/password authentication never touch it.

**Modules.** `chesscom` (connection + import), `games` (imported games, My Games API),
`analysis` (Stockfish, move annotations, insights), `coach` (OpenRouter conversations).

**Tables** (migration `5d7e2a91c4f3`):

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `chesscom_accounts` | One connected username per user, public profile, import job state | `UNIQUE(user_id)` |
| `chesscom_archive_syncs` | Per-month state: status, counts, ETag/Last-Modified, errors | `UNIQUE(account_id, year, month)` |
| `imported_games` | Games with PGN and metadata | `UNIQUE(user_id, source, external_id)`; indexes for newest-first, result and time-class filters |
| `game_analyses` | Stored Stockfish output (JSONB on PostgreSQL) | `UNIQUE(game_id, depth)` |

`external_id` comes from the game URL (`live/123456789`, `daily/987654`). Deleting a connection
cascades to its games, analyses and archive rows.

**Import flow** (`chesscom/importer.py`). `PUT /chesscom/account` validates the public profile,
stores the connection and starts a background task, returning immediately.

1. *Claim*: a conditional `UPDATE` sets `import_status=running` unless a run with a fresh
   heartbeat already holds the account, so there is one run per account even across processes.
2. Refresh the profile and fetch the archive list; process months **oldest first**, one request
   at a time.
3. Per month: parse, `INSERT ... ON CONFLICT DO NOTHING`, update the month row and heartbeat,
   **commit**. Progress is durable per month.
4. A month synced after it ended (plus a 6 h grace period) is final and never fetched again.
   Current/unfinished months are re-fetched with `If-None-Match`; unchanged ones cost a 304.
   Failed months are retried on the next sync.

*Resume*: a `running` import whose heartbeat is older than `CHESSCOM_STALE_IMPORT_SECONDS` is
reported as `interrupted`; at backend start such imports are resumed automatically, and
"Sync now" resumes them manually. Re-processing a month can never duplicate games.

*Etiquette* (`chesscom/client.py`): descriptive User-Agent, strictly serial requests with a
minimum gap, `Retry-After` honoured on 429, exponential backoff on 5xx/network errors,
404/410 mapped to clear errors, URLs built only from validated usernames and integers. Variants
(Chess960, etc.), games without PGN, and unparsable PGN are skipped and counted per month.

**Background tasks** (`core/jobs.py`) are plain asyncio tasks inside the backend process. This
is deliberate for the first version (no broker, no extra service). Limits: a restart interrupts
running work (recovered as above); jobs are not distributed across processes (the database claim
keeps them safe, but a second process doesn't share the first one's tasks); no priorities or
retries beyond the import's own. If imports or analysis outgrow this, replace `BackgroundJobs`
with a queue worker behind the same `ImportManager`/`AnalysisManager` interfaces.

**Stockfish** (`analysis/engine.py`) runs server-side over UCI via python-chess; it is never
run in the browser and never involves an LLM. `POST /games/{id}/analysis` evaluates the start
position and the position after every move at a configurable depth (clamped to
`ANALYSIS_MIN_DEPTH..ANALYSIS_MAX_DEPTH`), stores score (White's view), best move and principal
variation per position, and is reused for the same `(game, depth)`. A game is only reported as
analysed when the stored row is `completed`; a pending/running/failed analysis exposes no
evaluations. It also stores the runner-up line (MultiPV 2) so that "only move" can be judged.
Move annotations (`!!`, `!`, `!?`, `?!`, `?`, `??`) are derived, deterministically, from the stored
scores by `analysis/annotations.py`; see [MOVE_CLASSIFICATION.md](MOVE_CLASSIFICATION.md) for the
rules and their limits. `GET /insights/moves` counts them over the user's analysed games and
returns nothing statistical until at least three games are analysed.

**AI Coach** (`coach/`): questions are answered by OpenRouter, called from the backend only
(`openrouter.py`; the key never reaches the browser and is never logged). For each question the
server builds verified context (`context.build_position_context`): game metadata, player colour,
the FEN at the position asked about, the move played, neighbouring moves, Stockfish evaluation,
best move and line, the runner-up, the move's annotation and the server's explanation, relevant
annotations of the game, the analysis runs, recurring weaknesses across games, and an explicit
`limitations` list for anything missing. The coach's instructions (`prompts.py`) live only on the
server. Conversations are stored in PostgreSQL (`coach_sessions`, `coach_messages`), per user and
game; every endpoint returns 404 for another user's data. A question and its answer are stored
together only after the model answered, so a failed OpenRouter call (timeout, 429, 5xx, bad
key, empty answer) leaves the conversation untouched and returns a generic error. Protections,
all in-process like the auth rate limiter: per-user burst and hourly budgets
(`COACH_BURST_PER_USER`, `COACH_PER_USER` in `core/rate_limit.py`), one question at a time per
user, `COACH_MAX_CONCURRENT` model calls at once (beyond that: refused with `Retry-After`), a
message length cap and a per-conversation size cap. The browser replays every variation the coach
writes with the rules engine and flags lines that are not legal.
`GET /coach/games/{id}/context` still returns the public, non-private facts for a game.

## Configuration

All configuration comes from environment variables, documented in `.env.example`. The backend
reads them only through `app.core.config.Settings`, which looks for `.env` in `backend/` or the
repo root. Secrets use `SecretStr`. Natively, the backend connects to PostgreSQL on
`localhost`. Docker Compose (optional) loads the same `.env` and overrides the database host.
