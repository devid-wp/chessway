"""Building exercises: choosing a position, certifying its moves with Stockfish, storing it.

Where positions come from depends on the session mode and is never silently swapped:

- personalized / weakness: real mistakes from the user's own analysed games only. Without
  enough evidence the request fails with an explanation (409); nothing synthetic is offered.
- position: a position the user picked (a real game position, or a FEN they typed).
- general: a small curated set of basic positions, always labelled synthetic.

Every exercise carries Stockfish-certified accepted moves (`certify.py`). A real-game
exercise keeps its source game and the ply of the move in `game_id` / `ply`.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import chess
from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.core.rate_limit import RateLimiter
from app.modules.analysis.annotations import MIN_TRUSTED_DEPTH
from app.modules.analysis.engine import EngineUnavailableError, game_boards
from app.modules.analysis.insights import MIN_ANALYZED_GAMES, load_analysed_games
from app.modules.analysis.service import AnalysisManager, completed_analysis
from app.modules.games.service import get_game
from app.modules.trainer import service
from app.modules.trainer.certify import SEARCH_LINES, Certification, certify
from app.modules.trainer.general_positions import GENERAL_POSITIONS
from app.modules.trainer.models import (
    ExerciseSource,
    ExerciseStatus,
    SessionMode,
    SessionStatus,
    TrainerExercise,
    TrainerSession,
)
from app.modules.trainer.schemas import ExerciseRead, ExerciseRequest
from app.modules.trainer.weakness import MAX_GAMES, Moment, build_profile, collect

logger = logging.getLogger(__name__)

# Candidate positions tried per request before giving up (each may need an engine search).
MAX_TRIES = 5

Key = tuple[uuid.UUID, int]


def _conflict(code: str, message: str) -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, code, message)


# --- Stockfish certification ---------------------------------------------------------------


def stored_lines(before: dict[str, Any]) -> list[dict[str, Any]]:
    """The best move and runner-up from a stored analysis position (White-POV scores)."""
    lines: list[dict[str, Any]] = []
    depth = int(before.get("depth") or 0)
    if before.get("best_move_uci"):
        lines.append(
            {
                "move_uci": before["best_move_uci"],
                "move_san": before.get("best_move_san"),
                "cp": before.get("cp"),
                "mate": before.get("mate"),
                "pv": list(before.get("pv") or []),
                "depth": depth,
            }
        )
        if int(before.get("multipv") or 1) >= 2 and before.get("alt_move_uci"):
            lines.append(
                {
                    "move_uci": before["alt_move_uci"],
                    "move_san": before.get("alt_move_san"),
                    "cp": before.get("alt_cp"),
                    "mate": before.get("alt_mate"),
                    "pv": [],
                    "depth": depth,
                }
            )
    return lines


@dataclass(slots=True)
class Certifier:
    """Certifies positions live with Stockfish, falling back to stored analysis data.

    Once the engine has failed, it is not tried again for the rest of the request (a
    dead engine would otherwise cost one timeout per candidate).
    """

    manager: AnalysisManager
    limiter: RateLimiter
    user_id: uuid.UUID
    engine_failed: bool = False

    async def certify(
        self,
        board: chess.Board,
        *,
        stored: dict[str, Any] | None,
        played_uci: str | None,
        played_loss: float | None = None,
    ) -> tuple[Certification | None, bool]:
        """(certification, engine_complete). Live search first; `stored` is the fallback."""
        if not self.engine_failed:
            service.enforce_engine_limit(self.limiter, self.user_id)
            try:
                lines = await self.manager.candidates(
                    board, self.manager.clamp_depth(None), SEARCH_LINES
                )
            except EngineUnavailableError:
                self.engine_failed = True
            else:
                cert = certify(
                    board, lines, source="live", played_uci=played_uci, played_loss=played_loss
                )
                if cert is not None:
                    legal = board.legal_moves.count()
                    complete = cert.facts["depth"] >= MIN_TRUSTED_DEPTH and cert.facts[
                        "lines_searched"
                    ] >= min(2, legal)
                    return cert, complete
        if stored:
            cert = certify(
                board,
                stored_lines(stored),
                source="stored",
                played_uci=played_uci,
                played_loss=played_loss,
            )
            if cert is not None:
                return cert, False
        return None, False


def _usable(cert: Certification, played_uci: str | None) -> bool:
    """Not instructive if the engine now accepts the very move that was a mistake."""
    return played_uci is None or all(m["uci"] != played_uci for m in cert.accepted)


# --- History: avoid repeating solved exercises ------------------------------------------------


@dataclass(slots=True)
class Seen:
    times: int = 0
    solved: int = 0
    last_solved: datetime | None = None


async def _history(db: AsyncSession, user_id: uuid.UUID, source: ExerciseSource) -> dict[Any, Seen]:
    """Per position the user's earlier exercises, and the positions of the open session
    handled by the caller. Real positions are keyed by (game, ply), synthetic by FEN."""
    rows = await db.execute(
        select(TrainerExercise).where(
            TrainerExercise.user_id == user_id, TrainerExercise.source == source
        )
    )
    seen: dict[Any, Seen] = {}
    for ex in rows.scalars():
        key: Any = (ex.game_id, ex.ply) if source is ExerciseSource.GAME else ex.fen
        if source is ExerciseSource.GAME and ex.game_id is None:
            continue  # its game was deleted; the position can't recur
        entry = seen.setdefault(key, Seen())
        entry.times += 1
        if ex.status is ExerciseStatus.SOLVED:
            entry.solved += 1
            if ex.completed_at and (
                entry.last_solved is None or ex.completed_at > entry.last_solved
            ):
                entry.last_solved = ex.completed_at
    return seen


async def _in_session(db: AsyncSession, session: TrainerSession) -> set[Any]:
    rows = await db.execute(
        select(TrainerExercise.game_id, TrainerExercise.ply, TrainerExercise.fen).where(
            TrainerExercise.session_id == session.id, TrainerExercise.user_id == session.user_id
        )
    )
    return {(g, p) if g is not None else fen for g, p, fen in rows.all()}


def order_candidates(
    keys: list[Any], seen: dict[Any, Seen], *, revise: bool, tie: dict[Any, tuple[Any, ...]]
) -> list[Any]:
    """Selection order, deterministic for the same data.

    Normal: never-seen positions first, then positions seen but not solved (revealed,
    skipped, abandoned). Solved positions are not offered again. `revise=True` is the
    deliberate repeat: only solved positions, the longest-ago solved first.
    `tie` breaks ties inside a group (larger mistakes first, then newer games).
    """

    def entry(key: Any) -> Seen:
        return seen.get(key, Seen())

    if revise:

        def solved_at(key: Any) -> float:
            moment = entry(key).last_solved
            return moment.timestamp() if moment else 0.0

        pool = [k for k in keys if entry(k).solved > 0]
        return sorted(pool, key=lambda k: (solved_at(k), *tie[k]))
    pool = [k for k in keys if entry(k).solved == 0]
    return sorted(pool, key=lambda k: (entry(k).times > 0, entry(k).times, *tie[k]))


# --- Builders ------------------------------------------------------------------------------


async def build_exercise(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    request: ExerciseRequest,
    *,
    manager: AnalysisManager,
    limiter: RateLimiter,
) -> ExerciseRead:
    session = await service.get_owned_session(db, user_id, session_id)
    if session.status is not SessionStatus.ACTIVE:
        raise _conflict("session_closed", "This session has ended.")
    certifier = Certifier(manager, limiter, user_id)
    mode = session.mode
    new: service.NewExercise
    if mode is SessionMode.FREE:
        raise _conflict("session_has_no_exercises", "A free conversation has no exercises.")
    if mode in (SessionMode.PERSONALIZED, SessionMode.WEAKNESS):
        new = await _from_games(db, user_id, session, request, certifier)
    elif mode is SessionMode.GENERAL:
        new = await _from_general(db, user_id, session, request, certifier)
    else:
        new = await _from_position(db, user_id, request, certifier)
    return await service.add_exercise(db, user_id, session_id, new)


def _no_engine_error(certifier: Certifier) -> ApiError:
    return (
        service.engine_unavailable()
        if certifier.engine_failed
        else _conflict(
            "no_usable_positions", "No suitable position could be prepared. Try again later."
        )
    )


async def _from_games(
    db: AsyncSession,
    user_id: uuid.UUID,
    session: TrainerSession,
    request: ExerciseRequest,
    certifier: Certifier,
) -> service.NewExercise:
    total, analysed = await load_analysed_games(db, user_id, MAX_GAMES)
    if len(analysed) < MIN_ANALYZED_GAMES:
        missing = MIN_ANALYZED_GAMES - len(analysed)
        raise _conflict(
            "insufficient_evidence",
            f"Personal training needs at least {MIN_ANALYZED_GAMES} analysed games; you have "
            f"{len(analysed)} (of {total} imported). Analyse {missing} more, or choose the "
            "general exercises.",
        )
    moments, stats = collect(analysed)
    profile = build_profile(moments, stats, total_games=total)
    if session.mode is SessionMode.WEAKNESS:
        topic = session.topic
        assert topic is not None  # enforced when the session is created
    else:
        if profile.focus is None:
            raise _conflict(
                "no_recurring_weakness",
                "I don't see a recurring pattern in your games yet, so I won't invent one. "
                "Pick a topic to practise, or analyse more games.",
            )
        topic = profile.focus
    matching = {(m.game_id, m.ply): m for m in moments if topic in m.topics}
    if not matching:
        raise _conflict(
            "no_positions_for_topic",
            "None of your analysed games has a position for this topic yet.",
        )
    seen = await _history(db, user_id, ExerciseSource.GAME)
    excluded = await _in_session(db, session)
    keys = [k for k in matching if k not in excluded]
    tie = {
        k: (-m.win_chance_loss, -m.ended_at.timestamp(), str(k[0]), k[1])
        for k, m in matching.items()
    }
    ordered = order_candidates(keys, seen, revise=request.revise, tie=tie)
    if not ordered:
        if request.revise:
            raise _conflict("nothing_to_revise", "You haven't solved any of these yet.")
        raise _conflict(
            "all_practiced",
            "You've solved every position I have for this topic. Ask for revision to repeat "
            "some, or analyse more games for fresh ones.",
        )
    for key in ordered[:MAX_TRIES]:
        moment = matching[key]
        built = await _certify_moment(moment, topic, certifier)
        if built is not None:
            return built
    raise _no_engine_error(certifier)


async def _certify_moment(
    moment: Moment, topic: str, certifier: Certifier
) -> service.NewExercise | None:
    board = chess.Board(moment.fen_before)
    side: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"
    if side != moment.user_color:
        return None
    cert, complete = await certifier.certify(
        board,
        stored=moment.before,
        played_uci=moment.uci,
        played_loss=moment.win_chance_loss,
    )
    if cert is None or not _usable(cert, moment.uci):
        return None
    return service.NewExercise(
        topic=topic,
        source=ExerciseSource.GAME,
        fen=moment.fen_before,
        user_color=side,
        game_id=moment.game_id,
        ply=moment.ply,
        played_move_uci=moment.uci,
        played_move_san=moment.san,
        best_move_uci=cert.best_uci,
        best_move_san=cert.best_san,
        accepted_moves=cert.accepted,
        engine=cert.facts,
        engine_complete=complete,
    )


async def _from_general(
    db: AsyncSession,
    user_id: uuid.UUID,
    session: TrainerSession,
    request: ExerciseRequest,
    certifier: Certifier,
) -> service.NewExercise:
    seen = await _history(db, user_id, ExerciseSource.SYNTHETIC)
    excluded = await _in_session(db, session)
    by_fen = {p.fen: p for p in GENERAL_POSITIONS}
    keys = [fen for fen in by_fen if fen not in excluded]
    tie = {fen: (i,) for i, fen in enumerate(by_fen)}
    ordered = order_candidates(keys, seen, revise=request.revise, tie=tie)
    if not ordered:
        code = "nothing_to_revise" if request.revise else "all_practiced"
        raise _conflict(code, "You've worked through all the warm-up positions for now.")
    for fen in ordered[:MAX_TRIES]:
        built = await _certify_synthetic(fen, "general_practice", certifier)
        if built is not None:
            return built
    raise _no_engine_error(certifier)


async def _certify_synthetic(
    fen: str, topic: str, certifier: Certifier
) -> service.NewExercise | None:
    board = chess.Board(fen)
    cert, complete = await certifier.certify(board, stored=None, played_uci=None)
    if cert is None:
        return None
    side: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"
    return service.NewExercise(
        topic=topic,
        source=ExerciseSource.SYNTHETIC,
        fen=fen,
        user_color=side,
        best_move_uci=cert.best_uci,
        best_move_san=cert.best_san,
        accepted_moves=cert.accepted,
        engine=cert.facts,
        engine_complete=complete,
    )


async def _from_position(
    db: AsyncSession, user_id: uuid.UUID, request: ExerciseRequest, certifier: Certifier
) -> service.NewExercise:
    if request.game_id is not None and request.ply is not None:
        return await _from_game_position(db, user_id, request.game_id, request.ply, certifier)
    if request.fen:
        try:
            board = chess.Board(request.fen)
        except ValueError:
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_position", "Invalid position."
            ) from None
        if not board.is_valid() or not any(board.legal_moves):
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "invalid_position",
                "That position is illegal or the game is already over.",
            )
        built = await _certify_synthetic(board.fen(), "position_practice", certifier)
        if built is None:
            raise _no_engine_error(certifier)
        return built
    raise ApiError(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "position_required",
        "Choose a position: a game and move, or a FEN.",
    )


async def _from_game_position(
    db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID, ply: int, certifier: Certifier
) -> service.NewExercise:
    game = await get_game(db, user_id, game_id)
    if game is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "game_not_found", "Game not found.")
    try:
        boards = game_boards(game.pgn)
    except ValueError:
        raise _conflict("game_unreadable", "That game's moves couldn't be read.") from None
    if not 1 <= ply < len(boards):
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_position",
            "That move isn't in the game.",
        )
    board, _, _ = boards[ply - 1]
    _, move, san = boards[ply]
    assert move is not None
    stored = None
    analysis = await completed_analysis(db, game.id)
    if analysis and analysis.positions and len(analysis.positions) > ply:
        stored = analysis.positions[ply - 1]
    cert, complete = await certifier.certify(board, stored=stored, played_uci=move.uci())
    if cert is None:
        raise _no_engine_error(certifier)
    side: Literal["white", "black"] = "white" if board.turn == chess.WHITE else "black"
    return service.NewExercise(
        topic="position_practice",
        source=ExerciseSource.GAME,
        fen=board.fen(),
        user_color=side,
        game_id=game.id,
        ply=ply,
        played_move_uci=move.uci(),
        played_move_san=san,
        best_move_uci=cert.best_uci,
        best_move_san=cert.best_san,
        accepted_moves=cert.accepted,
        engine=cert.facts,
        engine_complete=complete,
    )
