"""Exercise building and move checking through the API.

MOCKED: the engine here is `FakeEngine` (material counting + scripted scores), so these
tests prove the logic around Stockfish (selection, certification rules, fallbacks, failures),
not Stockfish's chess judgement. The real engine is exercised in `test_trainer_stockfish_real.py`.
"""

from __future__ import annotations

import uuid
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.core.rate_limit import TRAINER_ENGINE_PER_USER, InMemoryRateLimiter
from app.modules.analysis.models import GameAnalysis
from app.modules.games.models import ImportedGame
from app.modules.trainer import service
from app.modules.trainer.general_positions import GENERAL_POSITIONS
from app.modules.trainer.models import ExerciseSource, TrainerAttempt, TrainerExercise
from app.modules.trainer.schemas import SessionCreate
from app.modules.users.models import User
from tests import test_trainer_sessions as sessions_tests
from tests import test_trainer_weakness
from tests.conftest import csrf_headers
from tests.fakes.engine import FakeEngine

pytestmark = pytest.mark.anyio

analysed_games = test_trainer_weakness.analysed_games  # 4 games, 1.e4 is a blunder in each
ada = sessions_tests.ada  # fixtures the `eve` user depends on
eve = sessions_tests.eve

SESSIONS = "/api/v1/trainer/sessions"
TOPIC = "unnecessary_pawn_moves"  # what the fixture's 1.e4 blunders are matched to


@pytest.fixture
async def headers(api: httpx.AsyncClient, analysed_games: list[str]) -> dict[str, str]:
    return await csrf_headers(api)


async def start(
    api: httpx.AsyncClient, headers: dict[str, str], mode: str = "weakness", **extra: Any
) -> str:
    body: dict[str, Any] = {"mode": mode, **extra}
    if mode == "weakness":
        body.setdefault("topic", TOPIC)
    response = await api.post(SESSIONS, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def build(
    api: httpx.AsyncClient, headers: dict[str, str], sid: str, **body: Any
) -> httpx.Response:
    return await api.post(f"{SESSIONS}/{sid}/exercises", json=body, headers=headers)


async def move(
    api: httpx.AsyncClient, headers: dict[str, str], exercise_id: str, uci: str, **extra: Any
) -> httpx.Response:
    return await api.post(
        f"/api/v1/trainer/exercises/{exercise_id}/attempts",
        json={"move": uci, **extra},
        headers=headers,
    )


async def stored(db: AsyncSession, exercise_id: str) -> TrainerExercise:
    db.expire_all()
    row = await db.scalar(
        select(TrainerExercise).where(TrainerExercise.id == uuid.UUID(exercise_id))
    )
    assert row is not None
    return row


def after(fen: str, uci: str) -> str:
    board = chess.Board(fen)
    board.push_uci(uci)
    return board.fen()


# --- Real positions, preserved source ----------------------------------------------------


async def test_weakness_exercise_uses_a_real_position_and_keeps_its_source(
    api: httpx.AsyncClient,
    db: AsyncSession,
    headers: dict[str, str],
    analysed_games: list[str],
    fake_engine: FakeEngine,
) -> None:
    sid = await start(api, headers)
    response = await build(api, headers, sid)
    assert response.status_code == 201, response.text
    ex = response.json()
    assert ex["source"] == "game" and ex["topic"] == TOPIC
    assert ex["game_id"] in analysed_games and ex["ply"] == 1
    assert ex["fen"] == chess.STARTING_FEN and ex["user_color"] == "white"
    assert ex["engine_complete"] is True and ex["status"] == "pending"
    assert ex["answer"] is None and ex["attempts"] == []
    row = await stored(db, ex["id"])
    assert row.played_move_san == "e4" and row.source is ExerciseSource.GAME
    assert row.engine is not None and row.engine["source"] == "live"
    assert fake_engine.candidate_calls == 1
    # The response never carries the answer or the certified list.
    assert not {"best_move_san", "accepted_moves", "engine"} & set(ex)


async def test_personalized_session_follows_the_main_weakness(
    api: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    sid = await start(api, headers, "personalized")
    ex = (await build(api, headers, sid)).json()
    assert ex["topic"] == TOPIC and ex["source"] == "game"


async def test_each_request_gives_a_different_position_until_they_run_out(
    api: httpx.AsyncClient, headers: dict[str, str], analysed_games: list[str]
) -> None:
    sid = await start(api, headers)
    games = []
    for _ in analysed_games:
        response = await build(api, headers, sid)
        assert response.status_code == 201
        games.append(response.json()["game_id"])
    assert sorted(games) == sorted(analysed_games)
    exhausted = await build(api, headers, sid)
    assert exhausted.status_code == 409 and exhausted.json()["code"] == "all_practiced"


# --- Evidence and substitution -----------------------------------------------------------


async def test_no_synthetic_substitution_without_enough_games(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], analysed_games: list[str]
) -> None:
    for game_id in analysed_games[:2]:
        await db.execute(delete(ImportedGame).where(ImportedGame.id == uuid.UUID(game_id)))
    await db.commit()
    for mode in ("personalized", "weakness"):
        sid = await start(api, headers, mode)
        response = await build(api, headers, sid)
        assert response.status_code == 409
        assert response.json()["code"] == "insufficient_evidence"
        assert "3 analysed games" in response.json()["detail"]
    assert await db.scalar(select(func.count()).select_from(TrainerExercise)) == 0


async def test_topic_without_positions_is_reported_not_faked(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    sid = await start(api, headers, topic="back_rank")
    response = await build(api, headers, sid)
    assert response.status_code == 409 and response.json()["code"] == "no_positions_for_topic"
    assert await db.scalar(select(func.count()).select_from(TrainerExercise)) == 0


async def test_personalized_without_a_pattern_does_not_invent_one(
    api: httpx.AsyncClient,
    db: AsyncSession,
    headers: dict[str, str],
    analysed_games: list[str],
) -> None:
    # Four analysed games, but make two of them mistake-free in the stored analysis: two
    # mistakes are below the evidence threshold, so no weakness may be claimed.
    for game_id in analysed_games[:2]:
        row = await db.scalar(
            select(GameAnalysis).where(GameAnalysis.game_id == uuid.UUID(game_id))
        )
        assert row is not None and row.positions
        positions = [dict(p) for p in row.positions]
        positions[1]["cp"] = positions[0]["cp"]  # 1.e4 no longer loses anything
        row.positions = positions
    await db.commit()
    sid = await start(api, headers, "personalized")
    response = await build(api, headers, sid)
    assert response.status_code == 409 and response.json()["code"] == "no_recurring_weakness"
    assert await db.scalar(select(func.count()).select_from(TrainerExercise)) == 0


async def test_new_user_without_games_gets_a_clear_explanation(
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
) -> None:
    client, _, eve_headers = eve
    sid = (await client.post(SESSIONS, json={"mode": "personalized"}, headers=eve_headers)).json()[
        "id"
    ]
    response = await client.post(f"{SESSIONS}/{sid}/exercises", json={}, headers=eve_headers)
    assert response.status_code == 409 and response.json()["code"] == "insufficient_evidence"


async def test_synthetic_exercises_only_in_explicit_modes(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    # General mode: curated positions, labelled synthetic.
    general = await start(api, headers, "general")
    ex = (await build(api, headers, general)).json()
    assert ex["source"] == "synthetic" and ex["topic"] == "general_practice"
    assert ex["game_id"] is None and ex["fen"] == GENERAL_POSITIONS[0].fen
    # Position mode with a typed FEN: synthetic too.
    position = await start(api, headers, "position")
    typed = (await build(api, headers, position, fen=GENERAL_POSITIONS[2].fen)).json()
    assert typed["source"] == "synthetic" and typed["topic"] == "position_practice"
    # A free conversation has no exercises at all.
    free = await start(api, headers, "free")
    refused = await build(api, headers, free)
    assert refused.status_code == 409 and refused.json()["code"] == "session_has_no_exercises"
    # The storage layer itself refuses a synthetic exercise in a real-positions session.
    user = await db.scalar(select(User.id))
    assert user is not None
    personalized = await service.create_session(db, user, SessionCreate(mode="personalized"))
    with pytest.raises(ApiError) as error:
        await service.add_exercise(
            db, user, personalized.id, sessions_tests.new_exercise(source=ExerciseSource.SYNTHETIC)
        )
    assert error.value.code == "source_not_allowed"


async def test_invalid_or_finished_positions_are_rejected(
    api: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    sid = await start(api, headers, "position")
    mated = "R5k1/5ppp/8/8/8/8/8/4K3 b - - 0 1"  # Black is checkmated: nothing to play
    for body in ({"fen": "nonsense"}, {"fen": mated}, {}, {"game_id": str(uuid.uuid4()), "ply": 1}):
        response = await build(api, headers, sid, **body)
        assert response.status_code in (404, 422), response.text


async def test_position_from_one_of_my_games_keeps_game_and_ply(
    api: httpx.AsyncClient, headers: dict[str, str], analysed_games: list[str]
) -> None:
    sid = await start(api, headers, "position")
    response = await build(api, headers, sid, game_id=analysed_games[0], ply=2)
    assert response.status_code == 201, response.text
    ex = response.json()
    assert ex["source"] == "game" and ex["game_id"] == analysed_games[0] and ex["ply"] == 2
    assert ex["user_color"] == "black" and ex["topic"] == "position_practice"
    assert ex["fen"].startswith("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b")
    too_far = await build(api, headers, sid, game_id=analysed_games[0], ply=99)
    assert too_far.status_code == 422


async def test_general_positions_are_worked_through_without_repeats(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    sid = await start(api, headers, "general")
    seen = []
    for _ in GENERAL_POSITIONS:
        response = await build(api, headers, sid)
        assert response.status_code == 201
        seen.append(response.json()["fen"])
    assert sorted(seen) == sorted(p.fen for p in GENERAL_POSITIONS)
    assert (await build(api, headers, sid)).json()["code"] == "all_practiced"


# --- Certification and moves --------------------------------------------------------------


async def test_best_and_playable_moves_both_solve_and_are_labelled(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    row = await stored(db, ex["id"])
    # In the start position the fake engine rates the first four moves (by UCI) as equal.
    assert [m["tier"] for m in row.accepted_moves] == ["best", "playable", "playable", "playable"]
    assert row.best_move_uci == "a2a3"

    best = (await move(api, headers, ex["id"], "a2a3")).json()
    assert best["attempt"]["verdict"] == "best" and best["solved"] is True
    assert best["can_retry"] is False
    answer = best["exercise"]["answer"]
    assert [m["tier"] for m in answer["accepted_moves"]] == ["best"] + ["playable"] * 3
    assert answer["evaluation"]["source"] == "live"
    assert answer["evaluation"]["best_move_is_only_move"] is False
    assert answer["evaluation"]["more_good_moves_may_exist"] is True  # 4 of 4 searched were good

    other = (await build(api, headers, sid)).json()
    playable = (await move(api, headers, other["id"], "b1c3")).json()
    assert playable["attempt"]["verdict"] == "playable" and playable["solved"] is True
    assert playable["attempt"]["win_chance_loss"] == 0.0
    assert playable["exercise"]["answer"]["best_move_san"] == "a3"


async def test_unlisted_but_objectively_good_move_is_accepted(
    api: httpx.AsyncClient, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    before = fake_engine.evaluated
    result = (await move(api, headers, ex["id"], "g1f3", reasoning="Develop a knight")).json()
    assert fake_engine.evaluated == before + 1  # Stockfish checked it; the LLM did not
    assert result["attempt"]["verdict"] == "playable" and result["solved"] is True
    assert result["exercise"]["status"] == "solved"


async def test_incorrect_move_gets_another_chance_and_reveals_nothing(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    fake_engine.scores[after(ex["fen"], "f2f3")] = -900
    result = (await move(api, headers, ex["id"], "f2f3")).json()
    assert result["attempt"]["verdict"] == "incorrect" and result["attempt"]["correct"] is False
    assert result["attempt"]["win_chance_loss"] > 40  # measured by Stockfish, not guessed
    assert result["solved"] is False and result["can_retry"] is True
    assert result["exercise"]["status"] == "in_progress" and result["exercise"]["answer"] is None
    assert "a3" not in str(result["exercise"]["answer"])
    again = (await move(api, headers, ex["id"], "a2a4")).json()
    assert again["solved"] is True and again["attempt"]["number"] == 2


async def test_the_original_mistake_is_incorrect_without_another_search(
    api: httpx.AsyncClient, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    before = fake_engine.evaluated
    result = (await move(api, headers, ex["id"], "e2e4")).json()
    assert result["attempt"]["verdict"] == "incorrect"
    assert result["attempt"]["win_chance_loss"] > 40  # the loss recorded by the game analysis
    assert fake_engine.evaluated == before


async def test_illegal_moves_never_reach_the_engine_or_the_database(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    before = fake_engine.evaluated
    for bad in ("e2e5", "zzzz", "a1a1", "", "e7e5"):
        response = await move(api, headers, ex["id"], bad)
        assert response.status_code == 422 and response.json()["code"] == "illegal_move", bad
    assert fake_engine.evaluated == before
    assert await db.scalar(select(func.count()).select_from(TrainerAttempt)) == 0
    assert (await stored(db, ex["id"])).status.value == "pending"


async def test_unique_best_move_is_only_claimed_when_certified(
    api: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    sid = await start(api, headers, "general")
    ex = (await build(api, headers, sid)).json()  # a hanging queen: one move wins it
    assert (await move(api, headers, ex["id"], "d1d5")).json()["solved"] is True
    answer = (await api.get(f"/api/v1/trainer/exercises/{ex['id']}")).json()["answer"]
    assert answer["evaluation"]["best_move_is_only_move"] is True
    assert [m["san"] for m in answer["accepted_moves"]] == ["Rxd5"]


async def test_reveal_and_skip_close_the_exercise_on_request(
    api: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    sid = await start(api, headers)
    first = (await build(api, headers, sid)).json()
    revealed = (
        await api.post(f"/api/v1/trainer/exercises/{first['id']}/reveal", headers=headers)
    ).json()
    assert revealed["status"] == "revealed" and revealed["answer"]["best_move_san"] == "a3"
    assert (await move(api, headers, first["id"], "a2a3")).status_code == 409
    second = (await build(api, headers, sid)).json()
    skipped = (
        await api.post(f"/api/v1/trainer/exercises/{second['id']}/skip", headers=headers)
    ).json()
    assert skipped["status"] == "skipped" and skipped["answer"] is None


# --- Engine failures ---------------------------------------------------------------------


async def test_engine_down_at_attempt_time_records_nothing(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    fake_engine.fail = True
    response = await move(api, headers, ex["id"], "g1f3")  # not certified: needs a search
    assert response.status_code == 503 and response.json()["code"] == "engine_unavailable"
    assert await db.scalar(select(func.count()).select_from(TrainerAttempt)) == 0
    row = await stored(db, ex["id"])
    assert row.attempt_count == 0 and row.status.value == "pending"
    # Certified moves and the known mistake need no search, so they still work.
    assert (await move(api, headers, ex["id"], "e2e4")).json()["attempt"]["verdict"] == "incorrect"
    fake_engine.fail = False
    assert (await move(api, headers, ex["id"], "g1f3")).json()["solved"] is True


async def test_engine_down_at_creation_falls_back_to_the_stored_analysis(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.fail = True
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    assert ex["engine_complete"] is False and ex["source"] == "game"
    row = await stored(db, ex["id"])
    assert row.engine is not None and row.engine["source"] == "stored"
    assert row.engine["lines_searched"] == 2 and row.engine["depth"] == 12
    # Only what the stored analysis supports is certified: its best move and runner-up.
    assert {m["uci"] for m in row.accepted_moves} == {"a2a3", "a2a4"}
    revealed = (
        await api.post(f"/api/v1/trainer/exercises/{ex['id']}/reveal", headers=headers)
    ).json()
    evaluation = revealed["answer"]["evaluation"]
    assert evaluation["source"] == "stored" and evaluation["best_move_is_only_move"] is False
    # An uncertified move cannot be judged while the engine is down: 503, not "incorrect".
    second = (await build(api, headers, sid)).json()
    assert (await move(api, headers, second["id"], "g1f3")).status_code == 503


async def test_engine_down_and_nothing_stored_means_503_without_synthetic_fallback(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.fail = True
    general = await start(api, headers, "general")
    response = await build(api, headers, general)
    assert response.status_code == 503 and response.json()["code"] == "engine_unavailable"
    position = await start(api, headers, "position")
    assert (await build(api, headers, position, fen=GENERAL_POSITIONS[0].fen)).status_code == 503
    assert await db.scalar(select(func.count()).select_from(TrainerExercise)) == 0


async def test_a_dead_engine_is_tried_once_per_request(
    api: httpx.AsyncClient, headers: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.fail = True
    opened = fake_engine.opened
    sid = await start(api, headers)
    assert (await build(api, headers, sid)).status_code == 201  # stored fallback
    assert fake_engine.opened == opened + 1


# --- Repetition ---------------------------------------------------------------------------


async def solve_all(
    api: httpx.AsyncClient, headers: dict[str, str], sid: str, count: int
) -> list[dict[str, Any]]:
    built = []
    for _ in range(count):
        ex = (await build(api, headers, sid)).json()
        assert (await move(api, headers, ex["id"], "a2a3")).json()["solved"] is True
        built.append(ex)
    return built


async def test_solved_positions_are_not_offered_again_but_can_be_revised(
    api: httpx.AsyncClient, headers: dict[str, str], analysed_games: list[str]
) -> None:
    first = await start(api, headers)
    solved = await solve_all(api, headers, first, len(analysed_games))
    later = await start(api, headers)
    assert (await build(api, headers, later)).json()["code"] == "all_practiced"
    # Deliberate revision: the position solved longest ago comes back first, in a new session.
    revision = await build(api, headers, later, revise=True)
    assert revision.status_code == 201
    assert (revision.json()["game_id"], revision.json()["ply"]) == (solved[0]["game_id"], 1)
    assert revision.json()["id"] != solved[0]["id"]  # a fresh exercise; history is kept


async def test_nothing_to_revise_before_anything_is_solved(
    api: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    sid = await start(api, headers)
    response = await build(api, headers, sid, revise=True)
    assert response.status_code == 409 and response.json()["code"] == "nothing_to_revise"


async def test_positions_given_up_on_come_back_after_fresh_ones(
    api: httpx.AsyncClient, headers: dict[str, str], analysed_games: list[str]
) -> None:
    first = await start(api, headers)
    revealed = (await build(api, headers, first)).json()
    await api.post(f"/api/v1/trainer/exercises/{revealed['id']}/reveal", headers=headers)
    second = await start(api, headers)
    order = [(await build(api, headers, second)).json()["game_id"] for _ in analysed_games]
    assert order[-1] == revealed["game_id"]  # seen and unsolved: offered last, not dropped
    assert len(set(order)) == len(analysed_games)


# --- Isolation, limits ------------------------------------------------------------------------


async def test_other_users_cannot_build_or_answer_anything_of_mine(
    api: httpx.AsyncClient,
    analysed_games: list[str],
    eve: tuple[httpx.AsyncClient, uuid.UUID, dict[str, str]],
    fake_engine: FakeEngine,
) -> None:
    headers = await csrf_headers(api)  # after `eve` signed in: the session was renewed
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    client, _, eve_headers = eve
    calls = (fake_engine.candidate_calls, fake_engine.evaluated)
    assert (await build(client, eve_headers, sid)).status_code == 404
    assert (await move(client, eve_headers, ex["id"], "g1f3")).status_code == 404
    assert (await client.get(f"/api/v1/trainer/exercises/{ex['id']}")).status_code == 404
    for action in ("reveal", "skip"):
        response = await client.post(
            f"/api/v1/trainer/exercises/{ex['id']}/{action}", headers=eve_headers
        )
        assert response.status_code == 404
    position = await client.post(SESSIONS, json={"mode": "position"}, headers=eve_headers)
    other_game = await build(
        client, eve_headers, position.json()["id"], game_id=ex["game_id"], ply=1
    )
    assert other_game.status_code == 404
    assert (fake_engine.candidate_calls, fake_engine.evaluated) == calls


async def test_engine_searches_are_rate_limited_per_user(
    api: httpx.AsyncClient,
    db: AsyncSession,
    headers: dict[str, str],
    limiter: InMemoryRateLimiter,
    fake_engine: FakeEngine,
) -> None:
    user = await db.scalar(select(User.id))
    sid = await start(api, headers)
    ex = (await build(api, headers, sid)).json()
    for _ in range(TRAINER_ENGINE_PER_USER.max_hits):
        limiter.hit(TRAINER_ENGINE_PER_USER, str(user))
    before = (fake_engine.candidate_calls, fake_engine.evaluated)
    blocked = await move(api, headers, ex["id"], "g1f3")
    assert blocked.status_code == 429 and blocked.json()["code"] == "trainer_rate_limited"
    assert "Retry-After" in blocked.headers
    assert (await build(api, headers, sid)).status_code == 429
    assert (fake_engine.candidate_calls, fake_engine.evaluated) == before
    # Moves that need no search are not rate limited.
    assert (await move(api, headers, ex["id"], "a2a3")).status_code == 200


async def test_attempt_and_build_require_sign_in_and_csrf(
    api: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    sid = await start(api, headers)
    assert (await api.post(f"{SESSIONS}/{sid}/exercises", json={})).status_code in (401, 403)
    ex = (await build(api, headers, sid)).json()
    assert (
        await api.post(f"/api/v1/trainer/exercises/{ex['id']}/attempts", json={"move": "a2a3"})
    ).status_code in (401, 403)
