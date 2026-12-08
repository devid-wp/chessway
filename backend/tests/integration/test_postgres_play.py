# ruff: noqa: F811
"""Play & Learn storage on real PostgreSQL: JSONB, check constraints, the one-active-game
partial unique index, cascades, ownership and racing writers."""

from __future__ import annotations

import asyncio
import uuid

import chess
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.play import service
from app.modules.play.models import PlayColor, PlayGame, PlayStatus
from app.modules.users.models import User
from tests.test_play_games import (  # noqa: F401  (reused on PostgreSQL)
    API,
    ada,
    create,
    csrf,
    switch_user,
)

pytestmark = pytest.mark.anyio


def _row(user_id: uuid.UUID, **overrides: object) -> PlayGame:
    values: dict[str, object] = {
        "user_id": user_id,
        "status": PlayStatus.ACTIVE,
        "player_color": PlayColor.WHITE,
        "strength_label": "Casual",
        "skill_level": 20,
        "uci_elo": 1400,
        "move_time_ms": 500,
        "moves": [],
        "positions": [],
        "classifications": [],
        "engine_responses": [],
    }
    return PlayGame(**{**values, **overrides})


async def test_lifecycle_and_isolation_on_postgres(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game = (await create(api, ada, color="black", uci_elo=1900)).json()
    assert game["strength"]["uci_elo"] == 1900
    bob = await switch_user(api, "bob@example.com", "bob")
    assert (await api.get(f"{API}/{game['id']}")).status_code == 404
    assert (await create(api, bob)).status_code == 201


async def test_two_simultaneous_creates_yield_one_game(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    results = await asyncio.gather(create(api, ada), create(api, ada))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert len((await api.get(API)).json()) == 1


async def test_jsonb_round_trip_and_stale_writer(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from app.core.errors import ApiError

    game_id = uuid.UUID((await create(api, ada)).json()["id"])
    async with session_factory() as one, session_factory() as two:
        a, b = await one.get(PlayGame, game_id), await two.get(PlayGame, game_id)
        assert a is not None and b is not None
        for row, uci in ((a, "e2e4"), (b, "d2d4")):
            service.record_move(row, service.board_of(row), chess.Move.from_uci(uci), "user")
        a.positions = [{"ply": 0, "cp": 20, "mate": None, "best_move_uci": "e2e4"}]
        await service.commit(one, a)
        with pytest.raises(ApiError) as caught:
            await service.commit(two, b)
        assert caught.value.code == "game_changed"
    async with session_factory() as db:
        stored = await db.get(PlayGame, game_id)
        assert stored is not None
        assert stored.moves[0]["san"] == "e4"
        assert stored.positions[0]["best_move_uci"] == "e2e4"


async def test_database_rejects_invalid_rows(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as db:
        user_id = (await db.scalars(select(User.id))).one()
        for bad in (
            {"skill_level": 21},
            {"uci_elo": 1000},
            {"status": PlayStatus.COMPLETED},  # completed without a result
        ):
            db.add(_row(user_id, **bad))
            with pytest.raises(IntegrityError):
                await db.commit()
            await db.rollback()


async def test_deleting_the_user_deletes_their_games(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id = uuid.UUID((await create(api, ada)).json()["id"])
    async with session_factory() as db:
        user = (await db.scalars(select(User))).one()
        await db.delete(user)
        await db.commit()
        assert await db.get(PlayGame, game_id) is None


# Phase B scenarios rerun unchanged against PostgreSQL (JSONB positions, version column).
from tests.test_play_moves import (  # noqa: E402, F401
    test_a_blunder_is_classified_from_the_servers_own_evaluation,
    test_a_second_move_while_the_first_is_processing_is_refused,
    test_analysis_failure_changes_nothing_and_is_recoverable,
    test_engine_delivers_checkmate,
    test_missing_evaluation_after_the_reply_is_filled_in_later,
    test_opponent_failure_keeps_the_analysed_user_move,
    test_promotion_requires_a_piece_and_is_applied,
    test_state_survives_reloading_and_resuming,
    test_user_delivers_checkmate_and_the_engine_stays_silent,
    test_user_move_is_analysed_and_the_opponent_replies,
)
