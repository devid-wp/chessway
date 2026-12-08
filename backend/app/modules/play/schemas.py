from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.play import strength as st

PresetName = Literal["beginner", "casual", "club", "advanced", "expert", "maximum"]


class GameCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: Literal["white", "black", "random"] = "white"
    # At most one of these; none means the default preset.
    preset: PresetName | None = None
    uci_elo: int | None = Field(default=None, ge=st.ELO_MIN, le=st.ELO_MAX)
    skill_level: int | None = Field(default=None, ge=st.SKILL_MIN, le=st.SKILL_MAX)

    @model_validator(mode="after")
    def _one_strength(self) -> GameCreate:
        if sum(v is not None for v in (self.preset, self.uci_elo, self.skill_level)) > 1:
            raise ValueError("Choose one of preset, uci_elo or skill_level.")
        return self


class StrengthRead(BaseModel):
    label: str
    skill_level: int
    uci_elo: int | None
    # Always true: Stockfish's strength limits are calibrations, not guarantees.
    approximate: bool = True
    note: str


Classification = Literal["best", "good", "inaccuracy", "mistake", "blunder"]


class MoveRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ply: int
    uci: str
    san: str
    color: Literal["white", "black"]
    by: Literal["user", "engine"]
    # Verified by the server's own Stockfish search (null until a move has been analysed).
    classification: Classification | None = None
    annotation: str | None = None
    symbol: str | None = None
    win_chance_loss: float | None = None


class EvaluationRead(BaseModel):
    """Latest stored evaluation, White's point of view."""

    ply: int
    cp: int | None
    mate: int | None
    white_win_chance: float
    depth: int


class GameRead(BaseModel):
    id: uuid.UUID
    status: Literal["active", "completed", "abandoned"]
    player_color: Literal["white", "black"]
    strength: StrengthRead
    engine_name: str | None
    fen: str
    turn: Literal["white", "black"]
    ply_count: int
    moves: list[MoveRead]
    evaluation: EvaluationRead | None
    # Active game and it is the opponent's turn (e.g. Black game before the first reply).
    engine_to_move: bool
    in_check: bool
    # True when it is the user's turn (the engine's turn otherwise); false once finished.
    user_to_move: bool
    # The draw the user could claim right now (threefold repetition / fifty-move rule).
    claimable_draw: Literal["threefold_repetition", "fifty_moves"] | None
    result: Literal["1-0", "0-1", "1/2-1/2"] | None
    termination: str | None
    pgn: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class GameSummary(BaseModel):
    id: uuid.UUID
    status: Literal["active", "completed", "abandoned"]
    player_color: Literal["white", "black"]
    strength_label: str
    ply_count: int
    result: Literal["1-0", "0-1", "1/2-1/2"] | None
    termination: str | None
    created_at: datetime
    updated_at: datetime


class MoveFeedback(MoveRead):
    """Verdict on the move just played, with the facts behind it."""

    win_chance_before: float
    win_chance_after: float
    best_move_san: str | None
    best_move_uci: str | None
    explanation: str | None
    reason: str | None
    evidence: str | None


class MoveSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    uci: str = Field(min_length=4, max_length=5, pattern=r"^[a-hA-H][1-8][a-hA-H][1-8][qrbnQRBN]?$")


class ProblemRead(BaseModel):
    code: str
    message: str


class MoveResult(BaseModel):
    game: GameRead
    user_move: MoveFeedback | None
    engine_move: MoveRead | None
    # Set when the opponent could not answer: the user's move is saved; retry /engine-move.
    engine_error: ProblemRead | None = None


class DrawOfferResult(BaseModel):
    accepted: bool
    message: str
    game: GameRead
