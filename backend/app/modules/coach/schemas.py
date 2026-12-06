"""Pydantic request/response schemas for the coach module."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.modules.coach.models import MessageRole
from app.modules.coach.prompts import Intent

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class CoachStatus(BaseModel):
    """Whether questions can be answered at all (never exposes the key or the prompt)."""

    configured: bool
    questions_per_minute: int
    questions_per_hour: int
    max_message_chars: int


class SessionCreate(BaseModel):
    title: Title | None = None


class SessionRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    game_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class MessageRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    role: MessageRole
    content: str
    ply: int | None
    engine_depth: int | None
    created_at: datetime


class SessionDetail(SessionRead):
    messages: list[MessageRead]


class AskRequest(BaseModel):
    # The configured limit (COACH_MAX_MESSAGE_CHARS) is enforced by the service.
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    # The board position (half-moves played) the player is looking at.
    ply: Annotated[int, Field(ge=0, le=2000)]
    intent: Intent | None = None


class AskResponse(BaseModel):
    session: SessionRead
    user_message: MessageRead
    assistant_message: MessageRead
    grounded: Literal["engine", "none"]
