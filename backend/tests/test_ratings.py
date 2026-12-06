"""Rating pools are initialised for every user and never invented."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ratings.models import (
    DEFAULT_DEVIATION,
    DEFAULT_RATING,
    DEFAULT_VOLATILITY,
    PROVISIONAL_RD,
    Rating,
    RatingPool,
    initial_ratings,
)
from app.modules.users.models import User

pytestmark = pytest.mark.anyio


def test_initial_ratings_cover_every_pool_with_glicko2_defaults() -> None:
    ratings = initial_ratings()
    assert [r.pool for r in ratings] == [
        RatingPool.BULLET,
        RatingPool.BLITZ,
        RatingPool.RAPID,
        RatingPool.CLASSICAL,
    ]
    for rating in ratings:
        assert (rating.rating, rating.deviation, rating.volatility) == (1500.0, 350.0, 0.06)
        assert rating.rated_games == 0
        assert rating.last_rated_at is None
        assert rating.provisional is True


def test_provisional_threshold() -> None:
    assert Rating(deviation=PROVISIONAL_RD + 0.1).provisional is True
    assert Rating(deviation=PROVISIONAL_RD).provisional is False


async def test_ratings_persist_with_user(db: AsyncSession) -> None:
    db.add(User(username="rated", display_name="Rated", ratings=initial_ratings()))
    await db.commit()
    rows = (await db.scalars(select(Rating))).all()
    assert len(rows) == 4
    assert {(r.rating, r.deviation, r.volatility) for r in rows} == {
        (DEFAULT_RATING, DEFAULT_DEVIATION, DEFAULT_VOLATILITY)
    }


@pytest.mark.parametrize(
    "field_values",
    [{"deviation": 0.0}, {"volatility": -0.1}, {"rated_games": -1}],
)
async def test_rating_constraints(db: AsyncSession, field_values: dict[str, float]) -> None:
    user = User(username="bad", display_name="Bad")
    db.add(user)
    await db.flush()
    db.add(Rating(user_id=user.id, pool=RatingPool.BLITZ, **field_values))
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_one_rating_per_user_and_pool(db: AsyncSession) -> None:
    user = User(username="dup", display_name="Dup", ratings=initial_ratings())
    db.add(user)
    await db.commit()
    db.expunge_all()
    db.add(Rating(user_id=user.id, pool=RatingPool.BLITZ))
    with pytest.raises(IntegrityError):
        await db.commit()
