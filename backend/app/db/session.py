"""Async engine, session factory and the FastAPI session dependency."""

from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()
engine = (
    create_async_engine(_settings.database_url)  # development play mode (SQLITE_PATH)
    if _settings.sqlite_path
    else create_async_engine(
        _settings.database_url,
        pool_pre_ping=True,
        # At most pool_size + max_overflow connections per process (default 10).
        pool_size=_settings.db_pool_size,
        max_overflow=_settings.db_max_overflow,
        # Fail fast (seconds) so health checks never hang on an unreachable host.
        connect_args={"connect_timeout": 5},
    )
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def ping_database() -> bool:
    """Return True if the database answers a trivial query."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True
