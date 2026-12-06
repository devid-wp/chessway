"""Tests must never reach the developer's real database through the application itself."""

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import engine


def test_tests_run_in_the_test_environment_whatever_dot_env_says() -> None:
    # With ENVIRONMENT=development the app lifespan would recover background work on the
    # configured (development) database whenever PostgreSQL is up.
    assert get_settings().environment == "test"


@pytest.mark.anyio
async def test_the_applications_own_engine_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="development DB"):
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
