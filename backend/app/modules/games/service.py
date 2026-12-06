"""Queries over the signed-in user's imported games.

Every query is scoped by `user_id`: one user can never read another user's
games, even with a valid game id.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.games.models import GameOutcome, ImportedGame

MAX_SEARCH_LENGTH = 100


def _filters(
    user_id: uuid.UUID,
    result: GameOutcome | None,
    time_class: str | None,
    query: str | None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [ImportedGame.user_id == user_id]
    if result is not None:
        conditions.append(ImportedGame.result == result)
    if time_class is not None:
        conditions.append(ImportedGame.time_class == time_class)
    text = (query or "").strip().lower()[:MAX_SEARCH_LENGTH]
    if text:
        conditions.append(
            or_(
                func.lower(ImportedGame.opponent_username).contains(text, autoescape=True),
                func.lower(func.coalesce(ImportedGame.opening_name, "")).contains(
                    text, autoescape=True
                ),
                func.lower(func.coalesce(ImportedGame.eco, "")) == text,
            )
        )
    return conditions


async def list_games(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    result: GameOutcome | None = None,
    time_class: str | None = None,
    query: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[ImportedGame], int]:
    conditions = _filters(user_id, result, time_class, query)
    total = await db.scalar(select(func.count()).select_from(ImportedGame).where(*conditions))
    rows = await db.scalars(
        select(ImportedGame)
        .where(*conditions)
        .order_by(ImportedGame.ended_at.desc(), ImportedGame.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), total or 0


async def get_game(db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID) -> ImportedGame | None:
    return await db.scalar(
        select(ImportedGame).where(ImportedGame.id == game_id, ImportedGame.user_id == user_id)
    )
