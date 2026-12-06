"""Pydantic request/response schemas for engine analysis."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.analysis.annotations import Annotation, ErrorCategory, Phase
from app.modules.analysis.evaluation import annotation_counts, classify_moves, summarize
from app.modules.analysis.models import AnalysisStatus, GameAnalysis


class EngineInfo(BaseModel):
    available: bool
    default_depth: int
    min_depth: int
    max_depth: int


class AnalysisRequest(BaseModel):
    depth: int | None = Field(default=None, ge=1, le=99)


class PositionRead(BaseModel):
    """Engine output for one position. Scores are from White's point of view."""

    ply: int
    fen: str
    turn: Literal["white", "black"]
    move_san: str | None
    move_uci: str | None
    cp: int | None
    mate: int | None
    terminal: str | None
    best_move_uci: str | None
    best_move_san: str | None
    pv: list[str]
    depth: int
    # Runner-up line (MultiPV); absent from analyses stored before it was recorded.
    multipv: int | None = None
    alt_move_uci: str | None = None
    alt_move_san: str | None = None
    alt_cp: int | None = None
    alt_mate: int | None = None


class MoveRead(BaseModel):
    ply: int
    san: str | None
    uci: str | None
    color: Literal["white", "black"]
    win_chance_before: float
    win_chance_after: float
    win_chance_loss: float
    classification: Literal["best", "good", "inaccuracy", "mistake", "blunder"]
    best_move_san: str | None
    best_move_uci: str | None
    # Traditional annotation (see annotations.py); null for unremarkable moves.
    annotation: Annotation | None = None
    symbol: str | None = None
    # Why there is (or is no) annotation: a stable code, e.g. "loss", "forced".
    reason: str = "no_claim"
    explanation: str | None = None
    # "limited": data to certify positive annotations was missing (e.g. one engine line).
    evidence: Literal["full", "limited"] = "full"
    # Net material (pawns) the mover is still down after the engine's line, if a sacrifice.
    sacrifice: int | None = None
    category: ErrorCategory | None = None
    phase: Phase | None = None
    alt_move_san: str | None = None


class MistakeCounts(BaseModel):
    inaccuracy: int
    mistake: int
    blunder: int


class AnnotationCounts(BaseModel):
    brilliant: int
    good: int
    interesting: int
    dubious: int
    mistake: int
    blunder: int


class AnalysisRead(BaseModel):
    id: uuid.UUID
    status: AnalysisStatus
    depth: int
    engine: str | None
    positions_done: int
    positions_total: int
    error: str | None
    requested_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    # Present only when status is "completed".
    positions: list[PositionRead] | None = None
    moves: list[MoveRead] | None = None
    summary: dict[Literal["white", "black"], MistakeCounts] | None = None
    annotations: dict[Literal["white", "black"], AnnotationCounts] | None = None
    # False when the stored analysis has no runner-up lines: `!` and `!!` can't be certified.
    complete_for_annotations: bool | None = None

    @classmethod
    def from_analysis(cls, analysis: GameAnalysis) -> AnalysisRead:
        read = cls(
            id=analysis.id,
            status=analysis.status,
            depth=analysis.depth,
            engine=analysis.engine,
            positions_done=analysis.positions_done,
            positions_total=analysis.positions_total,
            error=analysis.error,
            requested_at=analysis.requested_at,
            started_at=analysis.started_at,
            completed_at=analysis.completed_at,
        )
        if analysis.status is AnalysisStatus.COMPLETED and analysis.positions is not None:
            moves = classify_moves(analysis.positions)
            read.positions = [PositionRead.model_validate(p) for p in analysis.positions]
            read.moves = [MoveRead.model_validate(m) for m in moves]
            read.annotations = {
                side: AnnotationCounts.model_validate(counts)
                for side, counts in annotation_counts(moves).items()
            }
            read.complete_for_annotations = all(
                int(p.get("multipv") or 1) >= 2 for p in analysis.positions if not p.get("terminal")
            )
            read.summary = {
                side: MistakeCounts.model_validate(counts)
                for side, counts in summarize(moves).items()
            }
        return read


class AnalysisState(BaseModel):
    engine: EngineInfo
    analysis: AnalysisRead | None
