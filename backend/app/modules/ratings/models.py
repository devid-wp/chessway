"""Glicko-2 rating state, one row per (user, pool)."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Enum, Float, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime, utcnow

if TYPE_CHECKING:
    from app.modules.users.models import User


class RatingPool(enum.StrEnum):
    BULLET = "bullet"
    BLITZ = "blitz"
    RAPID = "rapid"
    CLASSICAL = "classical"


# Glicko-2 defaults (Glickman, "Example of the Glicko-2 system"), on the
# Glicko scale. `PROVISIONAL_RD` follows common practice (e.g. Lichess): a
# rating is provisional while its deviation is above this threshold.
DEFAULT_RATING = 1500.0
DEFAULT_DEVIATION = 350.0
DEFAULT_VOLATILITY = 0.06
PROVISIONAL_RD = 110.0


class Rating(Base):
    __tablename__ = "ratings"
    __table_args__ = (
        CheckConstraint("deviation > 0", name="deviation_positive"),
        CheckConstraint("volatility > 0", name="volatility_positive"),
        CheckConstraint("rated_games >= 0", name="rated_games_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    pool: Mapped[RatingPool] = mapped_column(
        Enum(
            RatingPool,
            name="rating_pool",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        ),
        primary_key=True,
    )
    rating: Mapped[float] = mapped_column(Float, default=DEFAULT_RATING)
    deviation: Mapped[float] = mapped_column(Float, default=DEFAULT_DEVIATION)
    volatility: Mapped[float] = mapped_column(Float, default=DEFAULT_VOLATILITY)
    rated_games: Mapped[int] = mapped_column(Integer, default=0)
    # When the last rated game in this pool finished; drives RD growth over
    # inactive rating periods.
    last_rated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="ratings")

    @property
    def provisional(self) -> bool:
        return self.deviation > PROVISIONAL_RD


def initial_ratings() -> list[Rating]:
    """Fresh, unplayed ratings for every pool (attached to a new user)."""
    return [
        Rating(
            pool=pool,
            rating=DEFAULT_RATING,
            deviation=DEFAULT_DEVIATION,
            volatility=DEFAULT_VOLATILITY,
            rated_games=0,
        )
        for pool in RatingPool
    ]
