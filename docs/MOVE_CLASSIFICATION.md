# Move classification

Chessway annotates every analysed move with the traditional symbols:

| Symbol | Name        | Meaning                                                                        |
| ------ | ----------- | ------------------------------------------------------------------------------ |
| `!!`   | Brilliant   | A real sacrifice that Stockfish backs and that no other move matches           |
| `!`    | Good        | Practically the only move that works (and not an obvious one)                  |
| `!?`   | Interesting | A sacrifice with compensation, or one that can't be fully confirmed            |
| `?!`   | Dubious     | Gives up a noticeable part of the mover's winning chances                      |
| `?`    | Mistake     | Loses a large part of the winning chances                                      |
| `??`   | Blunder     | Throws away the position                                                       |

Most moves carry **no** annotation. That is intended: a best move is not automatically
brilliant or good, and a sacrifice is not automatically brilliant.

The code is `backend/app/modules/analysis/annotations.py` (pure functions over stored
Stockfish output: no engine, no I/O, no LLM). The frontend only renders the verdict and the
server-written explanation (`frontend/src/features/chess/lib/move-annotations.ts`).

## Inputs

For each move the classifier reads two consecutive stored positions: the one the move was
played from (`before`) and the one it led to (`after`). Each stores White-POV `cp` or `mate`,
the engine's best move, its principal variation (SAN) and the search depth. Analyses made
from this version on also store the **runner-up line** (MultiPV 2: `alt_move_san`, `alt_cp`,
`alt_mate`, `multipv`).

## Perspective and mate scores

Scores are stored from White's point of view. Everything is converted once, to the **mover's
winning chance** (0-100, the logistic fit used by Lichess):

- `win_chance(cp) = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)`; for Black it is `100 - white`;
- a mate score is 100 for the side that mates and 0 for the side that is mated; `mate = 0`
  means the side to move is checkmated;
- mate distances are read from the mover's side (`mate_for`): `mate > 0` for White means White
  mates, for Black it means Black is mated.

Moving from a mate to a slower mate, or being mated both before and after, loses nothing.
Allowing a forced mate from a non-mating position drops the winning chance to 0.

## Errors (`?!`, `?`, `??`)

`loss = max(0, chance_before - chance_after)` for the mover, in percentage points:

| Loss    | Annotation |
| ------- | ---------- |
| >= 10   | `?!`       |
| >= 20   | `?`        |
| >= 30   | `??`       |

Never an error: the engine's own best move (two separate searches differ by noise), and a
forced move (only one legal move). Each error also gets a heuristic **category** used by
Insights, first match wins: `allowed_mate`, `lost_material` (material still down after the
engine's line), `missed_tactic` (the engine's best move was a capture, check or promotion that
was not played), `threw_away_advantage` (winning chance was >= 65 and fell below 50),
`positional_slip`. Categories are heuristics, not engine facts.

## Positive annotations

Positive claims need evidence the data may not have. If it is missing, the claim is **not**
made. Common requirements: both searches reached depth >= 10 (a stability proxy), the move is
not practically forced (at least 3 legal moves), and the stored line could be replayed.

**Sacrifice.** The mover is down at least 2 points of material (pawn 1, minor 3, rook 5,
queen 9; so the exchange sacrifice counts) once the engine's line has settled, measured after
each of the mover's own replies in the line. And it is *voluntary*: the opponent's first reply
in that line captures the piece that just moved, and the piece is not a king. Material that
was falling anyway is not a sacrifice.

**`!!` Brilliant**: a sacrifice that is the engine's best move (or within 2 points of it),
leaves the mover at least level (>= 50%), when the mover was not already winning (< 85%), and
whose runner-up line is at least 3 points worse (needs MultiPV data).

**`!?` Interesting**: a voluntary sacrifice that stays within 8 points of the best move and
leaves at least 40%, but fails a `!!` condition: no runner-up data to confirm uniqueness, other
moves are about as good, or it is not the top move. A sacrifice while already winning (>= 85%)
gets no annotation.

**`!` Good**: the engine's best move, where the runner-up line is at least 15 points worse
(needs MultiPV data), that is not a sacrifice, not an obvious recapture (captures on the
square the opponent just captured on / moved to), not winning a piece outright (capturing a
minor piece or better), and not delivering checkmate.

## Evidence flag

Every move carries `evidence`: `full`, or `limited` when the data to certify positive claims
was missing (older single-line analyses, shallow depth, an unreplayable line). The review page
offers "Refine annotations", which stores a second analysis one depth level deeper with the
runner-up line; the original analysis is kept, and the deepest completed analysis is the one shown.

## Limitations

- Stockfish at modest depth: close calls can flip with depth. Annotations are evidence from one
  search, not proof.
- Only **voluntary piece sacrifices** are detected. Quiet sacrifices (leaving a different piece
  en prise), deflections and positional sacrifices are not recognised; this errs towards
  missing a brilliancy rather than inventing one.
- "Practically the only move" is judged from the runner-up line only. A third move that is
  also good does not change a `!`.
- A `!` can still be an easy move for a strong player; the exclusions for recaptures, captures
  of a piece and mates are heuristics for "obvious".
- Missed wins and missed mates are not separate annotations: a missed mate that still leaves
  a winning position loses little winning chance, so it is not flagged.
- Analyses stored before this version have a single line per position: `!!` and `!` are never
  assigned to them. Real-game validation (see below) showed brilliancies are rare in club play.
- Thresholds are fitted conventions (Lichess winning-chance model and its tiers), not
  universal truths. They are constants at the top of `annotations.py`.

## Validation

Tests: `backend/tests/test_annotations.py` (every annotation, perspective, mate scores, forced
moves, sacrifices and compensation, incomplete data), `test_stockfish_real.py` (real Stockfish
on a known game; skipped if the binary is missing) and `test_insights.py`. Run against 14 real
imported games with Stockfish 17.1 at depth 14, the classifier produced no `!!` or `!?` at all (club
games rarely contain real sacrifices) and a handful of `!`; three false positives found that way (king moves and won positions flagged as
sacrifices, `!` on piece captures, `!` on mate in one) are fixed and covered by tests.
