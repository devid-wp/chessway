# Ratings

Chessway rates players with **Glicko-2** (Glickman, 2012). Each user has an independent rating in
each of four pools.

| Pool      | Typical estimated duration*  |
| --------- | ---------------------------- |
| Bullet    | < 3 minutes                  |
| Blitz     | 3–8 minutes                  |
| Rapid     | 8–25 minutes                 |
| Classical | ≥ 25 minutes                 |

\* Estimated duration = initial seconds + 40 × increment. This mapping will be fixed in code
with the online-play stage, not before.

## Storage (`ratings` table)

One row per `(user_id, pool)`, created for all four pools when the user registers.

| Column          | Meaning                                       | Default |
| --------------- | --------------------------------------------- | ------- |
| `rating`        | r, Glicko scale                               | 1500    |
| `deviation`     | RD, Glicko scale                              | 350     |
| `volatility`    | σ                                             | 0.06    |
| `rated_games`   | completed rated games in this pool            | 0       |
| `last_rated_at` | finish time of the last rated game            | null    |

- `provisional` is derived rather than stored: it is true while `deviation > 110` (the same
  convention Lichess uses). Clients show provisional ratings with a trailing `?`.
- Check constraints: `deviation > 0`, `volatility > 0`, `rated_games >= 0`.
- With `rated_games = 0`, the UI shows **Unrated**, never the 1500 default.

## What changes ratings

**Only completed, rated online games between two Chessway accounts.** Nothing that exists today
changes ratings:

- Local two-player games are never sent to the server and never rated.
- Engine games, analysis, imports and puzzles never touch these pools. Puzzles will get their
  own rating.

## Planned update procedure (online-play stage)

Run this when a rated game reaches a final result (mate, resignation, timeout with mating
material, draw by agreement or rule). Aborted games and games with fewer than two moves are
not rated.

1. In one transaction, lock both players' rows for the game's pool:
   `SELECT … FROM ratings WHERE (user_id, pool) IN (…) FOR UPDATE`, ordered by `user_id` to
   avoid deadlocks.
2. **Inactivity.** Treat each player's time since `last_rated_at` as elapsed rating periods.
   Grow the deviation with φ* = √(φ² + σ²·t), capped at 350.
3. **Update.** Apply one Glicko-2 step per player against the opponent's *pre-game* (r, RD),
   with score 1 / 0.5 / 0. Compute the volatility with the Illinois algorithm, τ = 0.5 (system
   constant, to be tuned). Clamp RD to [45, 350] and r to [400, 4000].
4. Write r, RD, σ, `rated_games + 1` and `last_rated_at`. In the same transaction, also write
   a `rating_history` row (game id, pool, before/after values). That table arrives with the
   games schema.
5. Commit, then broadcast new ratings to both players.

The implementation belongs in `app/modules/ratings/service.py` as a pure function,
`(player, opponent, score, elapsed) → new state`, plus a thin persistence wrapper. It should be
tested against the worked example in Glickman's paper.
