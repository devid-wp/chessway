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
                    └──(later)──▶ OpenRouter API, Stockfish, Chess.com API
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
    ├── auth/ users/ games/ analysis/ openings/ puzzles/ coach/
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

## Configuration

All configuration comes from environment variables, documented in `.env.example`. The backend
reads them only through `app.core.config.Settings`, which looks for `.env` in `backend/` or the
repo root. Secrets use `SecretStr`. Natively, the backend connects to PostgreSQL on
`localhost`. Docker Compose (optional) loads the same `.env` and overrides the database host.
