"""Engine analysis (fake Stockfish), move classification and the AI Coach context."""

from __future__ import annotations

import asyncio
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analysis.engine import game_boards, terminal_evaluation
from app.modules.analysis.evaluation import classify, classify_moves, white_win_chance
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.analysis.service import AnalysisManager
from app.modules.chesscom.service import ImportManager
from tests.conftest import FakeGoogle, make_settings
from tests.fakes.chesscom import SCHOLARS_MATE, FakeChessCom, make_game
from tests.fakes.engine import FakeEngine
from tests.test_chesscom_import import connect, signed_in

pytestmark = pytest.mark.anyio


@pytest.fixture
async def game(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> tuple[str, dict[str, str]]:
    """A Scholar's-mate win by Ada; returns (game id, CSRF headers)."""
    fake_chesscom.add_player("ada")
    fake_chesscom.add_games(
        "ada", 2024, 1, make_game(1, moves=SCHOLARS_MATE, black_result="checkmated")
    )
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    game_id = (await api.get("/api/v1/games")).json()["items"][0]["id"]
    return game_id, headers


async def _analyse(
    api: httpx.AsyncClient, game_id: str, headers: dict[str, str], **body: Any
) -> httpx.Response:
    return await api.post(f"/api/v1/games/{game_id}/analysis", json=body, headers=headers)


async def test_analysis_runs_and_is_stored(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
) -> None:
    game_id, headers = game
    state = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()
    assert state["engine"]["available"] is True
    assert state["analysis"] is None

    started = await _analyse(api, game_id, headers, depth=12)
    assert started.status_code == 202
    assert started.json()["status"] == "pending"
    assert started.json()["positions"] is None
    await analysis_manager.jobs.wait_all()

    analysis = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()["analysis"]
    assert analysis["status"] == "completed"
    assert analysis["depth"] == 12
    assert analysis["engine"] == "FakeFish 1"
    assert analysis["positions_done"] == analysis["positions_total"] == 8
    positions = analysis["positions"]
    assert [p["ply"] for p in positions] == list(range(8))
    assert positions[0]["move_san"] is None
    assert positions[7]["move_san"] == "Qxf7#"
    assert positions[7]["terminal"] == "checkmate"
    assert positions[7]["mate"] == 0
    assert positions[0]["best_move_san"] is not None
    assert len(analysis["moves"]) == 7
    assert analysis["moves"][6]["color"] == "white"
    assert set(analysis["summary"]) == {"white", "black"}
    assert fake_engine.evaluated == 8


async def test_completed_analysis_is_reused(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
    db: AsyncSession,
) -> None:
    game_id, headers = game
    await _analyse(api, game_id, headers, depth=12)
    await analysis_manager.jobs.wait_all()
    again = await _analyse(api, game_id, headers, depth=12)
    assert again.json()["status"] == "completed"
    await analysis_manager.jobs.wait_all()
    assert fake_engine.opened == 1
    assert await db.scalar(select(func.count()).select_from(GameAnalysis)) == 1


async def test_not_reported_as_analysed_before_the_engine_finishes(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
) -> None:
    game_id, headers = game
    fake_engine.gate = asyncio.Event()
    await _analyse(api, game_id, headers)
    for _ in range(20):
        await asyncio.sleep(0.01)
    state = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()["analysis"]
    assert state["status"] in ("pending", "running")
    assert state["positions"] is None and state["moves"] is None
    context = (await api.get(f"/api/v1/coach/games/{game_id}/context")).json()
    assert context["engine"] is None

    # Requesting again while it runs doesn't start a second engine.
    assert (await _analyse(api, game_id, headers)).json()["id"] == state["id"]
    fake_engine.gate.set()
    await analysis_manager.jobs.wait_all()
    assert fake_engine.opened == 1
    final = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()["analysis"]
    assert final["status"] == "completed"


async def test_engine_failure_is_reported_and_retryable(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
) -> None:
    game_id, headers = game
    fake_engine.fail = True
    await _analyse(api, game_id, headers)
    await analysis_manager.jobs.wait_all()
    failed = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()["analysis"]
    assert failed["status"] == "failed"
    assert failed["error"] == "The engine analysis failed."
    assert failed["positions"] is None

    fake_engine.fail = False
    await _analyse(api, game_id, headers)
    await analysis_manager.jobs.wait_all()
    done = (await api.get(f"/api/v1/games/{game_id}/analysis")).json()["analysis"]
    assert done["status"] == "completed"
    assert done["id"] == failed["id"]


async def test_depth_is_clamped(
    api: httpx.AsyncClient, game: tuple[str, dict[str, str]], analysis_manager: AnalysisManager
) -> None:
    game_id, headers = game
    assert (await _analyse(api, game_id, headers, depth=99)).json()["depth"] == 24
    assert (await _analyse(api, game_id, headers, depth=1)).json()["depth"] == 8
    assert (await _analyse(api, game_id, headers)).json()["depth"] == 16
    assert (await _analyse(api, game_id, headers, depth=0)).status_code == 422
    await analysis_manager.jobs.wait_all()


async def test_without_stockfish(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    session_factory: Any,
) -> None:
    from app.main import app
    from app.modules.analysis.service import get_analysis_manager

    game_id, headers = game
    missing = make_settings(stockfish_path="/nonexistent/stockfish")
    app.dependency_overrides[get_analysis_manager] = lambda: AnalysisManager(
        session_factory, missing
    )
    assert (await api.get("/api/v1/analysis/engine")).json()["available"] is False
    response = await _analyse(api, game_id, headers)
    assert response.status_code == 503
    assert response.json()["code"] == "engine_unavailable"


async def test_orphaned_analyses_fail_at_startup(
    game: tuple[str, dict[str, str]], analysis_manager: AnalysisManager, db: AsyncSession
) -> None:
    game_id, _ = game
    import uuid

    db.add(GameAnalysis(game_id=uuid.UUID(game_id), depth=10, status=AnalysisStatus.RUNNING))
    await db.commit()
    assert await analysis_manager.fail_orphaned() == 1
    db.expire_all()
    row = await db.scalar(select(GameAnalysis))
    assert row is not None and row.status is AnalysisStatus.FAILED


async def test_coach_context(
    api: httpx.AsyncClient,
    game: tuple[str, dict[str, str]],
    analysis_manager: AnalysisManager,
    fake_engine: FakeEngine,
) -> None:
    game_id, headers = game
    # Tell the (material-counting) fake engine that 3...Nf6 allows a winning attack.
    after_nf6 = chess.Board()
    for san in ("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"):
        after_nf6.push_san(san)
    fake_engine.scores[after_nf6.fen()] = 1500
    before = (await api.get(f"/api/v1/coach/games/{game_id}/context")).json()
    assert before["engine"] is None
    assert before["game"]["player_color"] == "white"
    assert before["game"]["result_for_player"] == "win"
    assert before["game"]["opponent"] == {"username": "opponent", "rating": 1480}
    assert "Qxf7#" in before["game"]["pgn"]
    assert "Only cite moves" in before["rules"]

    await _analyse(api, game_id, headers)
    await analysis_manager.jobs.wait_all()
    after = (await api.get(f"/api/v1/coach/games/{game_id}/context")).json()
    engine = after["engine"]
    assert engine["name"] == "FakeFish 1"
    assert engine["scores_from"] == "white"
    assert len(engine["evaluations"]) == 8
    assert engine["evaluations"][-1]["eval"] == "checkmate"
    # Black's 3...Nf6?? allows mate: the engine (fake) flags it.
    moments = {m["played"]: m for m in engine["key_moments"]}
    assert "Nf6" in moments
    assert moments["Nf6"]["by_player"] is False
    assert moments["Nf6"]["classification"] == "blunder"


# --- Pure evaluation helpers -------------------------------------------------------
def test_win_chances() -> None:
    assert white_win_chance({"cp": 0}) == 50
    assert white_win_chance({"cp": 300}) > 75
    assert white_win_chance({"cp": -300}) < 25
    assert white_win_chance({"mate": 3}) == 100
    assert white_win_chance({"mate": -1}) == 0
    assert white_win_chance({"mate": 0, "turn": "black"}) == 100
    assert white_win_chance({"mate": 0, "turn": "white"}) == 0
    assert white_win_chance({"cp": None, "mate": None}) == 50


@pytest.mark.parametrize(
    ("loss", "best", "label"),
    [
        (0, True, "best"),
        (5, False, "good"),
        (10, False, "inaccuracy"),
        (25, False, "mistake"),
        (45, False, "blunder"),
        (45, True, "best"),
    ],
)
def test_classification(loss: float, best: bool, label: str) -> None:
    assert classify(loss, best) == label


def test_classify_moves_uses_the_movers_perspective() -> None:
    positions = [
        {"ply": 0, "turn": "white", "cp": 0, "best_move_uci": "e2e4"},
        {
            "ply": 1,
            "turn": "black",
            "cp": 20,
            "move_uci": "e2e4",
            "move_san": "e4",
            "best_move_uci": "c7c5",
        },
        # Black blunders a queen: White is now +900.
        {"ply": 2, "turn": "white", "cp": 900, "move_uci": "d8h4", "move_san": "Qh4"},
    ]
    moves = classify_moves(positions)
    assert [m["classification"] for m in moves] == ["best", "blunder"]
    assert moves[1]["color"] == "black"
    assert moves[1]["win_chance_loss"] > 30


def test_game_boards_and_terminal_positions() -> None:
    boards = game_boards(f"{SCHOLARS_MATE} 1-0")
    assert len(boards) == 8
    assert boards[0][1] is None
    assert boards[-1][2] == "Qxf7#"
    assert terminal_evaluation(boards[-1][0]) == {"cp": None, "mate": 0, "terminal": "checkmate"}
    stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert terminal_evaluation(stalemate) == {"cp": 0, "mate": None, "terminal": "stalemate"}
    assert terminal_evaluation(chess.Board()) is None
