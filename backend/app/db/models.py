"""Import every module's ORM models so Alembic sees the full metadata.

Add an import here whenever a module gains its first model.
"""

from app.db.base import Base
from app.modules.analysis.models import GameAnalysis
from app.modules.auth.models import AuthIdentity, AuthToken, UserSession
from app.modules.chesscom.models import ChessComAccount, GameArchiveSync
from app.modules.coach.models import CoachMessage, CoachSession
from app.modules.games.models import ImportedGame
from app.modules.play.models import PlayGame
from app.modules.ratings.models import Rating
from app.modules.trainer.models import (
    TrainerAttempt,
    TrainerExercise,
    TrainerMessage,
    TrainerProfileCache,
    TrainerSession,
)
from app.modules.users.models import User

__all__ = [
    "AuthIdentity",
    "AuthToken",
    "Base",
    "ChessComAccount",
    "CoachMessage",
    "CoachSession",
    "GameAnalysis",
    "GameArchiveSync",
    "ImportedGame",
    "PlayGame",
    "Rating",
    "TrainerAttempt",
    "TrainerExercise",
    "TrainerMessage",
    "TrainerProfileCache",
    "TrainerSession",
    "User",
    "UserSession",
]
