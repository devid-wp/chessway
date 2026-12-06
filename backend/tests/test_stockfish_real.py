"""Real Stockfish (no fake engine): scores, runner-up lines and annotations on a known game.

Skipped, explicitly, when no Stockfish binary is installed.
"""

from __future__ import annotations

import shutil

import pytest

from app.modules.analysis.engine import analyse_pgn, stockfish_factory
from app.modules.analysis.evaluation import classify_moves
from tests.conftest import make_settings
from tests.fakes.chesscom import SCHOLARS_MATE

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(shutil.which("stockfish") is None, reason="Stockfish is not installed"),
]


async def test_real_engine_records_mate_scores_and_runner_up_lines() -> None:
    settings = make_settings()
    async with stockfish_factory(settings)() as engine:
        positions = await analyse_pgn(engine, f"{SCHOLARS_MATE} 1-0", 10)

    assert len(positions) == 8
    # After 3...Nf6?? White mates in one with Qxf7#: White-POV mate score +1.
    before_mate = positions[6]
    assert before_mate["turn"] == "white"
    assert before_mate["mate"] == 1
    assert before_mate["best_move_san"] == "Qxf7#"
    assert before_mate["multipv"] == 2
    assert before_mate["alt_move_san"] is not None  # a runner-up exists
    # The final position is checkmate, with no engine search.
    assert positions[7]["terminal"] == "checkmate" and positions[7]["mate"] == 0

    moves = classify_moves(positions)
    nf6 = moves[5]
    assert nf6["san"] == "Nf6" and nf6["color"] == "black"
    # Black allowed a forced mate: a blunder, read from Black's side of the board.
    assert nf6["annotation"] == "blunder"
    assert nf6["category"] == "allowed_mate"
    assert "mate in 1" in nf6["explanation"]
    # The mating move is the engine's best and is never an error.
    qxf7 = moves[6]
    assert qxf7["san"] == "Qxf7#" and qxf7["annotation"] is None
    assert qxf7["classification"] == "best"
