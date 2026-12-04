# Roadmap

Stages are ordered by dependency. Each stage should ship working, tested functionality before
the next begins.

## Stage 0 — Foundation ✅

Monorepo, FastAPI and Next.js skeletons, PostgreSQL, SQLAlchemy and Alembic, health endpoint,
Docker Compose, CI, docs.

## Stage 1 — Accounts

- Authentication (`auth`): registration, login, sessions or tokens, password hashing.
- User profiles (`users`): basic profile and settings.
- First real migrations, and a test database fixture for integration tests.

## Stage 2 — Board and local play

- Interactive, responsive board component (frontend).
- Game model and move validation with python-chess (`games`).
- PGN import and export, and game storage.

## Stage 3 — Engines and analysis

- Stockfish integration (`analysis`): position evaluation and full-game review.
- Play against the engine at adjustable strength.
- Likely introduces a background job queue (Redis), justified by long-running analysis.

## Stage 4 — Online play

- Real-time games over WebSockets, time controls, matchmaking.
- Ratings and game history.

## Stage 5 — Training

- Tactical puzzles (`puzzles`) with puzzle rating.
- Opening explorer and repertoire management (`openings`).

## Stage 6 — AI coach and imports

- AI Chess Coach (`coach`) through OpenRouter, called from the backend only. It explains
  engine analysis in plain language.
- Chess.com game import by username (`games`).

## Stage 7 — Profiles and progress

- Statistics, progress tracking and dashboards.
- PWA offline support and installability polish.
