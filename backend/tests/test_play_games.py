"""Play & Learn, phase A: game lifecycle, rules, ownership, persistence."""

from __future__ import annotations

import uuid
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.play import rules, service
from app.modules.play import strength as st
from app.modules.play.models import PlayGame, PlayResult, PlayStatus, Termination
from tests.conftest import login, register

pytestmark = pytest.mark.anyio
API = "/api/v1/play/games"


async def csrf(api: httpx.AsyncClient) -> dict[str, str]:
    from tests.conftest import csrf_headers

    return await csrf_headers(api)


@pytest.fixture
async def ada(api: httpx.AsyncClient) -> dict[str, str]:
    assert (await register(api)).status_code == 201
    return await csrf(api)


async def create(api: httpx.AsyncClient, headers: dict[str, str], **body: Any) -> httpx.Response:
    return await api.post(API, json=body, headers=headers)


async def switch_user(api: httpx.AsyncClient, email: str, username: str) -> dict[str, str]:
    await api.post("/api/v1/auth/logout", headers=await csrf(api))
    api.cookies.clear()
    assert (await register(api, email=email, username=username)).status_code == 201
    return await csrf(api)


# --- Creation ------------------------------------------------------------------
async def test_create_as_white_with_default_strength(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    response = await create(api, ada)
    assert response.status_code == 201, response.text
    game = response.json()
    assert game["status"] == "active"
    assert game["player_color"] == "white"
    assert game["fen"] == chess.STARTING_FEN
    assert game["user_to_move"] is True
    assert game["moves"] == []
    assert game["strength"]["label"] == "Casual"
    assert game["strength"]["uci_elo"] == 1400
    assert game["strength"]["approximate"] is True


async def test_black_game_starts_with_the_engine_to_move(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game = (await create(api, ada, color="black")).json()
    assert game["player_color"] == "black"
    assert game["turn"] == "white"
    assert game["user_to_move"] is False


async def test_random_color_is_one_of_the_two(api: httpx.AsyncClient, ada: dict[str, str]) -> None:
    game = (await create(api, ada, color="random")).json()
    assert game["player_color"] in {"white", "black"}


@pytest.mark.parametrize(
    ("body", "elo", "skill"),
    [
        ({"preset": "beginner"}, None, 2),
        ({"preset": "maximum"}, None, 20),
        ({"uci_elo": 2000}, 2000, 20),
        ({"skill_level": 5}, None, 5),
    ],
)
async def test_strength_choices_map_to_stockfish_controls(
    api: httpx.AsyncClient, ada: dict[str, str], body: dict[str, Any], elo: int | None, skill: int
) -> None:
    game = (await create(api, ada, **body)).json()
    assert (game["strength"]["uci_elo"], game["strength"]["skill_level"]) == (elo, skill)
    assert (
        "approximate" in game["strength"]["note"]
        or "Not tied" in game["strength"]["note"]
        or ("full strength" in game["strength"]["note"])
    )


@pytest.mark.parametrize(
    "body",
    [
        {"uci_elo": 1000},
        {"uci_elo": 3500},
        {"skill_level": 21},
        {"preset": "godlike"},
        {"color": "green"},
        {"preset": "club", "uci_elo": 1800},
        {"fen": "8/8/8/8/8/8/8/K6k w - - 0 1"},  # the client cannot choose the position
    ],
)
async def test_invalid_creation_is_rejected(
    api: httpx.AsyncClient, ada: dict[str, str], body: dict[str, Any]
) -> None:
    assert (await create(api, ada, **body)).status_code == 422


async def test_creation_requires_login_and_csrf(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    assert (await api.post(API, json={})).status_code in {401, 403}
    api.cookies.clear()
    assert (await api.post(API, json={}, headers=ada)).status_code == 401


# --- One active game, resume -----------------------------------------------------
async def test_second_active_game_is_refused_until_the_first_ends(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    first = (await create(api, ada)).json()
    second = await create(api, ada)
    assert second.status_code == 409
    assert second.json()["code"] == "active_game_exists"

    resumed = (await api.get(f"{API}/active")).json()
    assert resumed["id"] == first["id"]

    assert (await api.post(f"{API}/{first['id']}/resign", headers=ada)).status_code == 200
    assert (await api.get(f"{API}/active")).json() is None
    assert (await create(api, ada, color="black")).status_code == 201


async def test_resumption_returns_the_stored_state(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game = (await create(api, ada)).json()
    async with session_factory() as db:
        row = await db.get(PlayGame, uuid.UUID(game["id"]))
        assert row is not None
        board = service.board_of(row)
        for uci, by in (("e2e4", "user"), ("e7e5", "engine"), ("g1f3", "user")):
            service.record_move(row, board, chess.Move.from_uci(uci), by)
        await service.commit(db, row)
    api.cookies.clear()  # a fresh browser session
    await login(api)
    resumed = (await api.get(f"{API}/active")).json()
    assert [m["san"] for m in resumed["moves"]] == ["e4", "e5", "Nf3"]
    assert resumed["ply_count"] == 3
    assert resumed["turn"] == "black"
    assert resumed["fen"].startswith("rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b")


# --- Ownership -------------------------------------------------------------------
async def test_games_are_invisible_to_other_users(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game = (await create(api, ada)).json()
    bob = await switch_user(api, "bob@example.com", "bob")
    assert (await api.get(f"{API}/{game['id']}")).status_code == 404
    assert (await api.post(f"{API}/{game['id']}/resign", headers=bob)).status_code == 404
    assert (await api.post(f"{API}/{game['id']}/claim-draw", headers=bob)).status_code == 404
    assert (await api.get(API)).json() == []
    assert (await api.get(f"{API}/active")).json() is None
    # Bob can start his own game while Ada's is active.
    assert (await create(api, bob)).status_code == 201


async def test_unknown_game_is_404(api: httpx.AsyncClient, ada: dict[str, str]) -> None:
    assert (await api.get(f"{API}/{uuid.uuid4()}")).status_code == 404


async def test_listing_is_newest_first_and_summarised(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    first = (await create(api, ada)).json()
    await api.post(f"{API}/{first['id']}/resign", headers=ada)
    second = (await create(api, ada, color="black")).json()
    listed = (await api.get(API)).json()
    assert [g["id"] for g in listed] == [second["id"], first["id"]]
    assert listed[1]["result"] == "0-1"
    assert "moves" not in listed[0]


# --- Resign / draw ------------------------------------------------------------------
@pytest.mark.parametrize(("color", "result"), [("white", "0-1"), ("black", "1-0")])
async def test_resigning_loses_for_the_user(
    api: httpx.AsyncClient, ada: dict[str, str], color: str, result: str
) -> None:
    game = (await create(api, ada, color=color)).json()
    done = (await api.post(f"{API}/{game['id']}/resign", headers=ada)).json()
    assert done["status"] == "completed"
    assert (done["result"], done["termination"]) == (result, "resignation")
    assert done["completed_at"] is not None
    assert done["user_to_move"] is False
    assert f'[Result "{result}"]' in done["pgn"]


async def test_a_finished_game_accepts_nothing_more(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game = (await create(api, ada)).json()
    await api.post(f"{API}/{game['id']}/resign", headers=ada)
    again = await api.post(f"{API}/{game['id']}/resign", headers=ada)
    assert again.status_code == 409
    assert again.json()["code"] == "game_finished"
    assert (await api.post(f"{API}/{game['id']}/claim-draw", headers=ada)).status_code == 409


async def test_draw_claim_is_refused_when_the_rules_do_not_allow_it(
    api: httpx.AsyncClient, ada: dict[str, str]
) -> None:
    game = (await create(api, ada)).json()
    response = await api.post(f"{API}/{game['id']}/claim-draw", headers=ada)
    assert response.status_code == 409
    assert response.json()["code"] == "draw_not_claimable"


async def test_threefold_repetition_can_be_claimed(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game = (await create(api, ada)).json()
    async with session_factory() as db:
        row = await db.get(PlayGame, uuid.UUID(game["id"]))
        assert row is not None
        board = service.board_of(row)
        for i, uci in enumerate(["g1f3", "g8f6", "f3g1", "f6g8"] * 2):
            service.record_move(
                row, board, chess.Move.from_uci(uci), "user" if i % 2 == 0 else "engine"
            )
        assert row.status is PlayStatus.ACTIVE  # repetition needs a claim
        await service.commit(db, row)
    state = (await api.get(f"{API}/{game['id']}")).json()
    assert state["claimable_draw"] == "threefold_repetition"
    done = (await api.post(f"{API}/{game['id']}/claim-draw", headers=ada)).json()
    assert (done["result"], done["termination"]) == ("1/2-1/2", "threefold_repetition")


# --- Rules (pure) -----------------------------------------------------------------
def test_replay_rejects_an_illegal_stored_history() -> None:
    with pytest.raises(ValueError, match="illegal"):
        rules.replay(chess.STARTING_FEN, [{"ply": 1, "uci": "e2e5"}])


@pytest.mark.parametrize("uci", ["", "zz", "e2e5", "e7e5", "e1g1", "e7e8"])
def test_illegal_or_malformed_moves_are_rejected(uci: str) -> None:
    with pytest.raises(rules.IllegalMoveError):
        rules.parse_move(chess.Board(), uci)


def test_promotion_must_name_the_piece() -> None:
    board = chess.Board("8/4P1k1/8/8/8/8/8/4K3 w - - 0 1")
    with pytest.raises(rules.IllegalMoveError):
        rules.parse_move(board, "e7e8")
    assert rules.parse_move(board, "e7e8q").promotion == chess.QUEEN
    assert rules.parse_move(board, "e7e8n").promotion == chess.KNIGHT


def test_fools_mate_is_checkmate_for_black() -> None:
    board = chess.Board()
    for uci in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        board.push_uci(uci)
    assert rules.automatic_end(board) == (PlayResult.BLACK_WIN, Termination.CHECKMATE)


def test_stalemate_and_dead_position_are_draws() -> None:
    assert rules.automatic_end(chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")) == (
        PlayResult.DRAW,
        Termination.STALEMATE,
    )
    assert rules.automatic_end(chess.Board("8/8/4k3/8/8/4K3/8/8 w - - 0 1")) == (
        PlayResult.DRAW,
        Termination.INSUFFICIENT_MATERIAL,
    )


def test_seventyfive_move_rule_is_automatic() -> None:
    board = chess.Board("8/8/4k3/8/8/4K3/R7/8 w - - 150 100")
    assert rules.automatic_end(board) == (PlayResult.DRAW, Termination.SEVENTYFIVE_MOVES)


async def test_record_move_finishes_a_checkmated_game(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    game = (await create(api, ada)).json()
    async with session_factory() as db:
        row = await db.get(PlayGame, uuid.UUID(game["id"]))
        assert row is not None
        board = service.board_of(row)
        for uci, by in [("f2f3", "user"), ("e7e5", "engine"), ("g2g4", "user"), ("d8h4", "engine")]:
            service.record_move(row, board, chess.Move.from_uci(uci), by)
        await service.commit(db, row)
    done = (await api.get(f"{API}/{game['id']}")).json()
    assert done["status"] == "completed"
    assert (done["result"], done["termination"]) == ("0-1", "checkmate")
    assert done["user_to_move"] is False
    assert "1. f3 e5 2. g4 Qh4# 0-1" in done["pgn"]


async def test_concurrent_writers_cannot_both_move(
    api: httpx.AsyncClient,
    ada: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    from app.core.errors import ApiError

    game = (await create(api, ada)).json()
    async with session_factory() as one, session_factory() as two:
        a = await one.get(PlayGame, uuid.UUID(game["id"]))
        b = await two.get(PlayGame, uuid.UUID(game["id"]))
        assert a is not None and b is not None
        for row, uci in ((a, "e2e4"), (b, "d2d4")):
            service.record_move(row, service.board_of(row), chess.Move.from_uci(uci), "user")
        await service.commit(one, a)
        with pytest.raises(ApiError) as caught:
            await service.commit(two, b)
        assert caught.value.code == "game_changed"
    assert (await api.get(f"{API}/{game['id']}")).json()["moves"][0]["uci"] == "e2e4"


def test_strength_presets_stay_inside_stockfish_limits() -> None:
    for preset in st.PRESETS.values():
        assert st.SKILL_MIN <= preset.skill_level <= st.SKILL_MAX
        assert preset.uci_elo is None or st.ELO_MIN <= preset.uci_elo <= st.ELO_MAX
