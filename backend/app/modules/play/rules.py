"""Pure game rules over python-chess: replay, legality and termination.

The one chess rules engine in the project is python-chess; nothing here re-implements a rule.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import chess
import chess.pgn

from app.modules.play.models import PlayColor, PlayResult, Termination

COLORS = {chess.WHITE: PlayColor.WHITE, chess.BLACK: PlayColor.BLACK}


class IllegalMoveError(ValueError):
    """The move is malformed or not legal in the position."""


def replay(start_fen: str, moves: Sequence[dict[str, Any]]) -> chess.Board:
    """The board after `moves`, with its move stack (so repetitions are known).

    Raises ValueError if the stored history is not a legal game: it is never trusted blindly.
    """
    board = chess.Board(start_fen)
    for entry in moves:
        move = chess.Move.from_uci(entry["uci"])
        if move not in board.legal_moves:
            raise ValueError(f"Stored move {entry['uci']} is illegal at ply {entry.get('ply')}.")
        board.push(move)
    return board


def parse_move(board: chess.Board, uci: str) -> chess.Move:
    """A legal move from UCI text. Promotions must name the piece (`e7e8q`)."""
    try:
        move = chess.Move.from_uci(uci.strip().lower())
    except (ValueError, chess.InvalidMoveError) as exc:
        raise IllegalMoveError("That is not a valid move.") from exc
    if move not in board.legal_moves:
        raise IllegalMoveError("That move is not legal in this position.")
    return move


def move_entry(board: chess.Board, move: chess.Move, by: str) -> dict[str, Any]:
    """History entry for `move`, to be recorded BEFORE it is pushed on `board`."""
    return {
        "ply": board.ply() + 1,
        "uci": move.uci(),
        "san": board.san(move),
        "color": COLORS[board.turn].value,
        "by": by,
    }


def automatic_end(board: chess.Board) -> tuple[PlayResult, Termination] | None:
    """Endings that need nobody's claim (FIDE: mate, stalemate, dead position, 5-fold, 75-move)."""
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        return None
    termination = {
        chess.Termination.CHECKMATE: Termination.CHECKMATE,
        chess.Termination.STALEMATE: Termination.STALEMATE,
        chess.Termination.INSUFFICIENT_MATERIAL: Termination.INSUFFICIENT_MATERIAL,
        chess.Termination.FIVEFOLD_REPETITION: Termination.FIVEFOLD_REPETITION,
        chess.Termination.SEVENTYFIVE_MOVES: Termination.SEVENTYFIVE_MOVES,
    }[outcome.termination]
    if outcome.winner is None:
        return PlayResult.DRAW, termination
    return (PlayResult.WHITE_WIN if outcome.winner else PlayResult.BLACK_WIN), termination


def claimable_draw(board: chess.Board) -> Termination | None:
    """The draw the side to move may claim right now, if any."""
    if board.can_claim_threefold_repetition():
        return Termination.THREEFOLD_REPETITION
    if board.can_claim_fifty_moves():
        return Termination.FIFTY_MOVES
    return None


def build_pgn(
    start_fen: str,
    moves: Sequence[dict[str, Any]],
    *,
    white: str,
    black: str,
    result: PlayResult | None,
    created_at: datetime,
) -> str:
    game = chess.pgn.Game()
    game.headers["Event"] = "Chessway game"
    game.headers["Site"] = "Chessway"
    game.headers["Date"] = created_at.astimezone(UTC).strftime("%Y.%m.%d")
    game.headers["White"] = white
    game.headers["Black"] = black
    game.headers["Result"] = result.value if result else "*"
    if start_fen != chess.STARTING_FEN:
        game.headers["FEN"] = start_fen
        game.headers["SetUp"] = "1"
    node: chess.pgn.GameNode = game
    for entry in moves:
        node = node.add_main_variation(chess.Move.from_uci(entry["uci"]))
    return str(game)
