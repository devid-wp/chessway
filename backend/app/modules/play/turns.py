"""One engine turn of a game: objective analysis of the moves plus the opponent's reply.

Everything runs on a single short-lived Stockfish process (`AnalysisManager.run_on_engine`),
so a turn pays process start-up once. Nothing here touches the database: the caller applies
the outcome and commits it. Scores always come from the server's own search, never from the
client. If the analysis fails nothing is returned (the caller changes nothing); if only the
opponent's reply fails, the analysed user move is still reported with `engine_error` set.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import chess

from app.modules.analysis.engine import PositionAnalyzer
from app.modules.analysis.evaluation import classify_moves
from app.modules.play import rules
from app.modules.play.models import PlayGame

logger = logging.getLogger(__name__)

ENGINE_REPLY_FAILED = "The opponent could not make its move. Try again."


@dataclass
class TurnOutcome:
    engine_name: str
    positions: list[dict[str, Any]]  # the game's full stored list, now extended
    classifications: list[dict[str, Any]] = field(default_factory=list)  # new entries only
    user_move: chess.Move | None = None
    reply: chess.Move | None = None
    reply_info: dict[str, Any] | None = None  # as returned by `PositionAnalyzer.play`
    engine_error: str | None = None


def position_record(
    board: chess.Board, move: chess.Move | None, san: str | None, evaluation: dict[str, Any]
) -> dict[str, Any]:
    """A stored position in the shape of `GameAnalysis.positions` (see `analyse_pgn`)."""
    return {
        "ply": len(board.move_stack),
        "fen": board.fen(),
        "turn": rules.COLORS[board.turn].value,
        "move_uci": move.uci() if move else None,
        "move_san": san,
        **evaluation,
    }


async def _append(
    analyzer: PositionAnalyzer,
    out: TurnOutcome,
    board: chess.Board,
    move: chess.Move | None,
    san: str | None,
    depth: int,
) -> dict[str, Any]:
    """Evaluate `board` (already past `move`) and store it; classify the move that led to it."""
    record = position_record(board, move, san, await analyzer.evaluate(board, depth))
    out.positions.append(record)
    if move is not None and len(out.positions) >= 2:
        window = out.positions[-3:]
        out.classifications.append(classify_moves(window)[-1])
    return record


async def backfill(
    analyzer: PositionAnalyzer, game: PlayGame, out: TurnOutcome, depth: int
) -> chess.Board:
    """Make sure every position up to the current one is evaluated; returns the current board.

    Normally only the very first position (or the one a failed turn left behind) is missing.
    Moves analysed this way are classified too, so no ply is ever skipped.
    """
    board = chess.Board(game.start_fen)
    stored = len(out.positions)
    if stored == 0:
        await _append(analyzer, out, board, None, None, depth)
    for entry in game.moves:
        move = chess.Move.from_uci(entry["uci"])
        san = board.san(move)
        board.push(move)
        if len(board.move_stack) >= stored:
            await _append(analyzer, out, board, move, san, depth)
    return board


async def _reply(
    analyzer: PositionAnalyzer, game: PlayGame, out: TurnOutcome, board: chess.Board, depth: int
) -> None:
    """The opponent's move and the evaluation of the position it creates."""
    try:
        info = await analyzer.play(
            board,
            skill_level=game.skill_level,
            uci_elo=game.uci_elo,
            move_time_ms=game.move_time_ms,
        )
        move = rules.parse_move(board, info["move_uci"])
    except Exception as exc:
        logger.warning("Opponent move failed (%s)", type(exc).__name__)
        out.engine_error = ENGINE_REPLY_FAILED
        return
    out.reply, out.reply_info = move, info
    san = board.san(move)
    board.push(move)
    try:
        await _append(analyzer, out, board, move, san, depth)
    except Exception as exc:  # the move stands; its evaluation is filled in on the next turn
        logger.warning("Evaluation after the opponent's move failed (%s)", type(exc).__name__)


async def run_turn(
    analyzer: PositionAnalyzer,
    game: PlayGame,
    user_move: chess.Move | None,
    depth: int,
) -> TurnOutcome:
    """Analyse the user's move (if any) and let the opponent answer (unless the game ended)."""
    out = TurnOutcome(engine_name=analyzer.name, positions=list(game.positions))
    board = await backfill(analyzer, game, out, depth)
    if user_move is not None:
        san = board.san(user_move)
        out.user_move = user_move
        board.push(user_move)
        await _append(analyzer, out, board, user_move, san, depth)
    if rules.automatic_end(board) is None:
        await _reply(analyzer, game, out, board, depth)
    return out


async def ensure_evaluated(analyzer: PositionAnalyzer, game: PlayGame, depth: int) -> TurnOutcome:
    """Only fill in missing evaluations (used before judging a draw offer)."""
    out = TurnOutcome(engine_name=analyzer.name, positions=list(game.positions))
    await backfill(analyzer, game, out, depth)
    return out
