"""AI Trainer endpoints: weakness profile and training sessions."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.modules.analysis.service import AnalysisManager, get_analysis_manager
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.trainer import exercises, service
from app.modules.trainer.profile_cache import cached_weakness_profile
from app.modules.trainer.schemas import (
    AttemptResult,
    ExerciseRead,
    ExerciseRequest,
    MoveSubmission,
    SessionCreate,
    SessionDetail,
    SessionRead,
    WeaknessProfile,
)

router = APIRouter(prefix="/trainer", tags=["trainer"])

Manager = Annotated[AnalysisManager, Depends(get_analysis_manager)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]


@router.get("/weaknesses", response_model=WeaknessProfile)
async def weaknesses(db: DbSession, user: CurrentUser) -> WeaknessProfile:
    """Recurring weaknesses counted from the signed-in user's own analysed games."""
    return await cached_weakness_profile(db, user.id)


@router.get("/sessions", response_model=list[SessionRead])
async def recent_sessions(db: DbSession, user: CurrentUser) -> list[SessionRead]:
    return await service.recent_sessions(db, user.id)


@router.post("/sessions", response_model=SessionDetail, status_code=status.HTTP_201_CREATED)
async def new_session(
    payload: SessionCreate, db: DbSession, session: CsrfProtectedSession
) -> SessionDetail:
    return await service.create_session(db, session.user.id, payload)


@router.get("/sessions/resume", response_model=SessionDetail | None)
async def resume(db: DbSession, user: CurrentUser) -> SessionDetail | None:
    """The latest unfinished session, or null."""
    return await service.resumable_session(db, user.id)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def read_session(session_id: uuid.UUID, db: DbSession, user: CurrentUser) -> SessionDetail:
    return await service.session_detail(db, user.id, session_id)


@router.post("/sessions/{session_id}/end", response_model=SessionDetail)
async def end_session(
    session_id: uuid.UUID, db: DbSession, session: CsrfProtectedSession, complete: bool = True
) -> SessionDetail:
    return await service.end_session(
        db, session.user.id, session_id, "completed" if complete else "abandoned"
    )


@router.post(
    "/sessions/{session_id}/exercises",
    response_model=ExerciseRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_409_CONFLICT: {
            "description": "Not enough evidence, or nothing left to practise"
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Stockfish unavailable"},
    },
)
async def next_exercise(
    session_id: uuid.UUID,
    payload: ExerciseRequest,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
    limiter: Limiter,
) -> ExerciseRead:
    """Prepare the next exercise. Personalized and weakness sessions use real positions only."""
    return await exercises.build_exercise(
        db, session.user.id, session_id, payload, manager=manager, limiter=limiter
    )


@router.get("/exercises/{exercise_id}", response_model=ExerciseRead)
async def read_exercise(exercise_id: uuid.UUID, db: DbSession, user: CurrentUser) -> ExerciseRead:
    return await service.read_exercise(db, user.id, exercise_id)


@router.post("/exercises/{exercise_id}/attempts", response_model=AttemptResult)
async def attempt(
    exercise_id: uuid.UUID,
    payload: MoveSubmission,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
    limiter: Limiter,
) -> AttemptResult:
    """Try a move. Incorrect moves leave the exercise open; nothing is recorded if
    Stockfish cannot check the move (503)."""
    return await service.submit_move(
        db,
        session.user.id,
        exercise_id,
        payload.move,
        payload.reasoning,
        manager=manager,
        limiter=limiter,
    )


@router.post("/exercises/{exercise_id}/reveal", response_model=ExerciseRead)
async def reveal(
    exercise_id: uuid.UUID, db: DbSession, session: CsrfProtectedSession
) -> ExerciseRead:
    """The user asked for the answer."""
    return await service.close_exercise(db, session.user.id, exercise_id, "revealed")


@router.post("/exercises/{exercise_id}/skip", response_model=ExerciseRead)
async def skip(
    exercise_id: uuid.UUID, db: DbSession, session: CsrfProtectedSession
) -> ExerciseRead:
    return await service.close_exercise(db, session.user.id, exercise_id, "skipped")
