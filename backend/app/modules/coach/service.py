"""Coach conversations: persistence, grounding, limits and the OpenRouter call.

A question is answered in one pass: build verified context from the stored game and
Stockfish analysis, call the model, and only on success store the question and the
answer together. A failed model call therefore leaves the conversation untouched (the
client keeps the player's text so it can be sent again) and never stores a half answer.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.rate_limit import COACH_BURST_PER_USER, COACH_PER_USER, RateLimiter
from app.db.types import utcnow
from app.modules.analysis.insights import move_insights
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.analysis.service import completed_analysis
from app.modules.coach.context import build_position_context
from app.modules.coach.models import CoachMessage, CoachSession, MessageRole
from app.modules.coach.openrouter import CoachModel
from app.modules.coach.prompts import build_messages
from app.modules.coach.schemas import (
    AskRequest,
    AskResponse,
    MessageRead,
    SessionDetail,
    SessionRead,
)
from app.modules.games.service import get_game

DEFAULT_TITLE = "New conversation"
TITLE_CHARS = 60
# Older games considered for "recurring weaknesses" in the context (cost per question).
INSIGHT_GAMES = 20


class CoachGuard:
    """Concurrency protection for model calls, in this process.

    One question at a time per user (a double click or a second tab can't double-spend),
    and at most `max_concurrent` model calls in flight overall: beyond that a question is
    refused immediately with a retry hint instead of queueing up slow requests.
    """

    def __init__(self, max_concurrent: int) -> None:
        self._slots = asyncio.Semaphore(max(1, max_concurrent))
        self._busy: set[uuid.UUID] = set()

    @asynccontextmanager
    async def slot(self, user_id: uuid.UUID) -> AsyncIterator[None]:
        if user_id in self._busy:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "coach_busy",
                "The coach is still answering your previous question.",
            )
        if self._slots.locked():
            raise ApiError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "coach_overloaded",
                "The coach is busy with other questions. Try again in a few seconds.",
                headers={"Retry-After": "5"},
            )
        self._busy.add(user_id)
        try:
            async with self._slots:
                yield
        finally:
            self._busy.discard(user_id)


_guard: CoachGuard | None = None


def get_coach_guard() -> CoachGuard:
    global _guard
    if _guard is None:
        _guard = CoachGuard(get_settings().coach_max_concurrent)
    return _guard


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "session_not_found", "Conversation not found.")


async def get_owned_session(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> CoachSession:
    """The user's session or 404 (also for other users' sessions: no existence leak)."""
    session = await db.scalar(
        select(CoachSession).where(CoachSession.id == session_id, CoachSession.user_id == user_id)
    )
    if session is None:
        raise _not_found()
    return session


def _read(session: CoachSession, count: int) -> SessionRead:
    return SessionRead(
        id=session.id,
        game_id=session.game_id,
        title=session.title,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=count,
    )


async def _count(db: AsyncSession, session_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(CoachMessage)
            .where(CoachMessage.session_id == session_id)
        )
        or 0
    )


async def list_sessions(
    db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID
) -> list[SessionRead]:
    rows = await db.execute(
        select(CoachSession, func.count(CoachMessage.id))
        .outerjoin(CoachMessage, CoachMessage.session_id == CoachSession.id)
        .where(CoachSession.user_id == user_id, CoachSession.game_id == game_id)
        .group_by(CoachSession.id)
        .order_by(CoachSession.updated_at.desc())
    )
    return [_read(session, count) for session, count in rows.all()]


async def create_session(
    db: AsyncSession, user_id: uuid.UUID, game_id: uuid.UUID, title: str | None
) -> SessionRead:
    now = utcnow()
    session = CoachSession(
        user_id=user_id,
        game_id=game_id,
        title=title or DEFAULT_TITLE,
        created_at=now,
        updated_at=now,
    )
    db.add(session)
    await db.commit()
    return _read(session, 0)


async def session_detail(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> SessionDetail:
    session = await get_owned_session(db, user_id, session_id)
    messages = list(
        await db.scalars(
            select(CoachMessage)
            .where(CoachMessage.session_id == session.id)
            .order_by(CoachMessage.position)
        )
    )
    return SessionDetail(
        **_read(session, len(messages)).model_dump(),
        messages=[MessageRead.model_validate(m) for m in messages],
    )


async def delete_session(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    session = await get_owned_session(db, user_id, session_id)
    await db.delete(session)
    await db.commit()


def _enforce_rate_limit(limiter: RateLimiter, key: str) -> None:
    for limit in (COACH_BURST_PER_USER, COACH_PER_USER):
        wait = limiter.retry_after(limit, key)
        if wait is not None:
            raise ApiError(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "coach_rate_limited",
                "You're asking the coach very quickly. Take a moment and try again.",
                headers={"Retry-After": str(wait)},
            )


async def ask(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    payload: AskRequest,
    model: CoachModel,
    guard: CoachGuard,
    limiter: RateLimiter,
    settings: Settings,
) -> AskResponse:
    session = await get_owned_session(db, user_id, session_id)
    game_id = session.game_id
    if len(payload.content) > settings.coach_max_message_chars:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "message_too_long",
            f"Keep questions under {settings.coach_max_message_chars} characters.",
        )
    if not model.configured:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "coach_not_configured",
            "The AI coach isn't set up on this server (no OpenRouter API key).",
        )
    count = await _count(db, session_id)
    if count + 2 > settings.coach_max_messages_per_session:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "session_full",
            "This conversation is full. Start a new one to keep going.",
        )
    _enforce_rate_limit(limiter, str(user_id))

    game = await get_game(db, user_id, game_id)
    if game is None:
        raise _not_found()
    analysis = await completed_analysis(db, game.id)
    runs = [
        (row.depth, row.engine, row.completed_at)
        for row in await db.scalars(
            select(GameAnalysis)
            .where(GameAnalysis.game_id == game.id, GameAnalysis.status == AnalysisStatus.COMPLETED)
            .order_by(GameAnalysis.depth)
        )
    ]
    try:
        context = build_position_context(
            game,
            analysis,
            payload.ply,
            analysis_runs=runs,
            insights=await move_insights(db, user_id, max_games=INSIGHT_GAMES),
        )
    except ValueError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_position",
            "That position isn't part of this game.",
        ) from None
    history_rows = list(
        await db.scalars(
            select(CoachMessage)
            .where(CoachMessage.session_id == session_id)
            .order_by(CoachMessage.position.desc())
            .limit(settings.coach_history_messages)
        )
    )
    history = [{"role": m.role.value, "content": m.content} for m in reversed(history_rows)]
    messages = build_messages(context, history, payload.content, payload.intent)
    grounded = context["engine"] is not None
    depth = analysis.depth if grounded and analysis else None
    needs_title = session.title == DEFAULT_TITLE and count == 0
    # End the read transaction: the model call can take a minute and must not hold a connection.
    await db.commit()

    key = str(user_id)
    async with guard.slot(user_id):
        # Every attempt that reaches the model counts against the budget, success or not.
        limiter.hit(COACH_BURST_PER_USER, key)
        limiter.hit(COACH_PER_USER, key)
        completion = await model.complete(messages)

    session = await get_owned_session(db, user_id, session_id)
    now = utcnow()
    user_message = CoachMessage(
        session_id=session_id,
        position=count,
        role=MessageRole.USER,
        content=payload.content,
        ply=payload.ply,
        engine_depth=depth,
        created_at=now,
    )
    assistant_message = CoachMessage(
        session_id=session_id,
        position=count + 1,
        role=MessageRole.ASSISTANT,
        content=completion.text,
        ply=payload.ply,
        engine_depth=depth,
        model=completion.model[:100],
        created_at=utcnow(),
    )
    db.add_all([user_message, assistant_message])
    session.updated_at = assistant_message.created_at
    if needs_title:
        session.title = " ".join(payload.content.split())[:TITLE_CHARS]
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "conversation_changed",
            "This conversation changed while the coach was answering. Reload it and ask again.",
        ) from None
    return AskResponse(
        session=_read(session, count + 2),
        user_message=MessageRead.model_validate(user_message),
        assistant_message=MessageRead.model_validate(assistant_message),
        grounded="engine" if grounded else "none",
    )
