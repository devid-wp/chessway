"""API shapes for the trainer's weakness profile."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Area = Literal["tactics", "positional", "opening", "endgame"]
Status = Literal["recurring", "moderate", "improving", "insufficient_evidence"]
Confidence = Literal["low", "medium", "high"]
Trend = Literal["improving", "steady", "unknown"]


class MomentRef(BaseModel):
    """One real position from the player's own games that supports a topic."""

    game_id: uuid.UUID
    ply: int
    san: str | None
    best_move_san: str | None
    fen_before: str
    category: str | None
    phase: str | None
    annotation: str
    win_chance_loss: float
    user_color: Literal["white", "black"]


class TopicEvidence(BaseModel):
    topic: str
    label: str
    area: Area
    status: Status
    confidence: Confidence
    # Mistakes/blunders by the player that match the topic, and in how many games.
    relevant_positions: int
    games: int
    # The player's analysed moves the topic could have applied to (the denominator).
    moves_in_scope: int
    rate_per_100_moves: float | None
    trend: Trend
    how_detected: str
    examples: list[MomentRef]


class NotAssessed(BaseModel):
    topic: str
    label: str
    area: Area
    reason: str


class OpeningHotspot(BaseModel):
    eco: str | None
    name: str
    games_played: int
    games_with_errors: int
    errors: int
    example: MomentRef


class WeaknessProfile(BaseModel):
    total_games: int
    analyzed_games: int
    min_games_required: int
    ready: bool
    moves_analyzed: int
    mistakes_considered: int
    limited_evidence_games: int
    min_depth: int | None
    # Empty until `ready`; sorted most relevant first.
    topics: list[TopicEvidence] = []
    focus: str | None = None
    opening_hotspots: list[OpeningHotspot] = []
    not_assessed: list[NotAssessed] = []
    methodology: str


# --- Sessions, exercises and attempts ----------------------------------------------------

SessionModeName = Literal["personalized", "weakness", "position", "free", "general"]
SessionStatusName = Literal["active", "completed", "abandoned"]
ExerciseStatusName = Literal["pending", "in_progress", "solved", "revealed", "skipped"]
VerdictName = Literal["best", "playable", "incorrect"]


class SessionCreate(BaseModel):
    mode: SessionModeName
    topic: str | None = None
    game_id: uuid.UUID | None = None
    title: str | None = None


class SessionRead(BaseModel):
    id: uuid.UUID
    mode: SessionModeName
    status: SessionStatusName
    topic: str | None
    title: str
    game_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    exercise_count: int
    solved_count: int


class AcceptedMove(BaseModel):
    uci: str
    san: str
    # "best" is Stockfish's first choice; "playable" is objectively fine, within 5
    # winning-chance points of it.
    tier: Literal["best", "playable"]
    win_chance_loss: float


class ExerciseEvaluation(BaseModel):
    """What Stockfish said about the position (shown only with the answer)."""

    source: Literal["live", "stored"]
    depth: int
    lines_searched: int
    best_eval: str
    best_line: list[str]
    # True/False only when at least two lines were searched; None = not certified.
    best_move_is_only_move: bool | None
    more_good_moves_may_exist: bool
    played_win_chance_loss: float | None


class ExerciseAnswer(BaseModel):
    """Only sent once the exercise is solved or revealed."""

    best_move_san: str | None
    accepted_moves: list[AcceptedMove]
    played_move_san: str | None
    evaluation: ExerciseEvaluation | None


class AttemptRead(BaseModel):
    number: int
    move_san: str
    verdict: VerdictName
    correct: bool
    win_chance_loss: float | None
    hints_before: int
    created_at: datetime


class ExerciseRead(BaseModel):
    id: uuid.UUID
    position: int
    topic: str
    # "synthetic" exercises are generated, not taken from the user's games.
    source: Literal["game", "synthetic"]
    status: ExerciseStatusName
    fen: str
    user_color: Literal["white", "black"]
    game_id: uuid.UUID | None
    ply: int | None
    engine_complete: bool
    hints_used: int
    attempt_count: int
    created_at: datetime
    completed_at: datetime | None
    attempts: list[AttemptRead]
    answer: ExerciseAnswer | None = None


class SessionDetail(SessionRead):
    exercises: list[ExerciseRead]
    # First exercise still to be solved: where a resumed session continues.
    current_exercise_id: uuid.UUID | None


class ExerciseRequest(BaseModel):
    """Ask for the next exercise of a session.

    Personalized and weakness sessions always use real positions from the user's games.
    `revise` deliberately repeats positions already solved. Position sessions take either
    `fen` (synthetic) or `game_id` + `ply` (a real position: the one before that move).
    """

    revise: bool = False
    fen: str | None = None
    game_id: uuid.UUID | None = None
    ply: int | None = None


class MoveSubmission(BaseModel):
    move: str  # UCI, e.g. "e2e4" or "e7e8q"
    reasoning: str | None = None


class AttemptResult(BaseModel):
    exercise: ExerciseRead
    attempt: AttemptRead
    solved: bool
    # False once the exercise is finished; otherwise the user can think again or ask for a hint.
    can_retry: bool
