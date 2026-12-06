"""Move-quality insights: gated on enough analysed games, counted from real classified moves."""

from __future__ import annotations

from collections.abc import AsyncIterator

import chess
import httpx
import pytest

from app.main import app
from app.modules.analysis.insights import MIN_ANALYZED_GAMES
from app.modules.analysis.service import AnalysisManager
from app.modules.chesscom.service import ImportManager
from tests.conftest import FakeGoogle, csrf_headers, sign_in
from tests.fakes.chesscom import SCHOLARS_MATE, FakeChessCom, make_game
from tests.fakes.engine import FakeEngine
from tests.test_chesscom_import import connect, signed_in

pytestmark = pytest.mark.anyio

INSIGHTS = "/api/v1/insights/moves"


@pytest.fixture
async def games(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    fake_engine: FakeEngine,
) -> tuple[list[str], dict[str, str]]:
    """Four Scholar's-mate games by Ada (white); returns (game ids, CSRF headers)."""
    fake_chesscom.add_player("ada")
    for number in range(1, 5):
        fake_chesscom.add_games(
            "ada", 2024, 1, make_game(number, moves=SCHOLARS_MATE, black_result="checkmated")
        )
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    ids = [item["id"] for item in (await api.get("/api/v1/games")).json()["items"]]
    # The material-counting fake engine: tell it 1.e4 throws the game away (White's score -900).
    board = chess.Board()
    board.push_san("e4")
    fake_engine.scores[board.fen()] = -900
    return ids, headers


async def analyse(
    api: httpx.AsyncClient,
    ids: list[str],
    headers: dict[str, str],
    manager: AnalysisManager,
) -> None:
    for game_id in ids:
        response = await api.post(
            f"/api/v1/games/{game_id}/analysis", json={"depth": 12}, headers=headers
        )
        assert response.status_code == 202
    await manager.jobs.wait_all()


async def test_no_statistics_until_enough_games_are_analysed(
    api: httpx.AsyncClient,
    games: tuple[list[str], dict[str, str]],
    analysis_manager: AnalysisManager,
) -> None:
    ids, headers = games
    empty = (await api.get(INSIGHTS)).json()
    assert (empty["total_games"], empty["analyzed_games"], empty["unanalyzed_games"]) == (4, 0, 4)
    assert empty["ready"] is False

    await analyse(api, ids[: MIN_ANALYZED_GAMES - 1], headers, analysis_manager)
    some = (await api.get(INSIGHTS)).json()
    assert some["analyzed_games"] == MIN_ANALYZED_GAMES - 1
    assert some["unanalyzed_games"] == 4 - (MIN_ANALYZED_GAMES - 1)
    assert some["ready"] is False
    # Nothing statistical is exposed before there is enough real data.
    assert some["counts"] is None and some["moves_analyzed"] is None
    assert some["categories"] == some["recurring"] == some["examples"] == some["phases"] == []


async def test_counts_come_from_classified_moves_of_the_players_own_side(
    api: httpx.AsyncClient,
    games: tuple[list[str], dict[str, str]],
    analysis_manager: AnalysisManager,
) -> None:
    ids, headers = games
    await analyse(api, ids[:3], headers, analysis_manager)
    data = (await api.get(INSIGHTS)).json()
    assert data["ready"] is True
    assert (data["analyzed_games"], data["unanalyzed_games"]) == (3, 1)
    assert data["moves_analyzed"] == 12  # White's 4 moves in each of the 3 games
    # 1.e4 is White's blunder in each game; Black's mistakes are not Ada's.
    assert data["counts"]["blunder"] == 3
    assert data["counts"]["brilliant"] == 0
    category = data["categories"][0]
    assert category["errors"] == 3 and category["games"] == 3
    assert data["recurring"][0]["games"] == 3
    assert sorted(data["recurring"][0]["game_ids"]) == sorted(ids[:3])
    assert data["phases"][0]["phase"] == "opening"
    assert data["limited_evidence_games"] == 0
    example = data["examples"][0]
    assert example["san"] == "e4" and example["symbol"] == "??"
    assert example["fen_before"] == chess.STARTING_FEN
    assert example["opponent_username"] == "opponent"


async def test_other_users_games_are_not_counted(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    games: tuple[list[str], dict[str, str]],
    analysis_manager: AnalysisManager,
) -> None:
    ids, headers = games
    await analyse(api, ids, headers, analysis_manager)
    assert (await api.get(INSIGHTS)).json()["analyzed_games"] == 4
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as eve:
        await sign_in(eve, fake_google, sub="google-sub-2", email="eve@example.com")
        assert (await csrf_headers(eve))["X-CSRF-Token"]
        theirs = (await eve.get(INSIGHTS)).json()
    assert (theirs["total_games"], theirs["analyzed_games"], theirs["ready"]) == (0, 0, False)


async def test_requires_sign_in(api: httpx.AsyncClient) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as anonymous:
        assert (await anonymous.get(INSIGHTS)).status_code == 401


async def test_analysis_responses_carry_annotations_and_counts(
    api: httpx.AsyncClient,
    games: tuple[list[str], dict[str, str]],
    analysis_manager: AnalysisManager,
) -> None:
    ids, headers = games
    await analyse(api, ids[:1], headers, analysis_manager)
    analysis = (await api.get(f"/api/v1/games/{ids[0]}/analysis")).json()["analysis"]
    first = analysis["moves"][0]
    assert first["annotation"] == "blunder" and first["symbol"] == "??"
    assert "Blunder: winning chances fall" in first["explanation"]
    assert first["evidence"] == "full" and first["phase"] == "opening"
    assert analysis["annotations"]["white"]["blunder"] == 1
    assert analysis["complete_for_annotations"] is True
    assert analysis["positions"][0]["multipv"] == 2
    # Moves with nothing to say carry no annotation instead of a made-up one.
    assert analysis["moves"][-1]["annotation"] is None


async def _unused() -> AsyncIterator[None]:  # pragma: no cover
    yield
