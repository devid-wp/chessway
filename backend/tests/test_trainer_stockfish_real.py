"""REAL Stockfish (no FakeEngine): the engine calls and certification the trainer relies on.

Skipped, explicitly, when no Stockfish binary is installed. Depth is kept low so the file runs
in a few seconds; assertions are on facts that do not depend on search noise (mates, a free
queen) rather than on exact scores.
"""

from __future__ import annotations

import shutil

import chess
import pytest

from app.modules.analysis.engine import EngineUnavailableError, stockfish_factory
from app.modules.analysis.service import AnalysisManager
from app.modules.trainer import certify as c
from app.modules.trainer.general_positions import GENERAL_POSITIONS
from tests.conftest import make_settings

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(shutil.which("stockfish") is None, reason="Stockfish is not installed"),
]

DEPTH = 12


def test_every_curated_position_is_legal_and_playable() -> None:
    for position in GENERAL_POSITIONS:
        board = chess.Board(position.fen)
        assert board.is_valid(), position.key
        assert any(board.legal_moves) and not board.is_game_over(), position.key


async def test_candidates_returns_distinct_ranked_lines() -> None:
    async with stockfish_factory(make_settings())() as engine:
        board = chess.Board()
        lines = await engine.candidates(board, DEPTH, 4)
    assert len(lines) == 4
    assert len({line["move_uci"] for line in lines}) == 4
    assert all(chess.Move.from_uci(line["move_uci"]) in board.legal_moves for line in lines)
    scores = [line["cp"] for line in lines]
    assert all(s is not None and abs(s) < 150 for s in scores)
    assert scores == sorted(scores, reverse=True)  # best first for White
    assert all(line["depth"] >= DEPTH for line in lines) and all(line["pv"] for line in lines)
    # A finished game has nothing to search.
    async with stockfish_factory(make_settings())() as engine:
        mated = chess.Board("R5k1/5ppp/8/8/8/8/8/4K3 b - - 0 1")
        assert await engine.candidates(mated, DEPTH, 4) == []


@pytest.mark.parametrize(
    ("key", "best_san", "unique"),
    [
        ("loose_queen", "Rxd5", True),
        ("loose_knight", "Rxc5", True),
        ("back_rank", "Ra8#", True),
        ("queen_mate", "Qg8#", None),
        ("royal_fork", "Nc7+", True),
    ],
)
async def test_curated_positions_are_certified_by_stockfish(
    key: str, best_san: str, unique: bool | None
) -> None:
    position = next(p for p in GENERAL_POSITIONS if p.key == key)
    board = chess.Board(position.fen)
    async with stockfish_factory(make_settings())() as engine:
        lines = await engine.candidates(board, DEPTH, c.SEARCH_LINES)
    cert = c.certify(board, lines, source="live")
    assert cert is not None
    assert cert.best_san == best_san
    assert cert.accepted[0]["tier"] == "best"
    assert all(m["tier"] == "playable" for m in cert.accepted[1:])
    if unique is not None:
        assert cert.unique_certified is unique
    assert len(cert.accepted) <= c.MAX_ACCEPTED


async def test_manager_checks_a_move_the_certification_did_not_list() -> None:
    manager = AnalysisManager(session_factory=None, settings=make_settings())  # type: ignore[arg-type]
    board = chess.Board()
    lines = await manager.candidates(board, DEPTH, c.SEARCH_LINES)
    cert = c.certify(board, lines, source="live")
    assert cert is not None
    # The opening position has several objectively fine moves: more than one is accepted,
    # and only the engine's first choice is labelled best.
    assert len(cert.accepted) >= 2 and not cert.unique_certified
    assert [m["tier"] for m in cert.accepted] == ["best"] + ["playable"] * (len(cert.accepted) - 1)
    # 1.Nf3 is a fine opening move whether or not it was among the four lines searched.
    after = chess.Board()
    after.push_san("Nf3")
    scored = await manager.evaluate_position(after, DEPTH)
    tier, loss = c.judge_unlisted(
        board, cert.facts, {"cp": scored["cp"], "mate": scored["mate"], "turn": scored["turn"]}
    )
    assert tier == "playable" and loss <= c.PLAYABLE_MAX_LOSS
    # A queen blunder in a won position is measured as such, not waved through.
    position = next(p for p in GENERAL_POSITIONS if p.key == "loose_queen")
    start = chess.Board(position.fen)
    best = c.certify(start, await manager.candidates(start, DEPTH, 4), source="live")
    assert best is not None
    blunder = chess.Board(position.fen)
    blunder.push_san("Ke2")
    result = await manager.evaluate_position(blunder, DEPTH)
    tier, loss = c.judge_unlisted(
        start, best.facts, {"cp": result["cp"], "mate": result["mate"], "turn": result["turn"]}
    )
    assert tier is None and loss > 40


async def test_checkmating_move_is_recognised_through_the_engine() -> None:
    manager = AnalysisManager(session_factory=None, settings=make_settings())  # type: ignore[arg-type]
    position = next(p for p in GENERAL_POSITIONS if p.key == "back_rank")
    board = chess.Board(position.fen)
    cert = c.certify(board, await manager.candidates(board, DEPTH, 4), source="live")
    assert cert is not None
    mate = chess.Board(position.fen)
    mate.push_san("Ra8#")
    scored = await manager.evaluate_position(mate, DEPTH)
    assert scored["terminal"] == "checkmate" and scored["turn"] == "black"
    tier, loss = c.judge_unlisted(
        board, cert.facts, {"cp": scored["cp"], "mate": scored["mate"], "turn": scored["turn"]}
    )
    assert tier == "playable" and loss == 0.0


async def test_missing_binary_is_reported_as_engine_unavailable() -> None:
    manager = AnalysisManager(
        session_factory=None,  # type: ignore[arg-type]
        settings=make_settings(stockfish_path="/nonexistent/stockfish"),
    )
    assert manager.engine_available is False
    with pytest.raises(EngineUnavailableError):
        await manager.candidates(chess.Board(), DEPTH, 4)
    with pytest.raises(EngineUnavailableError):
        await manager.evaluate_position(chess.Board(), DEPTH)
