"""Traditional move annotations (!!, !, !?, ?!, ?, ??) from stored Stockfish output.

Pure and deterministic: the input is two consecutive stored positions (the
position the move was played from, and the one it led to) and the output is
a verdict plus the facts it rests on. No engine, no I/O, no LLM.

How a verdict is reached (see docs/MOVE_CLASSIFICATION.md for the full rules):

* Everything is measured in the *mover's* winning chances (0-100), derived
  from White-POV scores, so mate scores and side to move are normalised once.
* Errors (`?!`, `?`, `??`) come from the winning-chance loss of the move, the
  same tiers the rest of the product already uses. Forced moves (a single
  legal move) and the engine's own best move are never errors.
* `!!`, `!?` and `!` are *positive* claims and need evidence beyond "the
  engine liked it":
    - a sacrifice is real only if the mover is still behind in material at the
      end of the engine's line (after captures settle), not merely after one move;
    - `!!` needs a real sacrifice that is (almost) the engine's best move, keeps
      the position at least equal, is not already winning, is not forced, and
      is clearly better than the next best alternative (MultiPV);
    - `!` needs the engine's best move to be practically the only good one:
      the second best move must lose a lot of winning chances. Obvious
      recaptures and forced moves never qualify.
* If the data to certify a claim is missing (older single-line analyses, a
  truncated line, shallow depth) the claim is *not* made. At most a
  "limited evidence" `!?` is given for a verified sacrifice.
"""

from __future__ import annotations

from typing import Any, Literal

import chess

from app.modules.analysis.evaluation import side_win_chance

Side = Literal["white", "black"]
Annotation = Literal["brilliant", "good", "interesting", "dubious", "mistake", "blunder"]
Evidence = Literal["full", "limited"]
ErrorCategory = Literal[
    "allowed_mate", "lost_material", "missed_tactic", "threw_away_advantage", "positional_slip"
]
Phase = Literal["opening", "middlegame", "endgame"]

SYMBOLS: dict[Annotation, str] = {
    "brilliant": "!!",
    "good": "!",
    "interesting": "!?",
    "dubious": "?!",
    "mistake": "?",
    "blunder": "??",
}

# Winning-chance points lost by the mover (same tiers as evaluation.classify).
DUBIOUS, MISTAKE, BLUNDER = 10.0, 20.0, 30.0

# A move within this many points of the engine's best counts as "the best move" for
# positive claims (depth-to-depth noise between two separate searches).
NEAR_BEST = 2.0
# `!?`: a sacrifice may cost a little more than that and still be interesting.
INTERESTING_MAX_LOSS = 8.0
# Net material the mover must still be down once the engine's line has settled
# (pawn=1, minor=3, rook=5, queen=9). 2 covers the exchange sacrifice.
SACRIFICE_MIN_DEFICIT = 2
# `!!`: not when the mover was already clearly winning, and the position after
# the sacrifice must be at least level.
BRILLIANT_MAX_WIN_BEFORE = 85.0
BRILLIANT_MIN_WIN_AFTER = 50.0
# `!?`: the sacrifice must at least leave the mover with real counterplay.
INTERESTING_MIN_WIN_AFTER = 40.0
# Best vs second-best line, in winning-chance points of the mover.
BRILLIANT_MIN_GAP = 3.0
GOOD_MIN_GAP = 15.0
# Fewer legal moves than this and the move is practically forced.
MIN_FREE_MOVES = 3
# Both searches must have reached this depth for a positive claim.
MIN_TRUSTED_DEPTH = 10

PIECE_VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}
OPENING_MAX_PLY = 20
ENDGAME_MAX_NON_PAWN = 14


def has_score(position: dict[str, Any]) -> bool:
    return position.get("cp") is not None or position.get("mate") is not None


def mate_for(position: dict[str, Any], side: Side) -> int | None:
    """Mate distance from `side`'s view: >0 `side` mates, <0 `side` is mated, None if no mate."""
    mate = position.get("mate")
    if mate is None:
        return None
    if mate == 0:  # the side to move is checkmated
        return -1 if position.get("turn") == side else 1
    return int(mate) if side == "white" else -int(mate)


def _balance(board: chess.Board, side: chess.Color) -> int:
    total = 0
    for piece in board.piece_map().values():
        value = PIECE_VALUE.get(piece.piece_type, 0)
        total += value if piece.color == side else -value
    return total


def _non_pawn_material(board: chess.Board) -> int:
    return sum(
        PIECE_VALUE.get(p.piece_type, 0)
        for p in board.piece_map().values()
        if p.piece_type != chess.PAWN
    )


def phase_of(board: chess.Board, ply: int) -> Phase:
    if ply <= OPENING_MAX_PLY:
        return "opening"
    return "endgame" if _non_pawn_material(board) <= ENDGAME_MAX_NON_PAWN else "middlegame"


def _safe_board(fen: Any) -> chess.Board | None:
    if not isinstance(fen, str):
        return None
    try:
        return chess.Board(fen)
    except ValueError:
        return None


def _safe_move(board: chess.Board, uci: Any) -> chess.Move | None:
    if not isinstance(uci, str):
        return None
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return None
    return move if move in board.legal_moves else None


def settled_deficit(board: chess.Board, move: chess.Move, line: list[str]) -> tuple[int, bool]:
    """Material the mover is down once the engine's line has settled.

    `line` is the engine's principal variation (SAN) from the position *after*
    `move`. Material is read after each of the mover's own moves in that line,
    i.e. when a capture sequence has been answered, and the last such point
    wins. Returns (deficit, complete): `complete` is False when the stored line
    could not be replayed, in which case the deficit must not be trusted.
    """
    mover = board.turn
    base = _balance(board, mover)
    work = board.copy(stack=False)
    work.push(move)
    settled = _balance(work, mover)
    for index, san in enumerate(line):
        try:
            reply = work.parse_san(san)
        except ValueError:
            return base - settled, False
        work.push(reply)
        if index % 2 == 1:  # the mover has just answered
            settled = _balance(work, mover)
    return base - settled, True


def is_voluntary_sacrifice(board: chess.Board, move: chess.Move, line: list[str]) -> bool:
    """The opponent's first reply in the engine's line takes the piece that just moved.

    That is what separates a sacrifice from material that was falling anyway (a piece already
    attacked, a trade the mover was going to make regardless). A king can't be sacrificed.
    Quiet sacrifices (leaving a different piece en prise) are deliberately not recognised:
    this errs towards missing a sacrifice rather than inventing one.
    """
    if not line or board.piece_type_at(move.from_square) == chess.KING:
        return False
    work = board.copy(stack=False)
    work.push(move)
    try:
        reply = work.parse_san(line[0])
    except ValueError:
        return False
    return work.is_capture(reply) and reply.to_square == move.to_square


def _wc_text(value: float) -> str:
    return f"{round(value)}%"


def _alt_chance(before: dict[str, Any], side: Side) -> float | None:
    if before.get("alt_cp") is None and before.get("alt_mate") is None:
        return None
    return side_win_chance({"cp": before.get("alt_cp"), "mate": before.get("alt_mate")}, side)


def _category(
    *,
    before: dict[str, Any],
    after: dict[str, Any],
    board: chess.Board,
    move: chess.Move | None,
    side: Side,
    deficit: int,
    chance_before: float,
    chance_after: float,
) -> ErrorCategory:
    mate_after = mate_for(after, side)
    if mate_after is not None and mate_after < 0 and mate_for(before, side) is None:
        return "allowed_mate"
    if deficit >= SACRIFICE_MIN_DEFICIT:
        return "lost_material"
    best = _safe_move(board, before.get("best_move_uci"))
    if (
        best is not None
        and best != move
        and (board.is_capture(best) or board.gives_check(best) or best.promotion is not None)
    ):
        return "missed_tactic"
    if chance_before >= 65.0 and chance_after < 50.0:
        return "threw_away_advantage"
    return "positional_slip"


def _none(reason: str, evidence: Evidence = "full") -> dict[str, Any]:
    return {
        "annotation": None,
        "symbol": None,
        "reason": reason,
        "explanation": None,
        "evidence": evidence,
        "sacrifice": None,
        "category": None,
        "phase": None,
        "alt_move_san": None,
    }


def annotate_move(
    before: dict[str, Any], after: dict[str, Any], previous: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Verdict for the move that turned stored position `before` into `after`.

    `previous` is the stored position before `before` (its `move_uci` is the
    opponent's last move), used to recognise obvious recaptures.
    """
    side: Side = before["turn"]
    if not has_score(before) or not has_score(after):
        return _none("incomplete_analysis", "limited")

    board = _safe_board(before.get("fen"))
    move = _safe_move(board, after.get("move_uci")) if board else None
    if board is None or move is None:
        return _none("incomplete_analysis", "limited")

    legal = board.legal_moves.count()
    if legal == 1:
        return _none("forced")

    chance_before = side_win_chance(before, side)
    chance_after = side_win_chance(after, side)
    loss = max(0.0, chance_before - chance_after)
    played_best = before.get("best_move_uci") == after.get("move_uci")
    phase = phase_of(board, int(after.get("ply", 0)))
    best_san = before.get("best_move_san")
    line = [str(s) for s in (after.get("pv") or [])]
    deficit, line_ok = settled_deficit(board, move, line)

    # --- Errors ------------------------------------------------------------------
    if not played_best and loss >= DUBIOUS:
        kind: Annotation = (
            "blunder" if loss >= BLUNDER else "mistake" if loss >= MISTAKE else "dubious"
        )
        category = _category(
            before=before,
            after=after,
            board=board,
            move=move,
            side=side,
            deficit=deficit if line_ok else 0,
            chance_before=chance_before,
            chance_after=chance_after,
        )
        mate_after = mate_for(after, side)
        consequence = (
            f"it allows mate in {abs(mate_after)}"
            if mate_after is not None and mate_after < 0
            else f"winning chances fall from {_wc_text(chance_before)} to {_wc_text(chance_after)}"
        )
        preferred = f" Stockfish preferred {best_san}." if best_san else ""
        label = {"dubious": "Dubious", "mistake": "Mistake", "blunder": "Blunder"}[kind]
        return {
            **_none("loss"),
            "annotation": kind,
            "symbol": SYMBOLS[kind],
            "reason": "loss",
            "explanation": f"{label}: {consequence}.{preferred}",
            "category": category,
            "phase": phase,
        }

    # --- Positive claims need a trustworthy, complete engine picture ------------------
    trusted = all(
        position.get("terminal") is not None or int(position.get("depth") or 0) >= MIN_TRUSTED_DEPTH
        for position in (before, after)
    )
    has_alt = int(before.get("multipv") or 1) >= 2 and before.get("alt_move_uci") is not None
    evidence: Evidence = "full" if has_alt and trusted and line_ok else "limited"
    near_best = played_best or loss <= NEAR_BEST
    alt_chance = _alt_chance(before, side)
    alt_san = before.get("alt_move_san")
    gap = (chance_before - alt_chance) if alt_chance is not None else None
    sacrifice = (
        deficit
        if line_ok
        and deficit >= SACRIFICE_MIN_DEFICIT
        and is_voluntary_sacrifice(board, move, line)
        else None
    )
    practically_forced = legal < MIN_FREE_MOVES
    base = {**_none("no_claim", evidence), "phase": phase}

    if sacrifice is not None and chance_before >= BRILLIANT_MAX_WIN_BEFORE:
        # Already winning: giving material back is a choice, not a find.
        return {**base, "reason": "sacrifice_when_winning", "sacrifice": sacrifice}
    if sacrifice is not None and trusted and not practically_forced:
        gives = (
            f"{board.san(move)} gives up about {sacrifice} points of material along "
            "Stockfish's main line"
        )
        if (
            near_best
            and has_alt
            and gap is not None
            and gap >= BRILLIANT_MIN_GAP
            and chance_before < BRILLIANT_MAX_WIN_BEFORE
            and chance_after >= BRILLIANT_MIN_WIN_AFTER
        ):
            top = (
                "Stockfish's top choice"
                if played_best
                else "within a hair of Stockfish's top choice"
            )
            alternative = (
                f" The best alternative, {alt_san}, would leave you at {_wc_text(alt_chance or 0)}."
                if alt_san and alt_chance is not None
                else ""
            )
            return {
                **base,
                "annotation": "brilliant",
                "symbol": SYMBOLS["brilliant"],
                "reason": "sacrifice_unique",
                "explanation": (
                    f"Brilliant: {gives}, yet it is {top} and keeps your winning chances at "
                    f"{_wc_text(chance_after)}.{alternative}"
                ),
                "sacrifice": sacrifice,
                "alt_move_san": alt_san,
            }
        if loss <= INTERESTING_MAX_LOSS and chance_after >= INTERESTING_MIN_WIN_AFTER:
            if near_best and not has_alt:
                why, reason = (
                    "this analysis has only one engine line, so whether it is clearly the best "
                    "way to play it could not be confirmed",
                    "sacrifice_unconfirmed",
                )
            elif near_best and gap is not None and gap < BRILLIANT_MIN_GAP:
                why, reason = (
                    "other moves keep a similar evaluation, so it is not the only way",
                    "sacrifice_not_unique",
                )
            elif near_best:
                why, reason = (
                    "it leaves you a little worse on paper but with compensation",
                    "sacrifice_for_compensation",
                )
            else:
                why, reason = (
                    f"it costs about {loss:.0f} winning-chance points compared with "
                    f"{best_san or 'the engine choice'}, but gives real counterplay",
                    "sacrifice_playable",
                )
            return {
                **base,
                "annotation": "interesting",
                "symbol": SYMBOLS["interesting"],
                "reason": reason,
                "explanation": (
                    f"Interesting: {gives}. Stockfish keeps your chances at "
                    f"{_wc_text(chance_after)}; {why}."
                ),
                "sacrifice": sacrifice,
                "alt_move_san": alt_san,
            }

    if (
        played_best
        and has_alt
        and trusted
        and gap is not None
        and gap >= GOOD_MIN_GAP
        and not practically_forced
        and sacrifice is None
        and not _takes_last_mover(board, move, previous)
        and not _wins_a_piece_outright(board, move)
        and after.get("terminal") != "checkmate"
    ):
        return {
            **base,
            "annotation": "good",
            "symbol": SYMBOLS["good"],
            "reason": "unique_best",
            "explanation": (
                f"Good: this is practically the only move that works. "
                f"{alt_san or 'The next best move'} would drop your winning chances from "
                f"{_wc_text(chance_before)} to {_wc_text(alt_chance or 0)}."
            ),
            "alt_move_san": alt_san,
        }
    return base


def _takes_last_mover(
    board: chess.Board, move: chess.Move, previous: dict[str, Any] | None
) -> bool:
    """The move captures on the square the opponent's last move went to (an obvious recapture)."""
    if previous is None or not board.is_capture(move):
        return False
    last = previous.get("move_uci")
    return (
        isinstance(last, str) and len(last) >= 4 and move.to_square == chess.parse_square(last[2:4])
    )


def _wins_a_piece_outright(board: chess.Board, move: chess.Move) -> bool:
    """Capturing a minor piece or better is an obvious move, not a find."""
    victim = board.piece_at(move.to_square)
    return victim is not None and PIECE_VALUE.get(victim.piece_type, 0) >= 3
