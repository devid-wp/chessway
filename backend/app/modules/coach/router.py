"""AI coach endpoints: grounded context, conversations and questions.

Questions are answered through OpenRouter by the backend only; the API key and the
coach's instructions never reach the browser.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status

from app.core.config import Settings, get_settings
from app.core.rate_limit import COACH_BURST_PER_USER, COACH_PER_USER, RateLimiter, get_rate_limiter
from app.modules.analysis.service import completed_analysis
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.coach import service
from app.modules.coach.context import build_coach_context
from app.modules.coach.openrouter import CoachModel, get_coach_model
from app.modules.coach.schemas import (
    AskRequest,
    AskResponse,
    CoachStatus,
    SessionCreate,
    SessionDetail,
    SessionRead,
)
from app.modules.games.router import require_game

router = APIRouter(prefix="/coach", tags=["coach"])

Model = Annotated[CoachModel, Depends(get_coach_model)]
Guard = Annotated[service.CoachGuard, Depends(service.get_coach_guard)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]
AppSettings = Annotated[Settings, Depends(get_settings)]


@router.get("/status", response_model=CoachStatus)
async def coach_status(_: CurrentUser, model: Model, settings: AppSettings) -> CoachStatus:
    return CoachStatus(
        configured=model.configured,
        questions_per_minute=COACH_BURST_PER_USER.max_hits,
        questions_per_hour=COACH_PER_USER.max_hits,
        max_message_chars=settings.coach_max_message_chars,
    )


@router.get("/games/{game_id}/context")
async def game_context(game_id: uuid.UUID, db: DbSession, user: CurrentUser) -> dict[str, Any]:
    """The facts the AI Coach receives for this game (PGN, metadata, engine findings)."""
    game = await require_game(db, user, game_id)
    return build_coach_context(game, await completed_analysis(db, game.id))


@router.get("/games/{game_id}/sessions", response_model=list[SessionRead])
async def sessions(game_id: uuid.UUID, db: DbSession, user: CurrentUser) -> list[SessionRead]:
    game = await require_game(db, user, game_id)
    return await service.list_sessions(db, user.id, game.id)


@router.post(
    "/games/{game_id}/sessions", response_model=SessionRead, status_code=status.HTTP_201_CREATED
)
async def new_session(
    game_id: uuid.UUID, payload: SessionCreate, db: DbSession, session: CsrfProtectedSession
) -> SessionRead:
    game = await require_game(db, session.user, game_id)
    return await service.create_session(db, session.user.id, game.id, payload.title)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def read_session(session_id: uuid.UUID, db: DbSession, user: CurrentUser) -> SessionDetail:
    return await service.session_detail(db, user.id, session_id)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_session(
    session_id: uuid.UUID, db: DbSession, session: CsrfProtectedSession
) -> None:
    await service.delete_session(db, session.user.id, session_id)


@router.post(
    "/sessions/{session_id}/messages",
    response_model=AskResponse,
    responses={
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Too many questions"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Coach not available"},
    },
)
async def ask_coach(
    session_id: uuid.UUID,
    payload: AskRequest,
    db: DbSession,
    session: CsrfProtectedSession,
    model: Model,
    guard: Guard,
    limiter: Limiter,
    settings: AppSettings,
) -> AskResponse:
    """Ask a question about a position. On any model failure nothing is stored."""
    return await service.ask(
        db,
        user_id=session.user.id,
        session_id=session_id,
        payload=payload,
        model=model,
        guard=guard,
        limiter=limiter,
        settings=settings,
    )
