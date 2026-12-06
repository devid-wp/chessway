"""Pydantic schemas for ratings."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.modules.ratings.models import RatingPool


class RatingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    pool: RatingPool
    rating: float
    deviation: float
    volatility: float
    rated_games: int
    provisional: bool
    last_rated_at: datetime | None
