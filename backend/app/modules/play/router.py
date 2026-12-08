"""Play & Learn endpoints. Every route is scoped to the signed-in user."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.play import service
from app.modules.play.schemas import GameCreate, GameRead, GameSummary

router = APIRouter(prefix="/play", tags=["play"])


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
