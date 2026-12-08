"""One engine turn per game at a time (in this process).

A second request for a game whose turn is still being computed is refused immediately
(`game_busy`) rather than queued: queued moves would be applied against a position the player
has not seen. Across processes the optimistic `version` column is the safety net.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import status

from app.core.errors import ApiError

_busy: set[uuid.UUID] = set()


@asynccontextmanager
async def game_turn(game_id: uuid.UUID) -> AsyncIterator[None]:
    if game_id in _busy:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "game_busy",
            "The previous move is still being processed. Wait a moment.",
        )
    _busy.add(game_id)
    try:
        yield
    finally:
        _busy.discard(game_id)
