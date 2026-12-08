"""Aggregates every module router under the /api/v1 prefix."""

from fastapi import APIRouter

from app.modules.analysis.router import router as analysis_router
from app.modules.auth.password_router import router as password_auth_router
from app.modules.auth.router import router as auth_router
from app.modules.chesscom.router import router as chesscom_router
from app.modules.coach.router import router as coach_router
from app.modules.games.router import router as games_router
from app.modules.health.router import router as health_router
from app.modules.openings.router import router as openings_router
from app.modules.play.router import router as play_router
from app.modules.puzzles.router import router as puzzles_router
from app.modules.trainer.router import router as trainer_router
from app.modules.users.router import router as users_router

api_router = APIRouter()

for module_router in (
    health_router,
    auth_router,
    password_auth_router,
    users_router,
    chesscom_router,
    games_router,
    analysis_router,
    openings_router,
    puzzles_router,
    coach_router,
    trainer_router,
    play_router,
):
    api_router.include_router(module_router)
