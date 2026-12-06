# Roadmap

Stages are ordered by dependency. Each stage should ship working, tested functionality before
the next begins.

## Stage 0 — Foundation ✅

Monorepo, FastAPI and Next.js skeletons, PostgreSQL, SQLAlchemy and Alembic, health endpoint,
Docker Compose, CI, docs.

## Stage 1 — Accounts ✅

- Authentication (`auth`): email + password accounts (Argon2id, immediate sign-in after sign-up, password
  reset, rate limiting) and Google sign-in (OIDC + PKCE), one server-side session system, CSRF
  protection, logout. See [AUTHENTICATION.md](AUTHENTICATION.md).
- User profiles (`users`): username onboarding, profile editing, username availability.
- Rating pools (`ratings`): Glicko-2 storage for bullet, blitz, rapid and classical, with no
  updates yet. See [RATINGS.md](RATINGS.md).
- First real migration, plus a SQLite-backed test database fixture.
- Follow-ups: add a password to Google accounts, change email, unlinking identities, session
  list, shared rate-limit store for multi-process deployments.

## Stage 2 — Board and local play

- Interactive, responsive board component (frontend).
- Game model and move validation with python-chess (`games`).
- PGN import and export, and game storage.

## Stage 3 — Engines and analysis

- Stockfish integration (`analysis`): position evaluation and full-game review. *(Server-side
  engine, stored per-game analysis and review UI are in place; requires a local `stockfish`.)*
- Play against the engine at adjustable strength.
- Likely introduces a background job queue (Redis), justified by long-running analysis.

## Stage 4 — Online play

- Real-time games over WebSockets, time controls, matchmaking.
- Rating updates after completed rated games (procedure in [RATINGS.md](RATINGS.md)), and
  game history.

## Stage 5 — Training

- Tactical puzzles (`puzzles`) with puzzle rating.
- Opening explorer and repertoire management (`openings`).

## Stage 6 — AI coach and imports

- AI Chess Coach (`coach`) through OpenRouter, called from the backend only. It explains
  engine analysis in plain language. ✅ Grounded in Stockfish context, stored conversations,
  rate limits; move annotations (`!!` to `??`) and move-quality Insights. See
  [MOVE_CLASSIFICATION.md](MOVE_CLASSIFICATION.md).
- Chess.com game import by username (`chesscom`, `games`). ✅ Public profile connection, full
  history import, incremental sync, My Games, game review. See [ARCHITECTURE.md](ARCHITECTURE.md).

## Stage 7 — Profiles and progress

- Statistics, progress tracking and dashboards.
- PWA offline support and installability polish.
