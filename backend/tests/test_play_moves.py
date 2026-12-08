# ruff: noqa: F811
"""Play & Learn, phase B: user moves, objective analysis and the opponent's reply (FakeEngine)."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.rate_limit import PLAY_ENGINE_PER_USER, InMemoryRateLimiter
from app.modules.play.models import PlayGame
from tests.fakes.engine import FakeEngine
from tests.test_play_games import API, ada, create, csrf, switch_user  # noqa: F401

pytestmark = pytest.mark.anyio


def fen_after(*ucis: str) -> str:
    board = chess.Board()
    for uci in ucis:
        board.push_uci(uci)
    return board.fen()


async def move(
    api: httpx.AsyncClient, headers: dict[str, str], game_id: str, uci: str
) -> httpx.Response:
    return await api.post(f"{API}/{game_id}/moves", json={"uci": uci}, headers=headers)


async def new_game(api: httpx.AsyncClient, headers: dict[str, str], **body: Any) -> str:
    response = await create(api, headers, **body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def set_position(
    session_factory: async_sessionmaker[AsyncSession], game_id: str, fen: str
) -> None:
    async with session_factory() as db:
        row = await db.get(PlayGame, uuid.UUID(game_id))
        assert row is not None
        row.start_fen = row.fen = fen
        await db.commit()


# --- A normal round ----------------------------------------------------------------
async def test_user_move_is_analysed_and_the_opponent_replies(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    game_id = await new_game(api, ada)
    response = await move(api, ada, game_id, "e2e4")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["user_move"]["san"] == "e4"
    assert body["user_move"]["classification"] == "good"  # material unchanged, not Stockfish's pick
    assert body["user_move"]["best_move_san"] == "a3"  # the FakeEngine's best move
    assert body["engine_move"]["san"] == "a5" and body["engine_move"]["by"] == "engine"
    game = body["game"]
    assert [m["san"] for m in game["moves"]] == ["e4", "a5"]
    assert game["user_to_move"] is True and game["ply_count"] == 2
    assert game["evaluation"]["ply"] == 2 and game["evaluation"]["white_win_chance"] == 50.0
    assert game["engine_name"] == "FakeFish 1"

    # One engine process, three searches (start position, after e4, after a5).
    assert fake_engine.opened == 1 and fake_engine.evaluated == 3
    # The opponent used the game's strength settings (preset "casual").
    assert fake_engine.play_calls[0]["uci_elo"] == 1400
    assert fake_engine.play_calls[0]["skill_level"] == 20
    assert fake_engine.play_calls[0]["move_time_ms"] == 500

    # The next move only needs two searches: the "before" evaluation is stored.
    again = await move(api, ada, game_id, "d2d4")
    assert again.status_code == 200
    assert fake_engine.evaluated == 5 and fake_engine.opened == 2


async def test_state_survives_reloading_and_resuming(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id = await new_game(api, ada)
    await move(api, ada, game_id, "e2e4")
    resumed = (await api.get(f"{API}/active")).json()
    assert [m["classification"] for m in resumed["moves"]] == ["good", "best"]
    async with session_factory() as db:
        row = await db.get(PlayGame, uuid.UUID(game_id))
        assert row is not None
        assert [p["ply"] for p in row.positions] == [0, 1, 2]
        assert len(row.classifications) == 2
        response = row.engine_responses[0]
        assert response["ply"] == 2 and response["move_uci"] == "a7a5"
        assert response["uci_elo"] == 1400


async def test_a_blunder_is_classified_from_the_servers_own_evaluation(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.scores[fen_after("e2e4")] = -600  # Stockfish (fake) says e4 loses badly
    game_id = await new_game(api, ada)
    body = (await move(api, ada, game_id, "e2e4")).json()
    feedback = body["user_move"]
    assert feedback["classification"] == "blunder"
    assert feedback["win_chance_loss"] >= 30
    assert feedback["win_chance_before"] == 50.0
    assert feedback["win_chance_after"] < 20
    assert feedback["annotation"] == "blunder" and feedback["symbol"] == "??"
    assert body["game"]["moves"][0]["classification"] == "blunder"


async def test_playing_the_engines_best_move_is_best(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game_id = await new_game(api, ada)
    body = (await move(api, ada, game_id, "a2a3")).json()
    assert body["user_move"]["classification"] == "best"


async def test_client_cannot_supply_evaluations(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game_id = await new_game(api, ada)
    bad = await api.post(
        f"{API}/{game_id}/moves", json={"uci": "e2e4", "cp": 900, "best_move": "e2e4"}, headers=ada
    )
    assert bad.status_code == 422


# --- Colours -------------------------------------------------------------------------
async def test_black_game_waits_for_the_opponents_first_move(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    game_id = await new_game(api, ada, color="black")
    state = (await api.get(f"{API}/{game_id}")).json()
    assert state["engine_to_move"] is True and state["user_to_move"] is False

    early = await move(api, ada, game_id, "e7e5")
    assert early.status_code == 409 and early.json()["code"] == "not_your_turn"

    response = await api.post(f"{API}/{game_id}/engine-move", headers=ada)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user_move"] is None and body["engine_move"]["san"] == "a3"
    assert body["game"]["user_to_move"] is True and body["game"]["engine_to_move"] is False
    assert body["game"]["evaluation"]["ply"] == 1

    reply = await move(api, ada, game_id, "e7e5")
    assert reply.status_code == 200 and reply.json()["engine_move"] is not None


async def test_engine_move_is_refused_on_the_users_turn(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game_id = await new_game(api, ada)
    response = await api.post(f"{API}/{game_id}/engine-move", headers=ada)
    assert (response.status_code, response.json()["code"]) == (409, "not_engine_turn")


# --- Illegal moves -----------------------------------------------------------------------
@pytest.mark.parametrize("uci", ["e2e5", "e7e5", "e1g1", "a1a2"])
async def test_illegal_moves_change_nothing(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine, uci: str
) -> None:
    game_id = await new_game(api, ada)
    response = await move(api, ada, game_id, uci)
    assert (response.status_code, response.json()["code"]) == (422, "illegal_move")
    assert fake_engine.opened == 0  # no engine work for an illegal move
    assert (await api.get(f"{API}/{game_id}")).json()["ply_count"] == 0


@pytest.mark.parametrize("uci", ["", "e2", "e2e4qq", "zz99", "e2e4;"])
async def test_malformed_moves_are_rejected(
    api: httpx.AsyncClient, ada: dict[str, str], uci: str
) -> None:
    game_id = await new_game(api, ada)
    assert (await move(api, ada, game_id, uci)).status_code == 422


# --- Game endings -------------------------------------------------------------------------
async def test_user_delivers_checkmate_and_the_engine_stays_silent(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.replies[chess.STARTING_FEN] = "f2f3"
    fake_engine.replies[fen_after("f2f3", "e7e5")] = "g2g4"
    game_id = await new_game(api, ada, color="black")
    assert (await api.post(f"{API}/{game_id}/engine-move", headers=ada)).status_code == 200
    assert (await move(api, ada, game_id, "e7e5")).status_code == 200
    final = await move(api, ada, game_id, "d8h4")
    body = final.json()
    assert final.status_code == 200
    assert body["engine_move"] is None and body["engine_error"] is None
    assert (body["game"]["status"], body["game"]["result"]) == ("completed", "0-1")
    assert body["game"]["termination"] == "checkmate"
    assert body["game"]["evaluation"]["mate"] == 0
    assert len(fake_engine.play_calls) == 2  # never asked to move after the game ended

    after = await move(api, ada, game_id, "a7a6")
    assert (after.status_code, after.json()["code"]) == (409, "game_finished")
    assert (await api.post(f"{API}/{game_id}/engine-move", headers=ada)).status_code == 409


async def test_engine_delivers_checkmate(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.replies[fen_after("f2f3")] = "e7e5"
    fake_engine.replies[fen_after("f2f3", "e7e5", "g2g4")] = "d8h4"
    game_id = await new_game(api, ada)
    await move(api, ada, game_id, "f2f3")
    body = (await move(api, ada, game_id, "g2g4")).json()
    assert body["engine_move"]["san"] == "Qh4#"
    assert (body["game"]["result"], body["game"]["termination"]) == ("0-1", "checkmate")
    assert body["game"]["user_to_move"] is False


async def test_stalemate_is_a_draw(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    fake_engine: FakeEngine,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id = await new_game(api, ada)
    await set_position(session_factory, game_id, "7k/5K2/8/8/8/8/8/6Q1 w - - 0 1")
    body = (await move(api, ada, game_id, "g1g6")).json()
    assert (body["game"]["result"], body["game"]["termination"]) == ("1/2-1/2", "stalemate")
    assert body["engine_move"] is None and fake_engine.play_calls == []


async def test_capturing_the_last_piece_is_a_draw_by_insufficient_material(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id = await new_game(api, ada)
    await set_position(session_factory, game_id, "7k/8/8/8/8/8/3r4/3K4 w - - 0 1")
    body = (await move(api, ada, game_id, "d1d2")).json()
    assert body["game"]["termination"] == "insufficient_material"
    assert body["game"]["result"] == "1/2-1/2"


async def test_promotion_requires_a_piece_and_is_applied(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    fake_engine: FakeEngine,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id = await new_game(api, ada)
    await set_position(session_factory, game_id, "8/4P1k1/8/8/8/8/8/4K3 w - - 0 1")
    missing = await move(api, ada, game_id, "e7e8")
    assert (missing.status_code, missing.json()["code"]) == (422, "illegal_move")
    body = (await move(api, ada, game_id, "e7e8n")).json()
    assert body["user_move"]["san"].startswith("e8=N")
    assert chess.Board(body["game"]["fen"]).piece_at(chess.E8) == chess.Piece(
        chess.KNIGHT, chess.WHITE
    )


# --- Failures ------------------------------------------------------------------------------
async def test_analysis_failure_changes_nothing_and_is_recoverable(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    game_id = await new_game(api, ada)
    fake_engine.fail = True
    failed = await move(api, ada, game_id, "e2e4")
    assert (failed.status_code, failed.json()["code"]) == (503, "engine_unavailable")
    state = (await api.get(f"{API}/{game_id}")).json()
    assert state["ply_count"] == 0 and state["evaluation"] is None

    fake_engine.fail = False
    assert (await move(api, ada, game_id, "e2e4")).status_code == 200


async def test_opponent_failure_keeps_the_analysed_user_move(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    game_id = await new_game(api, ada)
    fake_engine.fail_play = True
    body = (await move(api, ada, game_id, "e2e4")).json()
    assert body["user_move"]["san"] == "e4" and body["engine_move"] is None
    assert body["engine_error"]["code"] == "engine_reply_failed"
    assert body["game"]["engine_to_move"] is True and body["game"]["ply_count"] == 1

    fake_engine.fail_play = False
    retry = await api.post(f"{API}/{game_id}/engine-move", headers=ada)
    assert retry.status_code == 200 and retry.json()["engine_move"]["san"] == "a5"
    # Every position is evaluated exactly once, nothing skipped.
    again = await move(api, ada, game_id, "d2d4")
    assert again.status_code == 200
    assert [m["ply"] for m in again.json()["game"]["moves"]] == [1, 2, 3, 4]


async def test_missing_evaluation_after_the_reply_is_filled_in_later(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    fake_engine: FakeEngine,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game_id = await new_game(api, ada)
    await move(api, ada, game_id, "e2e4")
    async with session_factory() as db:  # simulate a crash right after the reply
        row = await db.get(PlayGame, uuid.UUID(game_id))
        assert row is not None
        row.positions = row.positions[:2]
        row.classifications = row.classifications[:1]
        await db.commit()
    assert (await move(api, ada, game_id, "d2d4")).status_code == 200
    async with session_factory() as db:
        row = await db.get(PlayGame, uuid.UUID(game_id))
        assert row is not None
        assert [p["ply"] for p in row.positions] == [0, 1, 2, 3, 4]
        assert [c["ply"] for c in row.classifications] == [1, 2, 3, 4]


# --- Ownership, limits, concurrency ---------------------------------------------------------
async def test_other_users_cannot_play_in_the_game(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    game_id = await new_game(api, ada)
    bob = await switch_user(api, "bob@example.com", "bob")
    assert (await move(api, bob, game_id, "e2e4")).status_code == 404
    assert (await api.post(f"{API}/{game_id}/engine-move", headers=bob)).status_code == 404
    assert (await api.post(f"{API}/{game_id}/offer-draw", headers=bob)).status_code == 404
    assert fake_engine.opened == 0


async def test_moves_need_a_session_and_csrf(api: httpx.AsyncClient, ada: dict[str, str]) -> None:
    game_id = await new_game(api, ada)
    assert (await api.post(f"{API}/{game_id}/moves", json={"uci": "e2e4"})).status_code in {
        401,
        403,
    }


async def test_engine_budget_is_enforced_per_user(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    limiter: InMemoryRateLimiter,
    fake_engine: FakeEngine,
) -> None:
    game_id = await new_game(api, ada)
    user_id = (await api.get("/api/v1/auth/me")).json()["user"]["id"]
    for _ in range(PLAY_ENGINE_PER_USER.max_hits):
        limiter.hit(PLAY_ENGINE_PER_USER, user_id)
    limited = await move(api, ada, game_id, "e2e4")
    assert limited.status_code == 429 and "Retry-After" in limited.headers
    assert limited.json()["code"] == "play_rate_limited"
    assert fake_engine.opened == 0
    assert (await api.get(f"{API}/{game_id}")).json()["ply_count"] == 0


async def test_a_second_move_while_the_first_is_processing_is_refused(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    game_id = await new_game(api, ada)
    fake_engine.gate = asyncio.Event()
    first = asyncio.create_task(move(api, ada, game_id, "e2e4"))
    for _ in range(200):
        if fake_engine.opened:
            break
        await asyncio.sleep(0.01)
    busy = await move(api, ada, game_id, "d2d4")
    assert (busy.status_code, busy.json()["code"]) == (409, "game_busy")
    fake_engine.gate.set()
    assert (await first).status_code == 200
    state = (await api.get(f"{API}/{game_id}")).json()
    assert [m["san"] for m in state["moves"]] == ["e4", "a5"]


# --- Draw offers ------------------------------------------------------------------------------
async def test_opponent_declines_a_draw_in_an_equal_position(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game_id = await new_game(api, ada)
    body = (await api.post(f"{API}/{game_id}/offer-draw", headers=ada)).json()
    assert body["accepted"] is False and body["game"]["status"] == "active"
    assert (await move(api, ada, game_id, "e2e4")).status_code == 200  # game goes on


async def test_opponent_accepts_a_draw_when_it_is_worse(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.scores[chess.STARTING_FEN] = 400  # White (the user) is clearly better
    game_id = await new_game(api, ada)
    body = (await api.post(f"{API}/{game_id}/offer-draw", headers=ada)).json()
    assert body["accepted"] is True
    assert body["game"]["status"] == "completed"
    assert (body["game"]["result"], body["game"]["termination"]) == ("1/2-1/2", "draw_agreed")


async def test_opponent_declines_a_draw_when_it_is_better(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    fake_engine.scores[chess.STARTING_FEN] = -400
    game_id = await new_game(api, ada)
    body = (await api.post(f"{API}/{game_id}/offer-draw", headers=ada)).json()
    assert body["accepted"] is False and body["game"]["status"] == "active"


async def test_draw_offer_needs_the_users_turn_and_an_engine(
    api: httpx.AsyncClient, ada: dict[str, str], fake_engine: FakeEngine
) -> None:
    black = await new_game(api, ada, color="black")
    early = await api.post(f"{API}/{black}/offer-draw", headers=ada)
    assert (early.status_code, early.json()["code"]) == (409, "not_your_turn")
    await api.post(f"{API}/{black}/resign", headers=ada)
    game_id = await new_game(api, ada)
    fake_engine.fail = True
    down = await api.post(f"{API}/{game_id}/offer-draw", headers=ada)
    assert (down.status_code, down.json()["code"]) == (503, "engine_unavailable")
