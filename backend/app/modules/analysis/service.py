"""Game analysis jobs: request, run in the background, store, reuse."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

import chess
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.jobs import BackgroundJobs
from app.db.types import utcnow
from app.modules.analysis.engine import (
    EngineFactory,
    EngineUnavailableError,
    PositionAnalyzer,
    analyse_pgn,
    game_boards,
    resolve_stockfish,
    stockfish_factory,
)
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.chesscom.importer import SessionFactory
from app.modules.games.models import ImportedGame

logger = logging.getLogger(__name__)

# Persist progress every N positions (keeps the progress bar moving without
# a commit per position).
PROGRESS_EVERY = 8
ACTIVE = (AnalysisStatus.PENDING, AnalysisStatus.RUNNING)
# One-off position searches (the trainer) must answer within this time.
POSITION_TIMEOUT_SECONDS = 30.0
T = TypeVar("T")


class AnalysisManager:
    def __init__(
        self,
        session_factory: SessionFactory,
        settings: Settings,
        engine_factory: EngineFactory | None = None,
    ) -> None:
        self._sessions = session_factory
        self.settings = settings
        self._engine_factory = engine_factory
        self._slots = asyncio.Semaphore(max(1, settings.analysis_max_concurrent))
        # Single-position searches do not queue behind whole-game analyses.
        self._position_slots = asyncio.Semaphore(max(1, settings.analysis_max_concurrent))
        self.jobs = BackgroundJobs("analysis")

    # --- Engine ------------------------------------------------------------------
    @property
    def engine_available(self) -> bool:
        return self._engine_factory is not None or resolve_stockfish(self.settings) is not None

    def _factory(self) -> EngineFactory:
        return self._engine_factory or stockfish_factory(self.settings)

    def clamp_depth(self, depth: int | None) -> int:
        s = self.settings
        requested = depth or s.analysis_default_depth
        return min(max(requested, s.analysis_min_depth), s.analysis_max_depth)

    # --- One-off position searches (AI Trainer) ------------------------------------------
    async def _on_engine(self, work: Callable[[PositionAnalyzer], Awaitable[T]]) -> T:
        """Run `work` on a short-lived engine. Every failure is `EngineUnavailableError`."""
        if not self.engine_available:
            raise EngineUnavailableError("Stockfish is not available on this server.")
        try:
            async with (
                self._position_slots,
                asyncio.timeout(POSITION_TIMEOUT_SECONDS),
                self._factory()() as analyzer,
            ):
                return await work(analyzer)
        except EngineUnavailableError:
            raise
        except TimeoutError:
            raise EngineUnavailableError("Stockfish took too long to answer.") from None
        except Exception as exc:
            logger.warning("Position search failed (%s)", type(exc).__name__)
            raise EngineUnavailableError("Stockfish could not analyse the position.") from exc

    async def run_on_engine(self, work: Callable[[PositionAnalyzer], Awaitable[T]]) -> T:
        """Several searches on ONE short-lived engine (a whole turn of a game being played)."""
        return await self._on_engine(work)

    async def candidates(self, board: chess.Board, depth: int, lines: int) -> list[dict[str, Any]]:
        """Top `lines` first moves of `board` with scores (see `PositionAnalyzer.candidates`)."""
        return await self._on_engine(lambda a: a.candidates(board, depth, lines))

    async def evaluate_position(self, board: chess.Board, depth: int) -> dict[str, Any]:
        """Score of `board` (White's view); `turn` is added so mate scores stay readable."""
        result = await self._on_engine(lambda a: a.evaluate(board, depth))
        return {**result, "turn": "white" if board.turn == chess.WHITE else "black"}

    # --- Requests ------------------------------------------------------------------
    async def request(self, db: AsyncSession, game: ImportedGame, depth: int) -> GameAnalysis:
        """Reuse a finished or running analysis at `depth`, or start one."""
        analysis = await db.scalar(
            select(GameAnalysis).where(GameAnalysis.game_id == game.id, GameAnalysis.depth == depth)
        )
        if analysis is not None:
            if analysis.status is AnalysisStatus.COMPLETED:
                return analysis
            if analysis.status in ACTIVE and self.jobs.running(analysis.id):
                return analysis
            # Failed, or orphaned by a restart: run it again.
            analysis.status = AnalysisStatus.PENDING
            analysis.error = None
            analysis.positions = None
            analysis.positions_done = 0
            analysis.requested_at = utcnow()
            analysis.started_at = analysis.completed_at = None
        else:
            analysis = GameAnalysis(
                game_id=game.id,
                depth=depth,
                status=AnalysisStatus.PENDING,
                positions_total=game.ply_count + 1,
            )
            db.add(analysis)
        try:
            await db.commit()
        except IntegrityError:  # requested twice at once: use the other request's row
            await db.rollback()
            existing = await db.scalar(
                select(GameAnalysis).where(
                    GameAnalysis.game_id == game.id, GameAnalysis.depth == depth
                )
            )
            assert existing is not None
            return existing
        analysis_id = analysis.id
        self.jobs.start(analysis_id, lambda: self.run(analysis_id))
        return analysis

    async def run(self, analysis_id: uuid.UUID) -> None:
        async with self._slots, self._sessions() as db:
            analysis = await db.get(GameAnalysis, analysis_id)
            if analysis is None or analysis.status is AnalysisStatus.COMPLETED:
                return
            game = await db.get(ImportedGame, analysis.game_id)
            if game is None:
                return
            analysis.status = AnalysisStatus.RUNNING
            analysis.started_at = utcnow()
            analysis.positions_done = 0
            try:
                analysis.positions_total = len(game_boards(game.pgn))
                await db.commit()

                async def progress(done: int) -> None:
                    if done % PROGRESS_EVERY == 0:
                        analysis.positions_done = done
                        await db.commit()

                async with self._factory()() as analyzer:
                    positions = await analyse_pgn(analyzer, game.pgn, analysis.depth, progress)
                    analysis.engine = analyzer.name
            except asyncio.CancelledError:
                await db.rollback()
                await self._fail(analysis_id, "Analysis was interrupted.")
                raise
            except EngineUnavailableError as exc:
                await db.rollback()
                await self._fail(analysis_id, str(exc))
                return
            except Exception:
                logger.exception("Analysis %s failed", analysis_id)
                await db.rollback()
                await self._fail(analysis_id, "The engine analysis failed.")
                return
            analysis.positions = positions
            analysis.positions_done = len(positions)
            analysis.status = AnalysisStatus.COMPLETED
            analysis.completed_at = utcnow()
            await db.commit()

    async def _fail(self, analysis_id: uuid.UUID, message: str) -> None:
        async with self._sessions() as db:
            await db.execute(
                update(GameAnalysis)
                .where(GameAnalysis.id == analysis_id)
                .values(status=AnalysisStatus.FAILED, error=message[:500], positions=None)
                .execution_options(synchronize_session=False)
            )
            await db.commit()

    async def fail_orphaned(self) -> int:
        """At startup: analyses left pending/running by a previous process."""
        async with self._sessions() as db:
            result = await db.execute(
                update(GameAnalysis)
                .where(GameAnalysis.status.in_(ACTIVE))
                .values(
                    status=AnalysisStatus.FAILED,
                    error="Interrupted by a server restart. Start the analysis again.",
                )
                .execution_options(synchronize_session=False)
            )
            await db.commit()
            return int(getattr(result, "rowcount", 0) or 0)

    async def shutdown(self) -> None:
        await self.jobs.shutdown()


async def current_analysis(db: AsyncSession, game_id: uuid.UUID) -> GameAnalysis | None:
    """What to show for a game: a running one, else the deepest completed, else the last failure."""
    rows = list(
        await db.scalars(
            select(GameAnalysis)
            .where(GameAnalysis.game_id == game_id)
            .order_by(GameAnalysis.requested_at.desc())
        )
    )
    for status in ACTIVE:
        for row in rows:
            if row.status is status:
                return row
    completed = [row for row in rows if row.status is AnalysisStatus.COMPLETED]
    if completed:
        return max(completed, key=lambda row: row.depth)
    return rows[0] if rows else None


async def completed_analysis(db: AsyncSession, game_id: uuid.UUID) -> GameAnalysis | None:
    return await db.scalar(
        select(GameAnalysis)
        .where(GameAnalysis.game_id == game_id, GameAnalysis.status == AnalysisStatus.COMPLETED)
        .order_by(GameAnalysis.depth.desc())
        .limit(1)
    )


_manager: AnalysisManager | None = None


def get_analysis_manager() -> AnalysisManager:
    global _manager
    if _manager is None:
        from app.db.session import SessionLocal

        _manager = AnalysisManager(SessionLocal, get_settings())
    return _manager


async def shutdown_analysis_manager() -> None:
    global _manager
    if _manager is not None:
        await _manager.shutdown()
        _manager = None
