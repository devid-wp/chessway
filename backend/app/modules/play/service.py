"""Game lifecycle: create, read, resign, claim a draw. Always scoped to the owner."""

from __future__ import annotations

import random
import uuid
from typing import Any

import chess
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import ApiError
from app.db.types import utcnow
from app.modules.analysis.evaluation import white_win_chance
from app.modules.play import rules
from app.modules.play import strength as st
from app.modules.play.models import (
    START_FEN,
    PlayColor,
    PlayGame,
    PlayResult,
    PlayStatus,
    Termination,
)
from app.modules.play.schemas import (
    EvaluationRead,
    GameCreate,
    GameRead,
    GameSummary,
    MoveRead,
    StrengthRead,
)

HTTP_404, HTTP_409 = 404, 409
LIST_LIMIT = 50


def not_found() -> ApiError:
    # Also returned for other users' games: no existence leak.
    return ApiError(HTTP_404, "play_game_not_found", "Game not found.")


def resolve_strength(payload: GameCreate) -> st.Strength:
    if payload.uci_elo is not None:
        return st.custom_elo(payload.uci_elo)
    if payload.skill_level is not None:
        return st.custom_skill(payload.skill_level)
    return st.PRESETS[payload.preset or st.DEFAULT_PRESET]


async def create_game(db: AsyncSession, user_id: uuid.UUID, payload: GameCreate) -> PlayGame:
    if await active_game(db, user_id) is not None:
        raise _active_exists()
    color = payload.color if payload.color != "random" else random.choice(["white", "black"])
    strength = resolve_strength(payload)
    game = PlayGame(
        user_id=user_id,
        status=PlayStatus.ACTIVE,
        player_color=PlayColor(color),
        strength_label=strength.label,
        skill_level=strength.skill_level,
        uci_elo=strength.uci_elo,
        move_time_ms=strength.move_time_ms,
        start_fen=START_FEN,
        fen=START_FEN,
        moves=[],
        ply_count=0,
        positions=[],
        classifications=[],
        engine_responses=[],
    )
    db.add(game)
    try:
        await db.commit()
    except IntegrityError:  # a concurrent request won the one-active-game index
        await db.rollback()
        raise _active_exists() from None
    return game


def _active_exists() -> ApiError:
    return ApiError(
        HTTP_409,
        "active_game_exists",
        "You already have a game in progress. Resume or resign it first.",
    )


async def active_game(db: AsyncSession, user_id: uuid.UUID) -> PlayGame | None:
    return await db.scalar(
        select(PlayGame).where(PlayGame.user_id == user_id, PlayGame.status == PlayStatus.ACTIVE)
    )


async def get_game(db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID) -> PlayGame:
    game = await db.scalar(
        select(PlayGame).where(PlayGame.id == game_id, PlayGame.user_id == user_id)
    )
    if game is None:
        raise not_found()
    return game


async def list_games(db: AsyncSession, user_id: uuid.UUID) -> list[PlayGame]:
    rows = await db.scalars(
        select(PlayGame)
        .where(PlayGame.user_id == user_id)
        .order_by(PlayGame.updated_at.desc())
        .limit(LIST_LIMIT)
    )
    return list(rows)


def require_active(game: PlayGame) -> None:
    if game.status is not PlayStatus.ACTIVE:
        raise ApiError(HTTP_409, "game_finished", "This game is already finished.")


def board_of(game: PlayGame) -> chess.Board:
    """The game's board, rebuilt from the stored moves (never from a client value)."""
    try:
        return rules.replay(game.start_fen, game.moves)
    except ValueError:
        raise ApiError(500, "play_game_corrupt", "This game's stored moves are invalid.") from None


def player_name(game: PlayGame, white: bool) -> str:
    engine = f"Stockfish ({game.strength_label})"
    return "You" if (game.player_color is PlayColor.WHITE) == white else engine


def finish(game: PlayGame, result: PlayResult, termination: Termination) -> None:
    game.status = PlayStatus.COMPLETED
    game.result = result
    game.termination = termination
    game.completed_at = game.updated_at = utcnow()
    game.pgn = rules.build_pgn(
        game.start_fen,
        game.moves,
        white=player_name(game, True),
        black=player_name(game, False),
        result=result,
        created_at=game.created_at,
    )


def record_move(game: PlayGame, board: chess.Board, move: chess.Move, by: str) -> None:
    """Append a legal move to the history and end the game if the rules say so.

    Mutates `game` only; the caller commits. `board` is advanced too.
    """
    entry = rules.move_entry(board, move, by)
    board.push(move)
    game.moves = [*game.moves, entry]
    game.ply_count = len(game.moves)
    game.fen = board.fen()
    game.updated_at = utcnow()
    ended = rules.automatic_end(board)
    if ended is not None:
        finish(game, *ended)


async def commit(db: AsyncSession, game: PlayGame) -> None:
    try:
        await db.commit()
    except StaleDataError:
        await db.rollback()
        raise ApiError(
            HTTP_409, "game_changed", "The game changed in the meantime. Reload it."
        ) from None


async def resign(db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID) -> PlayGame:
    game = await get_game(db, user_id, game_id)
    require_active(game)
    user_white = game.player_color is PlayColor.WHITE
    finish(
        game, PlayResult.BLACK_WIN if user_white else PlayResult.WHITE_WIN, Termination.RESIGNATION
    )
    await commit(db, game)
    return game


async def claim_draw(db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID) -> PlayGame:
    """Declare a draw the rules allow (threefold repetition, fifty-move rule)."""
    game = await get_game(db, user_id, game_id)
    require_active(game)
    reason = rules.claimable_draw(board_of(game))
    if reason is None:
        raise ApiError(HTTP_409, "draw_not_claimable", "A draw cannot be claimed in this position.")
    finish(game, PlayResult.DRAW, reason)
    await commit(db, game)
    return game


def to_read(game: PlayGame) -> GameRead:
    board = board_of(game)
    active = game.status is PlayStatus.ACTIVE
    turn = rules.COLORS[board.turn]
    claim = rules.claimable_draw(board) if active else None
    strength: dict[str, Any] = {
        "label": game.strength_label,
        "skill_level": game.skill_level,
        "uci_elo": game.uci_elo,
        "note": _strength_note(game),
    }
    return GameRead(
        id=game.id,
        status=game.status.value,
        player_color=game.player_color.value,
        strength=StrengthRead(**strength),
        engine_name=game.engine_name,
        fen=game.fen,
        turn=turn.value,
        ply_count=game.ply_count,
        moves=moves_read(game),
        evaluation=evaluation_read(game),
        engine_to_move=active and turn is not game.player_color,
        in_check=board.is_check(),
        user_to_move=active and turn is game.player_color,
        claimable_draw=claim.value if claim else None,
        result=game.result.value if game.result else None,
        termination=game.termination.value if game.termination else None,
        pgn=game.pgn,
        created_at=game.created_at,
        updated_at=game.updated_at,
        completed_at=game.completed_at,
    )


def moves_read(game: PlayGame) -> list[MoveRead]:
    verdicts = {c["ply"]: c for c in game.classifications}
    moves = []
    for entry in game.moves:
        verdict = verdicts.get(entry["ply"], {})
        moves.append(
            MoveRead(
                **entry,
                classification=verdict.get("classification"),
                annotation=verdict.get("annotation"),
                symbol=verdict.get("symbol"),
                win_chance_loss=verdict.get("win_chance_loss"),
            )
        )
    return moves


def evaluation_read(game: PlayGame) -> EvaluationRead | None:
    if not game.positions:
        return None
    last = game.positions[-1]
    return EvaluationRead(
        ply=last["ply"],
        cp=last.get("cp"),
        mate=last.get("mate"),
        white_win_chance=round(white_win_chance(last), 1),
        depth=int(last.get("depth") or 0),
    )


def _strength_note(game: PlayGame) -> str:
    if game.uci_elo is not None:
        return (
            f"Stockfish is limited with UCI_Elo {game.uci_elo}. This is an approximate "
            "calibration, not a guaranteed rating."
        )
    if game.skill_level < st.SKILL_MAX:
        return f"Stockfish Skill Level {game.skill_level} of 20. Not tied to a human rating."
    return "Stockfish at full strength."


def to_summary(game: PlayGame) -> GameSummary:
    return GameSummary(
        id=game.id,
        status=game.status.value,
        player_color=game.player_color.value,
        strength_label=game.strength_label,
        ply_count=game.ply_count,
        result=game.result.value if game.result else None,
        termination=game.termination.value if game.termination else None,
        created_at=game.created_at,
        updated_at=game.updated_at,
    )
