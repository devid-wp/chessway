"""Pydantic request/response schemas for imported games."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, computed_field

from app.modules.chesscom.parsing import time_control_label
from app.modules.games.models import GameOutcome, GameSource, PlayerColor


class TimeClassFilter(enum.StrEnum):
    """Chess.com's time classes. Chess.com has no "classical" class: its long
    live games are `rapid` and correspondence games are `daily`."""

    BULLET = "bullet"
    BLITZ = "blitz"
    RAPID = "rapid"
    DAILY = "daily"


class GameSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: GameSource
    game_url: str
    user_color: PlayerColor
    result: GameOutcome
    opponent_username: str
    opponent_rating: int | None
    user_rating: int | None
    white_username: str
    black_username: str
    white_rating: int | None
    black_rating: int | None
    white_result: str
    black_result: str
    time_control: str
    time_class: str
    rated: bool
    started_at: datetime | None
    ended_at: datetime
    eco: str | None
    opening_name: str | None
    ply_count: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def time_control_label(self) -> str:
        return time_control_label(self.time_control)


class GamePage(BaseModel):
    items: list[GameSummary]
    total: int
    page: int
    page_size: int


class GameDetail(GameSummary):
    pgn: str
    initial_fen: str | None
    opening_url: str | None
    imported_at: datetime
