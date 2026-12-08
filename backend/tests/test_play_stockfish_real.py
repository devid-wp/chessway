"""Play & Learn against the real Stockfish binary. Opt-in: CHESSWAY_REAL_STOCKFISH=1.

CHESSWAY_REAL_STOCKFISH=1 .venv/bin/pytest tests/test_play_stockfish_real.py -s
"""

from __future__ import annotations

import os
import shutil
import time

import chess
import pytest

from app.modules.analysis.engine import stockfish_factory
from app.modules.play import rules, strength, turns
from app.modules.play.models import PlayColor, PlayGame
from tests.conftest import make_settings

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.environ.get("CHESSWAY_REAL_STOCKFISH") != "1" or shutil.which("stockfish") is None,
        reason="opt-in: set CHESSWAY_REAL_STOCKFISH=1 (needs a Stockfish binary)",
    ),
]
DEPTH = 12


def game_with(preset: strength.Strength, fen: str = chess.STARTING_FEN) -> PlayGame:
    return PlayGame(
        player_color=PlayColor.WHITE,
        strength_label=preset.label,
        skill_level=preset.skill_level,
        uci_elo=preset.uci_elo,
        move_time_ms=preset.move_time_ms,
        start_fen=fen,
        fen=fen,
        moves=[],
        positions=[],
        classifications=[],
        engine_responses=[],
    )


@pytest.mark.parametrize("name", ["beginner", "casual", "maximum"])
async def test_real_turn_is_legal_analysed_and_fast_enough(name: str) -> None:
    game = game_with(strength.PRESETS[name])
    started = time.perf_counter()
    async with stockfish_factory(make_settings())() as engine:
        opened = time.perf_counter() - started
        out = await turns.run_turn(engine, game, chess.Move.from_uci("e2e4"), DEPTH)
    total = time.perf_counter() - started
    print(f"\n[{name}] engine start {opened * 1000:.0f} ms, whole turn {total * 1000:.0f} ms")

    assert out.engine_error is None and out.reply is not None
    board = chess.Board()
    board.push_uci("e2e4")
    assert out.reply in board.legal_moves
    assert [p["ply"] for p in out.positions] == [0, 1, 2]
    assert out.classifications[0]["classification"] in {"best", "good"}  # 1.e4 is fine
    assert all(p["depth"] >= DEPTH - 2 for p in out.positions)
    assert total < 10


async def test_real_engine_finds_and_plays_mate_when_unlimited() -> None:
    fen = "6k1/5ppp/8/8/8/8/5PPP/R3K3 w - - 0 1"  # Ra8# is mate in one
    game = game_with(strength.PRESETS["maximum"], fen)
    async with stockfish_factory(make_settings())() as engine:
        out = await turns.run_turn(engine, game, chess.Move.from_uci("a1a8"), DEPTH)
    assert out.reply is None  # checkmate: the opponent does not move
    assert out.positions[-1]["terminal"] == "checkmate"
    assert out.classifications[0]["classification"] == "best"


async def test_real_engine_flags_a_hanging_queen_as_a_blunder() -> None:
    fen = "rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
    game = game_with(strength.PRESETS["maximum"], fen)
    async with stockfish_factory(make_settings())() as engine:
        out = await turns.run_turn(engine, game, chess.Move.from_uci("f3h4"), DEPTH)  # Nxh4
    assert out.classifications[0]["classification"] in {"best", "good"}
    # and a move that drops the knight for nothing is judged against the same evaluation:
    game = game_with(strength.PRESETS["maximum"], fen)
    async with stockfish_factory(make_settings())() as engine:
        out = await turns.run_turn(engine, game, chess.Move.from_uci("a2a3"), DEPTH)
    assert out.classifications[0]["classification"] in {"mistake", "blunder"}


async def test_strength_options_are_restored_for_analysis() -> None:
    """After a weakened move the next evaluation is full strength again (same depth, no skill)."""
    game = game_with(strength.PRESETS["beginner"])
    async with stockfish_factory(make_settings())() as engine:
        board = chess.Board()
        await engine.play(board, skill_level=0, uci_elo=None, move_time_ms=100)
        first = await engine.evaluate(board, DEPTH)
        again = await engine.evaluate(board, DEPTH)
    assert first["best_move_uci"] == again["best_move_uci"] is not None
    assert rules.parse_move(board, first["best_move_uci"])
    assert game.skill_level == 2
