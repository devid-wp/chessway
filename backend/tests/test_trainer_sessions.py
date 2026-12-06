"""Trainer persistence: sessions, exercises, attempts, ownership, resuming and the profile cache."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.main import app
from app.modules.games.models import ImportedGame
from app.modules.trainer import service, weakness
from app.modules.trainer.models import (
    ExerciseSource,
    MessageRole,
    SessionMode,
    TrainerAttempt,
    TrainerExercise,
    TrainerMessage,
    TrainerProfileCache,
    TrainerSession,
)
from app.modules.trainer.schemas import SessionCreate
from app.modules.users.models import User
from tests import test_trainer_weakness
from tests.conftest import FakeGoogle, csrf_headers, sign_in

pytestmark = pytest.mark.anyio

analysed_games = test_trainer_weakness.analysed_games  # reuse the fixture

SESSIONS = "/api/v1/trainer/sessions"
# After 1.e4 e5 2.Nf3 Nc6 3.Bc4 Nf6 Black can play ...; here: Black to move, 4.Ng5 threatens f7.
FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 5 4"
ACCEPTED = [
    {"uci": "f8c5", "san": "Bc5", "tier": "best", "win_chance_loss": 0.0},
    {"uci": "d7d5", "san": "d5", "tier": "playable", "win_chance_loss": 4.2},
]


def new_exercise(**overrides: Any) -> service.NewExercise:
    values: dict[str, Any] = {
        "topic": "hanging_pieces",
        "source": ExerciseSource.SYNTHETIC,
        "fen": FEN,
        "user_color": "black",
        "best_move_uci": "f8c5",
        "best_move_san": "Bc5",
        "played_move_uci": "a7a6",
        "played_move_san": "a6",
        "accepted_moves": ACCEPTED,
        "engine": {"depth": 14, "cp": 20, "pv": ["Bc5"]},
        "engine_complete": True,
    }
    values.update(overrides)
    return service.NewExercise(**values)


async def user_id(db: AsyncSession, email: str) -> uuid.UUID:
    found = await db.scalar(select(User.id).where(User.email == email))
    assert found is not None
    return found


@pytest.fixture
async def ada(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> tuple[uuid.UUID, dict[str, str]]:
    await sign_in(api, fake_google, sub="google-sub-1", email="player@example.com")
    return await user_id(db, "player@example.com"), await csrf_headers(api)


@pytest.fixture
async def eve(
    ada: object, fake_google: FakeGoogle, db: AsyncSession
) -> AsyncIterator[tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]]]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        await sign_in(client, fake_google, sub="google-sub-2", email="eve@example.com")
        yield client, await user_id(db, "eve@example.com"), await csrf_headers(client)


# --- Sessions -----------------------------------------------------------------------------


async def test_create_and_refetch_session(
    api: httpx.AsyncClient, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    _, headers = ada
    created = await api.post(SESSIONS, json={"mode": "weakness", "topic": "forks"}, headers=headers)
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["mode"], body["status"], body["topic"]) == ("weakness", "active", "forks")
    assert body["exercises"] == [] and body["current_exercise_id"] is None
    assert body["title"] == "Weakness practice"
    again = await api.get(f"{SESSIONS}/{body['id']}")
    assert again.status_code == 200 and again.json() == body
    listed = (await api.get(SESSIONS)).json()
    assert [s["id"] for s in listed] == [body["id"]]


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"mode": "weakness"}, "topic_required"),
        ({"mode": "personalized", "topic": "not-a-topic"}, "unknown_topic"),
        ({"mode": "nonsense"}, None),
        ({"mode": "free", "game_id": str(uuid.uuid4())}, "game_not_found"),
    ],
)
async def test_invalid_sessions_are_rejected(
    api: httpx.AsyncClient,
    ada: tuple[uuid.UUID, dict[str, str]],
    payload: dict[str, str],
    code: str | None,
) -> None:
    response = await api.post(SESSIONS, json=payload, headers=ada[1])
    assert response.status_code in (404, 422)
    if code:
        assert response.json()["code"] == code


async def test_creating_requires_csrf_and_sign_in(
    api: httpx.AsyncClient, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    assert (await api.post(SESSIONS, json={"mode": "free"})).status_code in (401, 403)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as anonymous:
        assert (await anonymous.get(SESSIONS)).status_code == 401
        assert (await anonymous.get(f"{SESSIONS}/resume")).status_code == 401


# --- Exercises and attempts -----------------------------------------------------------------


async def make_session(db: AsyncSession, uid: uuid.UUID, mode: str = "position") -> uuid.UUID:
    detail = await service.create_session(db, uid, SessionCreate(mode=mode))
    return detail.id


async def test_exercises_are_ordered_and_hide_the_answer_until_solved(
    api: httpx.AsyncClient, db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    sid = await make_session(db, uid)
    first = await service.add_exercise(db, uid, sid, new_exercise())
    second = await service.add_exercise(db, uid, sid, new_exercise(topic="forks"))
    assert (first.position, second.position) == (0, 1)
    assert first.answer is None and first.status == "pending"
    detail = (await api.get(f"{SESSIONS}/{sid}")).json()
    for exercise in detail["exercises"]:
        assert exercise["answer"] is None
        assert not {"best_move_san", "best_move_uci", "accepted_moves", "engine"} & set(exercise)
        values = {v for v in exercise.values() if isinstance(v, str)}
        assert not {"Bc5", "f8c5", "d7d5", "a6"} & values
    assert [e["position"] for e in detail["exercises"]] == [0, 1]
    assert detail["current_exercise_id"] == str(first.id)
    assert detail["exercise_count"] == 2 and detail["solved_count"] == 0
    assert detail["exercises"][0]["source"] == "synthetic"


async def test_attempts_best_playable_and_incorrect(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    sid = await make_session(db, uid)
    ex = await service.add_exercise(db, uid, sid, new_exercise())

    exercise, attempt = await service.record_attempt(db, uid, ex.id, "h7h6", "I want luft")
    assert (attempt.verdict, attempt.correct, attempt.number) == ("incorrect", False, 1)
    assert exercise.status == "in_progress" and exercise.answer is None

    # A legal move that is not accepted is an attempt, never an error.
    exercise, attempt = await service.record_attempt(db, uid, ex.id, "f6g4")
    assert attempt.number == 2 and exercise.attempt_count == 2

    # Several acceptable moves: a playable alternative solves the exercise too.
    exercise, attempt = await service.record_attempt(db, uid, ex.id, "d7d5")
    assert (attempt.verdict, attempt.correct) == ("playable", True)
    assert attempt.win_chance_loss == 4.2
    assert exercise.status == "solved" and exercise.completed_at is not None
    assert exercise.answer is not None and exercise.answer.best_move_san == "Bc5"
    assert {m.tier for m in exercise.answer.accepted_moves} == {"best", "playable"}

    stored = list(await db.scalars(select(TrainerAttempt).order_by(TrainerAttempt.number)))
    assert [a.move_san for a in stored] == ["h6", "Ng4", "d5"]
    assert stored[0].reasoning == "I want luft" and stored[1].reasoning is None
    assert all(a.topic == "hanging_pieces" and a.user_id == uid for a in stored)


async def test_best_move_is_recognised_and_closed_exercises_stay_closed(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    ex = await service.add_exercise(db, uid, await make_session(db, uid), new_exercise())
    _, attempt = await service.record_attempt(db, uid, ex.id, "f8c5")
    assert attempt.verdict == "best"
    with pytest.raises(ApiError) as closed:
        await service.record_attempt(db, uid, ex.id, "d7d5")
    assert closed.value.code == "exercise_closed"
    with pytest.raises(ApiError):
        await service.use_hint(db, uid, ex.id)


async def test_illegal_moves_are_rejected_without_a_trace(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    ex = await service.add_exercise(db, uid, await make_session(db, uid), new_exercise())
    for bad in ("e2e4", "zzzz", "f8f1", ""):
        with pytest.raises(ApiError) as error:
            await service.record_attempt(db, uid, ex.id, bad)
        assert error.value.code == "illegal_move"
    assert await db.scalar(select(func.count()).select_from(TrainerAttempt)) == 0
    stored = await db.scalar(select(TrainerExercise))
    assert stored is not None and stored.attempt_count == 0 and stored.status.value == "pending"


async def test_hints_are_counted_capped_and_recorded_on_attempts(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    ex = await service.add_exercise(db, uid, await make_session(db, uid), new_exercise())
    assert [await service.use_hint(db, uid, ex.id) for _ in range(service.MAX_HINTS)] == [1, 2, 3]
    with pytest.raises(ApiError) as capped:
        await service.use_hint(db, uid, ex.id)
    assert capped.value.code == "no_more_hints"
    _, attempt = await service.record_attempt(db, uid, ex.id, "f8c5")
    assert attempt.hints_before == 3


async def test_reveal_skip_and_end_session(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    sid = await make_session(db, uid)
    a = await service.add_exercise(db, uid, sid, new_exercise())
    b = await service.add_exercise(db, uid, sid, new_exercise())
    revealed = await service.close_exercise(db, uid, a.id, "revealed")
    assert revealed.status == "revealed" and revealed.answer is not None
    assert (await service.close_exercise(db, uid, b.id, "skipped")).answer is None
    ended = await service.end_session(db, uid, sid, "completed")
    assert ended.status == "completed" and ended.completed_at is not None
    assert ended.solved_count == 0  # revealed and skipped exercises are not "solved"
    with pytest.raises(ApiError) as closed:
        await service.add_exercise(db, uid, sid, new_exercise())
    assert closed.value.code == "session_closed"
    # Ending twice changes nothing.
    again = await service.end_session(db, uid, sid, "abandoned")
    assert again.status == "completed"


async def test_exercise_input_is_validated(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    sid = await make_session(db, uid)
    with pytest.raises(ApiError) as bad_fen:
        await service.add_exercise(db, uid, sid, new_exercise(fen="not a fen"))
    assert bad_fen.value.code == "invalid_position"
    with pytest.raises(ApiError) as bad_topic:
        await service.add_exercise(db, uid, sid, new_exercise(topic="telepathy"))
    assert bad_topic.value.code == "unknown_topic"
    ex = await service.add_exercise(db, uid, sid, new_exercise())
    with pytest.raises(ApiError) as long:
        await service.record_attempt(db, uid, ex.id, "f8c5", "x" * 2000)
    assert long.value.code == "reasoning_too_long"


# --- Resuming ---------------------------------------------------------------------------------


async def test_resume_returns_the_unfinished_session_where_it_stopped(
    api: httpx.AsyncClient, db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    assert (await api.get(f"{SESSIONS}/resume")).json() is None
    sid = await make_session(db, uid)
    first = await service.add_exercise(db, uid, sid, new_exercise())
    second = await service.add_exercise(db, uid, sid, new_exercise(topic="forks"))
    await service.record_attempt(db, uid, first.id, "h7h6")
    resumed = (await api.get(f"{SESSIONS}/resume")).json()
    assert resumed["id"] == str(sid) and resumed["current_exercise_id"] == str(first.id)
    assert resumed["exercises"][0]["attempts"][0]["move_san"] == "h6"
    await service.record_attempt(db, uid, first.id, "f8c5")
    resumed = (await api.get(f"{SESSIONS}/resume")).json()
    assert resumed["current_exercise_id"] == str(second.id)
    assert resumed["solved_count"] == 1
    await service.end_session(db, uid, sid, "abandoned")
    assert (await api.get(f"{SESSIONS}/resume")).json() is None
    assert (await api.get(f"{SESSIONS}/{sid}")).json()["status"] == "abandoned"


async def test_resume_picks_the_most_recently_used_session(
    api: httpx.AsyncClient, db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    older, newer = await make_session(db, uid), await make_session(db, uid)
    ex = await service.add_exercise(db, uid, older, new_exercise())
    assert (await api.get(f"{SESSIONS}/resume")).json()["id"] == str(older)  # touched last
    await service.record_attempt(db, uid, ex.id, "h7h6")
    await service.add_exercise(db, uid, newer, new_exercise())
    assert (await api.get(f"{SESSIONS}/resume")).json()["id"] == str(newer)


# --- Isolation --------------------------------------------------------------------------------


async def test_other_users_cannot_see_or_touch_anything(
    api: httpx.AsyncClient,
    db: AsyncSession,
    ada: tuple[uuid.UUID, dict[str, str]],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    uid, _ = ada
    client, eve_id, eve_headers = eve
    sid = await make_session(db, uid)
    ex = await service.add_exercise(db, uid, sid, new_exercise())

    assert (await client.get(f"{SESSIONS}/{sid}")).status_code == 404
    assert (await client.post(f"{SESSIONS}/{sid}/end", headers=eve_headers)).status_code == 404
    assert (await client.get(SESSIONS)).json() == []
    assert (await client.get(f"{SESSIONS}/resume")).json() is None
    for call in (
        service.session_detail(db, eve_id, sid),
        service.add_exercise(db, eve_id, sid, new_exercise()),
        service.record_attempt(db, eve_id, ex.id, "f8c5"),
        service.use_hint(db, eve_id, ex.id),
        service.close_exercise(db, eve_id, ex.id, "revealed"),
        service.end_session(db, eve_id, sid, "completed"),
    ):
        with pytest.raises(ApiError) as error:
            await call
        assert error.value.status_code == 404
    untouched = await db.scalar(select(TrainerExercise).where(TrainerExercise.id == ex.id))
    assert untouched is not None and untouched.attempt_count == 0 and untouched.hints_used == 0
    # Another user's game cannot be attached to a session either.
    assert (
        await client.post(
            SESSIONS, json={"mode": "free", "game_id": str(uuid.uuid4())}, headers=eve_headers
        )
    ).status_code == 404


async def test_database_refuses_rows_that_cross_users(
    db: AsyncSession,
    ada: tuple[uuid.UUID, dict[str, str]],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    uid, _ = ada
    _, eve_id, _ = eve
    sid = await make_session(db, uid)
    ex = await service.add_exercise(db, uid, sid, new_exercise())
    # An exercise of Eve's inside Ada's session.
    db.add(
        TrainerExercise(
            user_id=eve_id,
            session_id=sid,
            position=9,
            topic="forks",
            source=ExerciseSource.SYNTHETIC,
            fen=FEN,
            user_color="black",
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    # An attempt / a message of Eve's on Ada's exercise / session.
    db.add(
        TrainerAttempt(
            user_id=eve_id,
            exercise_id=ex.id,
            number=1,
            topic="forks",
            move_uci="f8c5",
            move_san="Bc5",
            verdict="best",
            correct=True,
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    db.add(
        TrainerMessage(
            user_id=eve_id, session_id=sid, position=0, role=MessageRole.USER, content="hi"
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_database_enforces_unique_positions_and_numbers(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    sid = await make_session(db, uid)
    ex = await service.add_exercise(db, uid, sid, new_exercise())
    db.add(
        TrainerExercise(
            user_id=uid,
            session_id=sid,
            position=0,
            topic="forks",
            source=ExerciseSource.GAME,
            fen=FEN,
            user_color="black",
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    await service.record_attempt(db, uid, ex.id, "h7h6")
    db.add(
        TrainerAttempt(
            user_id=uid,
            exercise_id=ex.id,
            number=1,
            topic="forks",
            move_uci="a7a6",
            move_san="a6",
            verdict="incorrect",
            correct=False,
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()


# --- Relations and deletion -----------------------------------------------------------------


async def test_deleting_a_user_removes_their_training_and_nobody_else_s(
    db: AsyncSession,
    ada: tuple[uuid.UUID, dict[str, str]],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    uid, _ = ada
    _, eve_id, _ = eve
    for owner in (uid, eve_id):
        sid = await make_session(db, owner)
        ex = await service.add_exercise(db, owner, sid, new_exercise())
        await service.record_attempt(db, owner, ex.id, "h7h6")
        db.add(
            TrainerMessage(
                user_id=owner, session_id=sid, position=0, role=MessageRole.USER, content="hi"
            )
        )
        await db.commit()
    await db.execute(delete(User).where(User.id == uid))
    await db.commit()
    for model in (TrainerSession, TrainerExercise, TrainerAttempt, TrainerMessage):
        owners = set(await db.scalars(select(model.user_id)))
        assert owners == {eve_id}, model


async def test_deleting_a_session_removes_its_children_only(
    db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]
) -> None:
    uid, _ = ada
    keep, drop = await make_session(db, uid), await make_session(db, uid)
    for sid in (keep, drop):
        ex = await service.add_exercise(db, uid, sid, new_exercise())
        await service.record_attempt(db, uid, ex.id, "h7h6")
    await db.execute(delete(TrainerSession).where(TrainerSession.id == drop))
    await db.commit()
    assert await db.scalar(select(func.count()).select_from(TrainerExercise)) == 1
    assert await db.scalar(select(func.count()).select_from(TrainerAttempt)) == 1


async def test_deleting_a_game_keeps_the_exercise(
    db: AsyncSession,
    analysed_games: list[str],
    ada: object,
) -> None:
    game = await db.scalar(select(ImportedGame).limit(1))
    assert game is not None
    uid = game.user_id
    sid = await make_session(db, uid)
    ex = await service.add_exercise(
        db, uid, sid, new_exercise(source=ExerciseSource.GAME, game_id=game.id, ply=7)
    )
    assert ex.game_id == game.id
    await db.execute(delete(ImportedGame).where(ImportedGame.id == game.id))
    await db.commit()
    kept = (await service.session_detail(db, uid, sid)).exercises[0]
    assert kept.game_id is None and kept.fen == FEN and kept.id == ex.id


async def test_exercise_cannot_reference_another_users_game(
    db: AsyncSession,
    analysed_games: list[str],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    _, eve_id, _ = eve
    game_id = uuid.UUID(analysed_games[0])
    sid = await make_session(db, eve_id)
    with pytest.raises(ApiError) as error:
        await service.add_exercise(
            db, eve_id, sid, new_exercise(source=ExerciseSource.GAME, game_id=game_id)
        )
    assert error.value.code == "game_not_found"


async def test_enums_round_trip(db: AsyncSession, ada: tuple[uuid.UUID, dict[str, str]]) -> None:
    uid, _ = ada
    sid = await make_session(db, uid, "general")
    row = await db.scalar(select(TrainerSession).where(TrainerSession.id == sid))
    assert row is not None and row.mode is SessionMode.GENERAL
    await db.execute(update(TrainerSession).values(title="x"))
    assert chess.Board(FEN).turn == chess.BLACK


# --- Profile cache ----------------------------------------------------------------------------


async def test_profile_is_cached_until_the_evidence_changes(
    api: httpx.AsyncClient,
    db: AsyncSession,
    analysed_games: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    real = weakness.weakness_profile

    async def counting(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return await real(*args, **kwargs)

    monkeypatch.setattr("app.modules.trainer.profile_cache.weakness_profile", counting)
    url = "/api/v1/trainer/weaknesses"
    first = (await api.get(url)).json()
    second = (await api.get(url)).json()
    assert calls == 1 and first == second
    assert first["ready"] is True and first["analyzed_games"] == 4
    row = await db.scalar(select(TrainerProfileCache))
    assert row is not None and row.profile["analyzed_games"] == 4

    # Evidence changes (a game disappears): signature differs, profile is recomputed.
    game_id = uuid.UUID(analysed_games[0])
    await db.execute(delete(ImportedGame).where(ImportedGame.id == game_id))
    await db.commit()
    third = (await api.get(url)).json()
    assert calls == 2 and third["analyzed_games"] == 3 and third["total_games"] == 3


async def test_stale_or_foreign_cache_is_never_served(
    api: httpx.AsyncClient,
    db: AsyncSession,
    analysed_games: list[str],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    client, eve_id, _ = eve
    await api.get("/api/v1/trainer/weaknesses")
    assert (await client.get("/api/v1/trainer/weaknesses")).json()["analyzed_games"] == 0
    rows = list(await db.scalars(select(TrainerProfileCache)))
    assert {r.user_id for r in rows} == {
        await user_id(db, "player@example.com"),
        eve_id,
    }
    # A cache row stored under an older schema is ignored, not trusted.
    await db.execute(update(TrainerProfileCache).values(profile={"legacy": True}))
    await db.commit()
    assert (await api.get("/api/v1/trainer/weaknesses")).json()["analyzed_games"] == 4
