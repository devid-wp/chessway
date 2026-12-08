"""Play & Learn endpoints. Every route is scoped to the signed-in user."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status

from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.modules.analysis.service import AnalysisManager, get_analysis_manager
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.play import moves, service
from app.modules.play.schemas import (
    DrawOfferResult,
    GameCreate,
    GameRead,
    GameSummary,
    MoveResult,
    MoveSubmit,
)

router = APIRouter(prefix="/play", tags=["play"])

Manager = Annotated[AnalysisManager, Depends(get_analysis_manager)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
ENGINE_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_409_CONFLICT: {"description": "Not your turn, game finished or busy"},
    status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Too many engine requests"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Stockfish unavailable; nothing changed"},
}


@router.post(
    "/games",
    response_model=GameRead,
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_409_CONFLICT: {"description": "A game is already in progress"}},
)
async def create_game(
    payload: GameCreate, db: DbSession, session: CsrfProtectedSession
) -> GameRead:
    return service.to_read(await service.create_game(db, session.user.id, payload))


@router.get("/games", response_model=list[GameSummary])
async def list_games(db: DbSession, user: CurrentUser) -> list[GameSummary]:
    return [service.to_summary(g) for g in await service.list_games(db, user.id)]


@router.get("/games/active", response_model=GameRead | None)
async def active_game(db: DbSession, user: CurrentUser) -> GameRead | None:
    """The unfinished game to resume, or null."""
    game = await service.active_game(db, user.id)
    return service.to_read(game) if game else None


@router.get("/games/{game_id}", response_model=GameRead)
async def read_game(game_id: uuid.UUID, db: DbSession, user: CurrentUser) -> GameRead:
    return service.to_read(await service.get_game(db, user.id, game_id))


@router.post("/games/{game_id}/resign", response_model=GameRead)
async def resign(game_id: uuid.UUID, db: DbSession, session: CsrfProtectedSession) -> GameRead:
    return service.to_read(await service.resign(db, session.user.id, game_id))


@router.post("/games/{game_id}/claim-draw", response_model=GameRead)
async def claim_draw(game_id: uuid.UUID, db: DbSession, session: CsrfProtectedSession) -> GameRead:
    """Claim a draw the rules allow (threefold repetition or the fifty-move rule)."""
    return service.to_read(await service.claim_draw(db, session.user.id, game_id))


@router.post(
    "/games/{game_id}/moves",
    response_model=MoveResult,
    responses={
        **ENGINE_RESPONSES,
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Illegal move"},
    },
)
async def play_move(
    game_id: uuid.UUID,
    payload: MoveSubmit,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
    limiter: Limiter,
) -> MoveResult:
    """Play a move (UCI, e.g. `e2e4`, `e7e8q`). Returns Stockfish's verdict on it and reply."""
    return await moves.play_user_move(db, manager, limiter, session.user.id, game_id, payload.uci)


@router.post("/games/{game_id}/engine-move", response_model=MoveResult, responses=ENGINE_RESPONSES)
async def engine_move(
    game_id: uuid.UUID,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
    limiter: Limiter,
) -> MoveResult:
    """Let the opponent move: the first move of a Black game, or a retry after an error."""
    return await moves.play_engine_move(db, manager, limiter, session.user.id, game_id)


@router.post(
    "/games/{game_id}/offer-draw", response_model=DrawOfferResult, responses=ENGINE_RESPONSES
)
async def offer_draw(
    game_id: uuid.UUID,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
    limiter: Limiter,
) -> DrawOfferResult:
    """Offer a draw. The opponent accepts only if Stockfish finds its position no better."""
    return await moves.offer_draw(db, manager, limiter, session.user.id, game_id)
