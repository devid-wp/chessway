"""Coach conversations and move insights on real PostgreSQL.

- the `(session_id, position)` unique constraint turns two writers into a conflict;
- ON DELETE CASCADE from game and from user to conversations and messages;
- user isolation and JSONB-stored analyses (runner-up fields) through the real pipeline.
"""

from __future__ import annotations

import asyncio
import uuid

import chess
import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analysis.models import GameAnalysis
from app.modules.analysis.service import AnalysisManager
from app.modules.coach.models import CoachMessage, CoachSession
from app.modules.coach.service import CoachGuard
from app.modules.games.models import ImportedGame
from app.modules.users.models import User
from tests.fakes.engine import FakeEngine
from tests.test_coach import (  # noqa: F401  (fixtures reused on PostgreSQL)
    RecordingModel,
    ask,
    game,
    guard,
    model,
    new_session,
    other_user,
)

pytestmark = pytest.mark.anyio


async def test_conversation_round_trip_and_isolation_on_postgres(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],  # noqa: F811
    model: RecordingModel,  # noqa: F811
    guard: CoachGuard,  # noqa: F811
    other_user: tuple[httpx.AsyncClient, dict[str, str]],  # noqa: F811
    db: AsyncSession,
) -> None:
    game_id, headers = game
    eve, eve_headers = other_user
    session_id = await new_session(api, game_id, headers)
    assert (await ask(api, session_id, headers, "Why?")).status_code == 200
    assert (await ask(api, session_id, headers, "And then?")).status_code == 200
    detail = (await api.get(f"/api/v1/coach/sessions/{session_id}")).json()
    assert [m["content"] for m in detail["messages"]][::2] == ["Why?", "And then?"]
    assert (await eve.get(f"/api/v1/coach/sessions/{session_id}")).status_code == 404
    assert (await ask(eve, session_id, eve_headers)).status_code == 404
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 4


async def test_two_writers_to_one_session_collide_on_postgres(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],  # noqa: F811
    model: RecordingModel,  # noqa: F811
    guard: CoachGuard,  # noqa: F811
    db: AsyncSession,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    # Two requests of the same user in two sessions' worth of time: the per-user guard is
    # in-process, so the database constraint is what protects the stored order.
    gate = asyncio.Event()
    model.gate = gate
    first = asyncio.create_task(ask(api, session_id, headers, "A"))
    for _ in range(100):
        await asyncio.sleep(0.01)
        if model.calls:
            break
    guard._busy.clear()  # simulate a second process: no shared in-memory guard
    second = asyncio.create_task(ask(api, session_id, headers, "B"))
    for _ in range(100):
        await asyncio.sleep(0.01)
        if len(model.calls) == 2:
            break
    gate.set()
    statuses = sorted(r.status_code for r in await asyncio.gather(first, second))
    assert statuses == [200, 409]
    db.expire_all()
    positions = sorted(await db.scalars(select(CoachMessage.position)))
    assert positions == [0, 1]  # exactly one complete exchange was stored


async def test_deleting_a_game_cascades_to_its_conversations(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],  # noqa: F811
    model: RecordingModel,  # noqa: F811
    guard: CoachGuard,  # noqa: F811
    db: AsyncSession,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    await ask(api, session_id, headers)
    assert await db.scalar(select(func.count()).select_from(CoachSession)) == 1
    await db.execute(delete(ImportedGame).where(ImportedGame.id == uuid.UUID(game_id)))
    await db.commit()
    assert await db.scalar(select(func.count()).select_from(CoachSession)) == 0
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 0


async def test_deleting_a_user_cascades_to_their_conversations(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],  # noqa: F811
    model: RecordingModel,  # noqa: F811
    guard: CoachGuard,  # noqa: F811
    db: AsyncSession,
) -> None:
    game_id, headers = game
    session_id = await new_session(api, game_id, headers)
    await ask(api, session_id, headers)
    await db.execute(delete(User))
    await db.commit()
    assert await db.scalar(select(func.count()).select_from(CoachSession)) == 0
    assert await db.scalar(select(func.count()).select_from(CoachMessage)) == 0


async def test_runner_up_fields_survive_jsonb_and_reach_the_api(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],  # noqa: F811
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
    db: AsyncSession,
) -> None:
    game_id, headers = game
    board = chess.Board()
    board.push_san("e4")
    fake_engine.scores[board.fen()] = -900
    await api.post(f"/api/v1/games/{game_id}/analysis", json={"depth": 12}, headers=headers)
    await analysis_manager.jobs.wait_all()
    stored = await db.scalar(select(GameAnalysis))
    assert stored is not None and stored.positions is not None
    assert stored.positions[0]["multipv"] == 2 and stored.positions[0]["alt_move_san"]
    analysis = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()["analysis"]
    assert analysis["complete_for_annotations"] is True
    assert analysis["moves"][0]["annotation"] == "blunder"
