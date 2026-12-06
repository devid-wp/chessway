"""Stockfish analysis of the signed-in user's imported games."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.errors import ApiError
from app.modules.analysis.insights import MoveInsights, move_insights
from app.modules.analysis.schemas import AnalysisRead, AnalysisRequest, AnalysisState, EngineInfo
from app.modules.analysis.service import AnalysisManager, current_analysis, get_analysis_manager
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.games.router import require_game

router = APIRouter(tags=["analysis"])

Manager = Annotated[AnalysisManager, Depends(get_analysis_manager)]


def _engine_info(manager: AnalysisManager) -> EngineInfo:
    s = manager.settings
    return EngineInfo(
        available=manager.engine_available,
        default_depth=s.analysis_default_depth,
        min_depth=s.analysis_min_depth,
        max_depth=s.analysis_max_depth,
    )


@router.get("/analysis/engine", response_model=EngineInfo)
async def engine_info(_: CurrentUser, manager: Manager) -> EngineInfo:
    return _engine_info(manager)


@router.get("/games/{game_id}/analysis", response_model=AnalysisState)
async def read_analysis(
    game_id: uuid.UUID, db: DbSession, user: CurrentUser, manager: Manager
) -> AnalysisState:
    game = await require_game(db, user, game_id)
    analysis = await current_analysis(db, game.id)
    return AnalysisState(
        engine=_engine_info(manager),
        analysis=AnalysisRead.from_analysis(analysis) if analysis else None,
    )


@router.post(
    "/games/{game_id}/analysis",
    response_model=AnalysisRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Stockfish not installed"}},
)
async def start_analysis(
    game_id: uuid.UUID,
    payload: AnalysisRequest,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
) -> AnalysisRead:
    """Analyse every position with Stockfish, or reuse a stored analysis at that depth."""
    game = await require_game(db, session.user, game_id)
    if not manager.engine_available:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "engine_unavailable",
            "Stockfish is not installed on the server, so games can't be analysed yet.",
        )
    analysis = await manager.request(db, game, manager.clamp_depth(payload.depth))
    return AnalysisRead.from_analysis(analysis)


@router.get("/insights/moves", response_model=MoveInsights)
async def move_quality_insights(db: DbSession, user: CurrentUser) -> MoveInsights:
    """Move annotations counted over the user's analysed games (empty until enough exist)."""
    return await move_insights(db, user.id)
