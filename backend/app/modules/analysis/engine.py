"""Server-side Stockfish over UCI (python-chess), independent of any LLM.

The engine runs as a child process of the backend, one per game being
analysed, and is shut down when the game is done. It is never run in the
browser.
"""

from __future__ import annotations

import io
import shutil
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from typing import Any, Protocol

import chess
import chess.engine
import chess.pgn

from app.core.config import Settings

PV_MAX_PLIES = 10
# Lines per position: the best move and its runner-up. The runner-up is what lets the
# annotator tell a practically unique move from one of several equally good ones.
ALTERNATIVE_LINES = 2
# Stockfish's own defaults: no strength limit, Skill Level 20.
ELO_FULL, SKILL_FULL = 3190, 20


class EngineUnavailableError(Exception):
    """No Stockfish binary configured or it could not be started."""


class PositionAnalyzer(Protocol):
    name: str

    async def evaluate(self, board: chess.Board, depth: int) -> dict[str, Any]:
        """Score (White's view), best move and principal variation of `board`."""

    async def candidates(self, board: chess.Board, depth: int, lines: int) -> list[dict[str, Any]]:
        """The engine's best `lines` first moves, best first, each with its own score.

        Entries: `move_uci`, `move_san`, `cp`/`mate` (White's view), `pv` (SAN), `depth`.
        Empty for a finished game.
        """

    async def play(
        self, board: chess.Board, *, skill_level: int, uci_elo: int | None, move_time_ms: int
    ) -> dict[str, Any]:
        """The engine's move as an opponent of the given strength (see `StockfishAnalyzer.play`).

        Entries: `move_uci`, `move_san`, `time_ms` (measured). Analysis calls on the same
        analyzer always run at full strength, whatever was requested here.
        """


EngineFactory = Callable[[], AbstractAsyncContextManager[PositionAnalyzer]]


def resolve_stockfish(settings: Settings) -> str | None:
    if settings.stockfish_path:
        return shutil.which(settings.stockfish_path)
    return shutil.which("stockfish")


def _turn(board: chess.Board) -> str:
    return "white" if board.turn == chess.WHITE else "black"


def terminal_evaluation(board: chess.Board) -> dict[str, Any] | None:
    """Exact result of positions the engine has nothing to search in."""
    if board.is_checkmate():
        return {"cp": None, "mate": 0, "terminal": "checkmate"}
    if board.is_stalemate():
        return {"cp": 0, "mate": None, "terminal": "stalemate"}
    if board.is_insufficient_material():
        return {"cp": 0, "mate": None, "terminal": "insufficient_material"}
    return None


def pv_san(board: chess.Board, moves: list[chess.Move]) -> list[str]:
    line, sans = board.copy(stack=False), []
    for move in moves[:PV_MAX_PLIES]:
        if move not in line.legal_moves:
            break
        sans.append(line.san(move))
        line.push(move)
    return sans


class StockfishAnalyzer:
    def __init__(self, engine: chess.engine.Protocol) -> None:
        self._engine = engine
        self.name = str(engine.id.get("name", "Stockfish"))[:64]

    async def evaluate(self, board: chess.Board, depth: int) -> dict[str, Any]:
        terminal = terminal_evaluation(board)
        if terminal is not None:
            return {**terminal, "best_move_uci": None, "best_move_san": None, "pv": [], "depth": 0}
        lines = await self._engine.analyse(
            board, chess.engine.Limit(depth=depth), multipv=ALTERNATIVE_LINES
        )
        info = lines[0] if lines else {}
        score = info.get("score")
        white = score.white() if score is not None else None
        pv = list(info.get("pv") or [])
        best = pv[0] if pv and pv[0] in board.legal_moves else None
        result: dict[str, Any] = {
            "cp": white.score() if white is not None and not white.is_mate() else None,
            "mate": white.mate() if white is not None and white.is_mate() else None,
            "terminal": None,
            "best_move_uci": best.uci() if best else None,
            "best_move_san": board.san(best) if best else None,
            "pv": pv_san(board, pv),
            "depth": int(info.get("depth", depth)),
            # Lines searched (2), then the runner-up when the position has one. Older
            # analyses have no `multipv` key: they carry a single line only.
            "multipv": ALTERNATIVE_LINES,
            "alt_move_uci": None,
            "alt_move_san": None,
            "alt_cp": None,
            "alt_mate": None,
        }
        if len(lines) > 1:
            alt = lines[1]
            alt_score = alt.get("score")
            alt_white = alt_score.white() if alt_score is not None else None
            alt_pv = list(alt.get("pv") or [])
            alt_move = alt_pv[0] if alt_pv and alt_pv[0] in board.legal_moves else None
            if alt_move is not None and alt_white is not None:
                result.update(
                    alt_move_uci=alt_move.uci(),
                    alt_move_san=board.san(alt_move),
                    alt_cp=alt_white.score() if not alt_white.is_mate() else None,
                    alt_mate=alt_white.mate() if alt_white.is_mate() else None,
                )
        return result

    async def candidates(self, board: chess.Board, depth: int, lines: int) -> list[dict[str, Any]]:
        if terminal_evaluation(board) is not None:
            return []
        found = await self._engine.analyse(
            board, chess.engine.Limit(depth=depth), multipv=max(1, lines)
        )
        result: list[dict[str, Any]] = []
        for info in found:
            pv = list(info.get("pv") or [])
            if not pv or pv[0] not in board.legal_moves:
                continue
            cp, mate = _line_score(info.get("score"))
            result.append(
                {
                    "move_uci": pv[0].uci(),
                    "move_san": board.san(pv[0]),
                    "cp": cp,
                    "mate": mate,
                    "pv": pv_san(board, pv),
                    "depth": int(info.get("depth", depth)),
                }
            )
        return result

    async def play(
        self, board: chess.Board, *, skill_level: int, uci_elo: int | None, move_time_ms: int
    ) -> dict[str, Any]:
        """Choose a move with Stockfish's own strength limits, then restore full strength.

        `UCI_Elo` (with `UCI_LimitStrength`) when given, else `Skill Level`. The result is an
        approximation of that strength, never a guaranteed rating.
        """
        if terminal_evaluation(board) is not None or not any(board.legal_moves):
            raise ValueError("The game is over: the engine has no move to make.")
        limited = self._supported(
            {
                "UCI_LimitStrength": uci_elo is not None,
                "UCI_Elo": uci_elo if uci_elo is not None else ELO_FULL,
                "Skill Level": skill_level,
            }
        )
        full = self._supported({"UCI_LimitStrength": False, "Skill Level": SKILL_FULL})
        started = time.perf_counter()
        await self._engine.configure(limited)
        try:
            result = await self._engine.play(board, chess.engine.Limit(time=move_time_ms / 1000))
        finally:
            await self._engine.configure(full)
        move = result.move
        if move is None or move not in board.legal_moves:
            raise ValueError("Stockfish returned no legal move.")
        return {
            "move_uci": move.uci(),
            "move_san": board.san(move),
            "time_ms": round((time.perf_counter() - started) * 1000),
        }

    def _supported(self, options: dict[str, Any]) -> dict[str, Any]:
        return {name: value for name, value in options.items() if name in self._engine.options}


def _line_score(white: chess.engine.PovScore | None) -> tuple[int | None, int | None]:
    if white is None:
        return None, None
    pov = white.white()
    return (None, pov.mate()) if pov.is_mate() else (pov.score(), None)


def stockfish_factory(settings: Settings) -> EngineFactory:
    @asynccontextmanager
    async def open_engine() -> AsyncIterator[PositionAnalyzer]:
        path = resolve_stockfish(settings)
        if path is None:
            raise EngineUnavailableError(
                "Stockfish is not installed on the server (set STOCKFISH_PATH)."
            )
        try:
            _, engine = await chess.engine.popen_uci(path)
        except (OSError, chess.engine.EngineError) as exc:
            raise EngineUnavailableError(f"Stockfish could not be started: {exc}") from exc
        try:
            options: dict[str, int] = {}
            if "Threads" in engine.options:
                options["Threads"] = max(1, settings.analysis_threads)
            if "Hash" in engine.options:
                options["Hash"] = max(1, settings.analysis_hash_mb)
            await engine.configure(options)
            yield StockfishAnalyzer(engine)
        finally:
            with suppress(chess.engine.EngineError):
                await engine.quit()

    return open_engine


def game_boards(pgn: str) -> list[tuple[chess.Board, chess.Move | None, str | None]]:
    """Every position of the main line: (board, move that led here, its SAN)."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("The stored PGN could not be read.")
    board = game.board()
    positions: list[tuple[chess.Board, chess.Move | None, str | None]] = [
        (board.copy(), None, None)
    ]
    for move in game.mainline_moves():
        san = board.san(move)
        board.push(move)
        # Keep the move stack: the engine then knows about repetitions.
        positions.append((board.copy(), move, san))
    return positions


Progress = Callable[[int], Awaitable[None]]


async def analyse_pgn(
    analyzer: PositionAnalyzer, pgn: str, depth: int, progress: Progress | None = None
) -> list[dict[str, Any]]:
    """Evaluate the start position and the position after every move."""
    results: list[dict[str, Any]] = []
    for ply, (board, move, san) in enumerate(game_boards(pgn)):
        evaluation = await analyzer.evaluate(board, depth)
        results.append(
            {
                "ply": ply,
                "fen": board.fen(),
                "turn": _turn(board),
                "move_uci": move.uci() if move else None,
                "move_san": san,
                **evaluation,
            }
        )
        if progress is not None:
            await progress(ply + 1)
    return results
