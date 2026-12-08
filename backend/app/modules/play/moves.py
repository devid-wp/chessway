"""Playing a game: the user's move, the opponent's reply and draw offers.

The server rebuilds the board from its own stored moves, validates the move, runs Stockfish
and stores only what Stockfish returned. The client sends a move and nothing else.
"""

from __future__ import annotations

import uuid

import chess
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.core.rate_limit import PLAY_ENGINE_PER_USER, RateLimiter
from app.modules.analysis.engine import EngineUnavailableError
from app.modules.analysis.evaluation import side_win_chance
from app.modules.analysis.service import AnalysisManager
from app.modules.play import rules, service, turns
from app.modules.play.locks import game_turn
from app.modules.play.models import PlayColor, PlayGame, PlayResult, Termination
from app.modules.play.schemas import (
    DrawOfferResult,
    MoveFeedback,
    MoveRead,
    MoveResult,
    ProblemRead,
)

# The engine accepts a draw when its own winning chance (percent) is at most this.
DRAW_ACCEPT_MAX_CHANCE = 40.0


def _enforce_limit(limiter: RateLimiter, user_id: uuid.UUID) -> None:
    key = str(user_id)
    wait = limiter.retry_after(PLAY_ENGINE_PER_USER, key)
    if wait is not None:
        raise ApiError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "play_rate_limited",
            "You're moving very quickly. Take a breath and try again.",
            headers={"Retry-After": str(wait)},
        )
    limiter.hit(PLAY_ENGINE_PER_USER, key)


def _engine_unavailable() -> ApiError:
    return ApiError(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "engine_unavailable",
        "Stockfish is not available right now. Nothing was changed: try again.",
    )


def _depth(manager: AnalysisManager) -> int:
    return manager.clamp_depth(manager.settings.play_analysis_depth)


async def _turn(
    manager: AnalysisManager, game: PlayGame, user_move: chess.Move | None
) -> turns.TurnOutcome:
    depth = _depth(manager)
    try:
        return await manager.run_on_engine(lambda a: turns.run_turn(a, game, user_move, depth))
    except EngineUnavailableError:
        raise _engine_unavailable() from None


def _apply(game: PlayGame, out: turns.TurnOutcome) -> None:
    """Record the outcome on `game` (the caller commits)."""
    board = service.board_of(game)
    if out.user_move is not None:
        service.record_move(game, board, out.user_move, "user")
    if out.reply is not None and out.reply_info is not None:
        ply = game.ply_count + 1
        service.record_move(game, board, out.reply, "engine")
        game.engine_responses = [
            *game.engine_responses,
            {
                "ply": ply,
                **out.reply_info,
                "skill_level": game.skill_level,
                "uci_elo": game.uci_elo,
                "move_time_ms": game.move_time_ms,
            },
        ]
    game.positions = out.positions
    game.classifications = [*game.classifications, *out.classifications]
    game.engine_name = out.engine_name


def _feedback(game: PlayGame, ply: int) -> MoveFeedback | None:
    verdict = next((c for c in game.classifications if c["ply"] == ply), None)
    if verdict is None:
        return None
    entry = next(m for m in game.moves if m["ply"] == ply)
    return MoveFeedback(
        **entry,
        classification=verdict["classification"],
        annotation=verdict.get("annotation"),
        symbol=verdict.get("symbol"),
        win_chance_loss=verdict["win_chance_loss"],
        win_chance_before=verdict["win_chance_before"],
        win_chance_after=verdict["win_chance_after"],
        best_move_san=verdict.get("best_move_san"),
        best_move_uci=verdict.get("best_move_uci"),
        explanation=verdict.get("explanation"),
        reason=verdict.get("reason"),
        evidence=verdict.get("evidence"),
    )


def _result(game: PlayGame, user_ply: int | None, out: turns.TurnOutcome) -> MoveResult:
    reply_ply = game.ply_count if out.reply is not None else None
    moves: list[MoveRead] = service.moves_read(game)
    return MoveResult(
        game=service.to_read(game),
        user_move=_feedback(game, user_ply) if user_ply else None,
        engine_move=next((m for m in moves if m.ply == reply_ply), None) if reply_ply else None,
        engine_error=(
            ProblemRead(code="engine_reply_failed", message=out.engine_error)
            if out.engine_error
            else None
        ),
    )


async def play_user_move(
    db: AsyncSession,
    manager: AnalysisManager,
    limiter: RateLimiter,
    user_id: uuid.UUID,
    game_id: uuid.UUID,
    uci: str,
) -> MoveResult:
    async with game_turn(game_id):
        game = await service.get_game(db, user_id, game_id)
        service.require_active(game)
        board = service.board_of(game)
        if rules.COLORS[board.turn] is not game.player_color:
            raise ApiError(status.HTTP_409_CONFLICT, "not_your_turn", "It is not your turn.")
        try:
            move = rules.parse_move(board, uci)
        except rules.IllegalMoveError as exc:
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "illegal_move", str(exc)
            ) from None
        _enforce_limit(limiter, user_id)
        user_ply = game.ply_count + 1
        out = await _turn(manager, game, move)
        _apply(game, out)
        await service.commit(db, game)
        return _result(game, user_ply, out)


async def play_engine_move(
    db: AsyncSession,
    manager: AnalysisManager,
    limiter: RateLimiter,
    user_id: uuid.UUID,
    game_id: uuid.UUID,
) -> MoveResult:
    """The opponent's move when it is the opponent's turn (a Black game's start, or a retry)."""
    async with game_turn(game_id):
        game = await service.get_game(db, user_id, game_id)
        service.require_active(game)
        if rules.COLORS[service.board_of(game).turn] is game.player_color:
            raise ApiError(
                status.HTTP_409_CONFLICT, "not_engine_turn", "It is your turn, not the opponent's."
            )
        _enforce_limit(limiter, user_id)
        out = await _turn(manager, game, None)
        if out.reply is None:
            # Nothing was changed except possibly missing evaluations: tell the client.
            raise _engine_unavailable()
        _apply(game, out)
        await service.commit(db, game)
        return _result(game, None, out)


async def offer_draw(
    db: AsyncSession,
    manager: AnalysisManager,
    limiter: RateLimiter,
    user_id: uuid.UUID,
    game_id: uuid.UUID,
) -> DrawOfferResult:
    """The opponent accepts only when Stockfish judges the position no better for it than
    `DRAW_ACCEPT_MAX_CHANCE`; the decision uses the server's own evaluation."""
    async with game_turn(game_id):
        game = await service.get_game(db, user_id, game_id)
        service.require_active(game)
        board = service.board_of(game)
        if rules.COLORS[board.turn] is not game.player_color:
            raise ApiError(status.HTTP_409_CONFLICT, "not_your_turn", "Offer a draw on your move.")
        _enforce_limit(limiter, user_id)
        depth = _depth(manager)
        try:
            out = await manager.run_on_engine(lambda a: turns.ensure_evaluated(a, game, depth))
        except EngineUnavailableError:
            raise _engine_unavailable() from None
        game.positions = out.positions
        game.classifications = [*game.classifications, *out.classifications]
        game.engine_name = out.engine_name
        engine_color = "black" if game.player_color is PlayColor.WHITE else "white"
        chance = side_win_chance(out.positions[-1], engine_color)  # type: ignore[arg-type]
        accepted = chance <= DRAW_ACCEPT_MAX_CHANCE
        if accepted:
            service.finish(game, PlayResult.DRAW, Termination.DRAW_AGREED)
        await service.commit(db, game)
        message = (
            "Draw agreed."
            if accepted
            else "The opponent declines: it thinks it has the better chances."
        )
        return DrawOfferResult(accepted=accepted, message=message, game=service.to_read(game))
