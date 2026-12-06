"""Trainer persistence on real PostgreSQL: composite ownership FKs, JSONB, cascades, cache."""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.trainer import service
from app.modules.trainer.models import (
    ExerciseSource,
    TrainerAttempt,
    TrainerExercise,
    TrainerProfileCache,
    TrainerSession,
)
from app.modules.trainer.schemas import SessionCreate
from app.modules.users.models import User
from tests import test_trainer_sessions as base
from tests.test_trainer_sessions import FEN, make_session, new_exercise

pytestmark = pytest.mark.anyio

# Fixtures reused on PostgreSQL.
ada = base.ada
eve = base.eve
analysed_games = base.analysed_games


async def test_round_trip_jsonb_and_resume_on_postgres(
    api: httpx.AsyncClient, db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    sid = await make_session(db, uid)
    ex = await service.add_exercise(db, uid, sid, new_exercise())
    await service.record_attempt(db, uid, ex.id, "d7d5", "solid")
    stored = await db.scalar(select(TrainerExercise))
    assert stored is not None and stored.accepted_moves[1]["san"] == "d5"
    assert stored.engine == {"depth": 14, "cp": 20, "pv": ["Bc5"]}
    kind = (
        await db.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'trainer_exercises' AND column_name = 'accepted_moves'"
            )
        )
    ).scalar()
    assert kind == "jsonb"
    resumed = (await api.get("/api/v1/trainer/sessions/resume")).json()
    assert resumed is None or resumed["id"] == str(sid)  # solved exercise: nothing left to do
    assert (await api.get(f"/api/v1/trainer/sessions/{sid}")).json()["solved_count"] == 1


async def test_ownership_is_enforced_by_the_database(
    db: AsyncSession,
    ada: tuple[uuid.UUID, dict[str, str]],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    uid, _ = ada
    _, eve_id, _ = eve
    sid = await make_session(db, uid)
    db.add(
        TrainerExercise(
            user_id=eve_id,
            session_id=sid,
            position=0,
            topic="forks",
            source=ExerciseSource.SYNTHETIC,
            fen=FEN,
            user_color="black",
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_cascade_from_user_and_cache_on_postgres(
    api: httpx.AsyncClient,
    db: AsyncSession,
    analysed_games: list[str],
) -> None:
    assert (await api.get("/api/v1/trainer/weaknesses")).json()["ready"] is True
    cached = await db.scalar(select(TrainerProfileCache))
    assert cached is not None and cached.profile["analyzed_games"] == 4
    uid = cached.user_id
    sid = (await service.create_session(db, uid, SessionCreate(mode="general"))).id
    ex = await service.add_exercise(db, uid, sid, new_exercise())
    await service.record_attempt(db, uid, ex.id, "f8c5")
    await db.execute(delete(User).where(User.id == uid))
    await db.commit()
    for model in (TrainerSession, TrainerExercise, TrainerAttempt, TrainerProfileCache):
        assert await db.scalar(select(func.count()).select_from(model)) == 0
