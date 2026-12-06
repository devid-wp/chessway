"""Periodic cleanup of email tokens.

Run it from cron or a systemd timer (no background service is needed):

    cd backend && .venv/bin/python -m app.modules.auth.maintenance

- Deletes email tokens that expired or were used more than a day ago.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import CursorResult, delete, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.types import utcnow
from app.modules.auth.models import AuthToken

TOKEN_RETENTION = timedelta(days=1)


async def purge(db: AsyncSession) -> int:
    """Delete spent or expired tokens. Never deletes accounts."""
    cutoff = utcnow() - TOKEN_RETENTION
    tokens: CursorResult[tuple[()]] = await db.execute(  # type: ignore[assignment]
        delete(AuthToken)
        .where(or_(AuthToken.expires_at < cutoff, AuthToken.consumed_at < cutoff))
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    return tokens.rowcount


async def _main() -> None:
    from app.db import models as _models  # noqa: F401  (registers every ORM model)
    from app.db.session import SessionLocal, engine

    async with SessionLocal() as db:
        deleted = await purge(db)
    await engine.dispose()
    print(f"Removed {deleted} old email token(s).")


if __name__ == "__main__":
    asyncio.run(_main())
