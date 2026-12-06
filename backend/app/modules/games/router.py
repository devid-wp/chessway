"""The signed-in user's imported games ("My Games")."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.core.errors import ApiError
from app.modules.auth.dependencies import CurrentUser, DbSession
from app.modules.games.models import GameOutcome, ImportedGame
from app.modules.games.schemas import GameDetail, GamePage, GameSummary, TimeClassFilter
from app.modules.games.service import MAX_SEARCH_LENGTH, get_game, list_games

router = APIRouter(prefix="/games", tags=["games"])


@router.get("", response_model=GamePage)
async def my_games(
    db: DbSession,
    user: CurrentUser,
    result: GameOutcome | None = None,
    time_class: TimeClassFilter | None = None,
    q: Annotated[str | None, Query(max_length=MAX_SEARCH_LENGTH)] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> GamePage:
    """Newest first. `q` matches the opponent, the opening name or an exact ECO code."""
    games, total = await list_games(
        db,
        user.id,
        result=result,
        time_class=time_class.value if time_class else None,
        query=q,
        page=page,
        page_size=page_size,
    )
    return GamePage(
        items=[GameSummary.model_validate(game) for game in games],
        total=total,
        page=page,
        page_size=page_size,
    )


async def require_game(db: DbSession, user: CurrentUser, game_id: uuid.UUID) -> ImportedGame:
    """The user's game or 404 (also for other users' games: no existence leak)."""
    game = await get_game(db, user.id, game_id)
    if game is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "game_not_found", "Game not found.")
    return game


@router.get("/{game_id}", response_model=GameDetail)
async def game_detail(game_id: uuid.UUID, db: DbSession, user: CurrentUser) -> GameDetail:
    return GameDetail.model_validate(await require_game(db, user, game_id))
