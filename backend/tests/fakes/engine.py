"""Deterministic stand-in for Stockfish (no binary needed in tests)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import chess

from app.modules.analysis.engine import PositionAnalyzer, pv_san, terminal_evaluation


@dataclass
class FakeEngine:
    """Scores every position as material balance (White's view) in centipawns.

    `scores` overrides the score for given plies; `gate`, when set, makes the
    engine wait before finishing (to observe a running analysis).
    """

    scores: dict[str, int] = field(default_factory=dict)
    # Runner-up score (White's view) by FEN; default: same as the best line (no gap).
    alt_scores: dict[str, int] = field(default_factory=dict)
    evaluated: int = 0
    candidate_calls: int = 0
    opened: int = 0
    gate: asyncio.Event | None = None
    fail: bool = False
    # Opponent moves: scripted reply (UCI) by FEN, else the first legal move by UCI.
    replies: dict[str, str] = field(default_factory=dict)
    play_calls: list[dict[str, Any]] = field(default_factory=list)
    fail_play: bool = False

    def score(self, board: chess.Board) -> int:
        """White-POV score of a position: an override, else the material balance."""
        return self.scores.get(
            board.fen(),
            sum(
                VALUES.get(piece.piece_type, 0) * (1 if piece.color == chess.WHITE else -1)
                for piece in board.piece_map().values()
            ),
        )

    @asynccontextmanager
    async def factory(self) -> AsyncIterator[PositionAnalyzer]:
        self.opened += 1
        yield _Analyzer(self)


VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300, chess.ROOK: 500, chess.QUEEN: 900}


class _Analyzer:
    name = "FakeFish 1"

    def __init__(self, owner: FakeEngine) -> None:
        self._owner = owner

    async def evaluate(self, board: chess.Board, depth: int) -> dict[str, Any]:
        owner = self._owner
        if owner.fail:
            raise RuntimeError("engine crashed")
        if owner.gate is not None:
            await owner.gate.wait()
        owner.evaluated += 1
        terminal = terminal_evaluation(board)
        if terminal is not None:
            return {**terminal, "best_move_uci": None, "best_move_san": None, "pv": [], "depth": 0}
        cp = owner.score(board)
        ordered = sorted(board.legal_moves, key=lambda m: m.uci())
        best = ordered[0]
        alt = ordered[1] if len(ordered) > 1 else None
        return {
            "multipv": 2,
            "alt_move_uci": alt.uci() if alt else None,
            "alt_move_san": board.san(alt) if alt else None,
            "alt_cp": owner.alt_scores.get(board.fen(), cp) if alt else None,
            "alt_mate": None,
            "cp": cp,
            "mate": None,
            "terminal": None,
            "best_move_uci": best.uci(),
            "best_move_san": board.san(best),
            "pv": pv_san(board, [best]),
            "depth": depth,
        }

    async def candidates(self, board: chess.Board, depth: int, lines: int) -> list[dict[str, Any]]:
        """Each legal move scored as the position after it (see `FakeEngine.score`).

        Best first for the side to move; ties broken by UCI so results are deterministic.
        `fail` and `gate` behave as in `evaluate`; `candidate_calls` counts the searches.
        """
        owner = self._owner
        if owner.fail:
            raise RuntimeError("engine crashed")
        if owner.gate is not None:
            await owner.gate.wait()
        owner.candidate_calls += 1
        if terminal_evaluation(board) is not None:
            return []
        scored: list[tuple[chess.Move, int | None, int | None]] = []
        for move in board.legal_moves:
            after = board.copy(stack=False)
            after.push(move)
            terminal = terminal_evaluation(after)
            if terminal is not None and terminal["mate"] == 0:
                # The searched line mates in 1 for the mover (White's view: +1 / -1).
                scored.append((move, None, 1 if board.turn == chess.WHITE else -1))
            elif terminal is not None:
                scored.append((move, terminal["cp"], None))
            else:
                scored.append((move, owner.score(after), None))
        sign = 1 if board.turn == chess.WHITE else -1

        def key(item: tuple[chess.Move, int | None, int | None]) -> tuple[int, str]:
            move, cp, mate = item
            value = 100_000 if mate is not None else (cp or 0)
            return (-sign * value if mate is None else -100_000, move.uci())

        scored.sort(key=key)
        return [
            {
                "move_uci": move.uci(),
                "move_san": board.san(move),
                "cp": cp,
                "mate": mate,
                "pv": pv_san(board, [move]),
                "depth": depth,
            }
            for move, cp, mate in scored[: max(1, lines)]
        ]

    async def play(
        self, board: chess.Board, *, skill_level: int, uci_elo: int | None, move_time_ms: int
    ) -> dict[str, Any]:
        owner = self._owner
        if owner.fail or owner.fail_play:
            raise RuntimeError("engine crashed")
        owner.play_calls.append(
            {
                "fen": board.fen(),
                "skill_level": skill_level,
                "uci_elo": uci_elo,
                "move_time_ms": move_time_ms,
            }
        )
        uci = owner.replies.get(board.fen()) or sorted(m.uci() for m in board.legal_moves)[0]
        return {"move_uci": uci, "move_san": board.san(chess.Move.from_uci(uci)), "time_ms": 1}
