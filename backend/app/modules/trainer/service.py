"""Trainer sessions, exercises and attempts: persistence rules, always scoped to one user.

Every lookup filters on `user_id`, and a row that belongs to someone else is reported as
"not found" (no existence leak). The answer to an exercise (best move, accepted moves) is
only included in what is returned once the exercise is solved or revealed.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Literal

import chess
from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.core.rate_limit import TRAINER_ENGINE_PER_USER, RateLimiter
from app.db.types import utcnow
from app.modules.analysis.engine import EngineUnavailableError
from app.modules.analysis.service import AnalysisManager
from app.modules.games.service import get_game
from app.modules.trainer.certify import eval_text, judge_unlisted, side_of
from app.modules.trainer.models import (
    ExerciseSource,
    ExerciseStatus,
    MoveVerdict,
    SessionMode,
    SessionStatus,
    TrainerAttempt,
    TrainerExercise,
    TrainerSession,
)
from app.modules.trainer.schemas import (
    AcceptedMove,
    AttemptRead,
    AttemptResult,
    ExerciseAnswer,
    ExerciseEvaluation,
    ExerciseRead,
    SessionCreate,
    SessionDetail,
    SessionRead,
)
from app.modules.trainer.themes import EXERCISE_TOPICS, TOPIC_BY_ID

MAX_HINTS = 3
RECENT_SESSIONS = 10
MAX_REASONING_CHARS = 1500
OPEN_STATUSES = (ExerciseStatus.PENDING, ExerciseStatus.IN_PROGRESS)
TITLES = {
    SessionMode.PERSONALIZED: "Your personal training",
    SessionMode.WEAKNESS: "Weakness practice",
    SessionMode.POSITION: "Position review",
    SessionMode.FREE: "Ask the trainer",
    SessionMode.GENERAL: "Warm-up exercises",
}


def _not_found(what: str = "session") -> ApiError:
    return ApiError(
        status.HTTP_404_NOT_FOUND, f"trainer_{what}_not_found", f"Training {what} not found."
    )


def _check_source_allowed(mode: SessionMode, source: ExerciseSource) -> None:
    """Real positions for personalized and weakness sessions; synthetic ones only where the
    user chose them (general, position). A free conversation has no exercises."""
    allowed = {
        SessionMode.PERSONALIZED: {ExerciseSource.GAME},
        SessionMode.WEAKNESS: {ExerciseSource.GAME},
        SessionMode.GENERAL: {ExerciseSource.SYNTHETIC},
        SessionMode.POSITION: {ExerciseSource.GAME, ExerciseSource.SYNTHETIC},
        SessionMode.FREE: set(),
    }[mode]
    if source not in allowed:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "source_not_allowed",
            "This kind of session can't contain that kind of exercise.",
        )


@dataclass(slots=True)
class NewExercise:
    """What the exercise builder (phase 4) hands over to be stored."""

    topic: str
    source: ExerciseSource
    fen: str
    user_color: Literal["white", "black"]
    game_id: uuid.UUID | None = None
    ply: int | None = None
    played_move_uci: str | None = None
    played_move_san: str | None = None
    best_move_uci: str | None = None
    best_move_san: str | None = None
    # [{"uci", "san", "tier": "best" | "playable", "win_chance_loss"}]
    accepted_moves: list[dict[str, Any]] = field(default_factory=list)
    engine: dict[str, Any] | None = None
    engine_complete: bool = False


# --- Reading ------------------------------------------------------------------------------


async def get_owned_session(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, *, lock: bool = False
) -> TrainerSession:
    query = select(TrainerSession).where(
        TrainerSession.id == session_id, TrainerSession.user_id == user_id
    )
    session = await db.scalar(query.with_for_update() if lock else query)
    if session is None:
        raise _not_found()
    return session


async def get_owned_exercise(
    db: AsyncSession, user_id: uuid.UUID, exercise_id: uuid.UUID, *, lock: bool = False
) -> TrainerExercise:
    query = select(TrainerExercise).where(
        TrainerExercise.id == exercise_id, TrainerExercise.user_id == user_id
    )
    exercise = await db.scalar(query.with_for_update() if lock else query)
    if exercise is None:
        raise _not_found("exercise")
    return exercise


async def _counts(
    db: AsyncSession, session_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    if not session_ids:
        return {}
    rows = await db.execute(
        select(
            TrainerExercise.session_id,
            func.count(),
            func.count().filter(TrainerExercise.status == ExerciseStatus.SOLVED),
        )
        .where(TrainerExercise.session_id.in_(session_ids))
        .group_by(TrainerExercise.session_id)
    )
    return {sid: (total, solved) for sid, total, solved in rows.all()}


def _session_read(session: TrainerSession, counts: tuple[int, int] = (0, 0)) -> SessionRead:
    return SessionRead(
        id=session.id,
        mode=session.mode.value,
        status=session.status.value,
        topic=session.topic,
        title=session.title,
        game_id=session.game_id,
        created_at=session.created_at,
        updated_at=session.updated_at,
        completed_at=session.completed_at,
        exercise_count=counts[0],
        solved_count=counts[1],
    )


def _accepted(exercise: TrainerExercise) -> list[AcceptedMove]:
    return [
        AcceptedMove(
            uci=m["uci"],
            san=m["san"],
            tier=m["tier"],
            win_chance_loss=float(m.get("win_chance_loss") or 0.0),
        )
        for m in (exercise.accepted_moves or [])
    ]


def _evaluation(exercise: TrainerExercise) -> ExerciseEvaluation | None:
    facts = exercise.engine
    if not facts or not facts.get("best"):
        return None
    best = facts["best"]
    searched = int(facts.get("lines_searched") or 0)
    played = facts.get("played")
    return ExerciseEvaluation(
        source=facts["source"],
        depth=int(facts.get("depth") or 0),
        lines_searched=searched,
        best_eval=eval_text(best.get("cp"), best.get("mate"), exercise.user_color),  # type: ignore[arg-type]
        best_line=list(best.get("pv") or []),
        best_move_is_only_move=bool(facts["unique_certified"]) if searched >= 2 else None,
        more_good_moves_may_exist=bool(facts.get("capped")),
        played_win_chance_loss=played["win_chance_loss"] if played else None,
    )


def exercise_read(exercise: TrainerExercise, attempts: list[TrainerAttempt]) -> ExerciseRead:
    revealed = exercise.status in (ExerciseStatus.SOLVED, ExerciseStatus.REVEALED)
    return ExerciseRead(
        id=exercise.id,
        position=exercise.position,
        topic=exercise.topic,
        source=exercise.source.value,
        status=exercise.status.value,
        fen=exercise.fen,
        user_color=exercise.user_color,
        game_id=exercise.game_id,
        ply=exercise.ply,
        engine_complete=exercise.engine_complete,
        hints_used=exercise.hints_used,
        attempt_count=exercise.attempt_count,
        created_at=exercise.created_at,
        completed_at=exercise.completed_at,
        attempts=[
            AttemptRead(
                number=a.number,
                move_san=a.move_san,
                verdict=a.verdict.value,
                correct=a.correct,
                win_chance_loss=a.win_chance_loss,
                hints_before=a.hints_before,
                created_at=a.created_at,
            )
            for a in sorted(attempts, key=lambda a: a.number)
        ],
        answer=(
            ExerciseAnswer(
                best_move_san=exercise.best_move_san,
                accepted_moves=_accepted(exercise),
                played_move_san=exercise.played_move_san,
                evaluation=_evaluation(exercise),
            )
            if revealed
            else None
        ),
    )


async def read_exercise(
    db: AsyncSession, user_id: uuid.UUID, exercise_id: uuid.UUID
) -> ExerciseRead:
    exercise = await get_owned_exercise(db, user_id, exercise_id)
    attempts = list(
        await db.scalars(select(TrainerAttempt).where(TrainerAttempt.exercise_id == exercise.id))
    )
    return exercise_read(exercise, attempts)


async def session_detail(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> SessionDetail:
    session = await get_owned_session(db, user_id, session_id)
    exercises = list(
        await db.scalars(
            select(TrainerExercise)
            .where(TrainerExercise.session_id == session.id, TrainerExercise.user_id == user_id)
            .order_by(TrainerExercise.position)
        )
    )
    attempts: defaultdict[uuid.UUID, list[TrainerAttempt]] = defaultdict(list)
    if exercises:
        for attempt in await db.scalars(
            select(TrainerAttempt).where(
                TrainerAttempt.user_id == user_id,
                TrainerAttempt.exercise_id.in_([e.id for e in exercises]),
            )
        ):
            attempts[attempt.exercise_id].append(attempt)
    current = next((e.id for e in exercises if e.status in OPEN_STATUSES), None)
    solved = sum(1 for e in exercises if e.status is ExerciseStatus.SOLVED)
    return SessionDetail(
        **_session_read(session, (len(exercises), solved)).model_dump(),
        exercises=[exercise_read(e, attempts[e.id]) for e in exercises],
        current_exercise_id=current,
    )


async def recent_sessions(
    db: AsyncSession, user_id: uuid.UUID, limit: int = RECENT_SESSIONS
) -> list[SessionRead]:
    sessions = list(
        await db.scalars(
            select(TrainerSession)
            .where(TrainerSession.user_id == user_id)
            .order_by(TrainerSession.updated_at.desc())
            .limit(limit)
        )
    )
    counts = await _counts(db, [s.id for s in sessions])
    return [_session_read(s, counts.get(s.id, (0, 0))) for s in sessions]


async def resumable_session(db: AsyncSession, user_id: uuid.UUID) -> SessionDetail | None:
    """The user's most recently touched active session, if any."""
    session = await db.scalar(
        select(TrainerSession)
        .where(TrainerSession.user_id == user_id, TrainerSession.status == SessionStatus.ACTIVE)
        .order_by(TrainerSession.updated_at.desc())
        .limit(1)
    )
    return None if session is None else await session_detail(db, user_id, session.id)


# --- Writing ------------------------------------------------------------------------------


async def create_session(
    db: AsyncSession, user_id: uuid.UUID, payload: SessionCreate
) -> SessionDetail:
    if payload.topic is not None and payload.topic not in TOPIC_BY_ID:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_topic", "Unknown topic.")
    mode = SessionMode(payload.mode)
    if mode is SessionMode.WEAKNESS and payload.topic is None:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "topic_required",
            "Choose a topic to practise.",
        )
    if payload.game_id is not None and await get_game(db, user_id, payload.game_id) is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "game_not_found", "Game not found.")
    title = " ".join((payload.title or "").split())[:120] or TITLES[mode]
    now = utcnow()
    session = TrainerSession(
        user_id=user_id,
        mode=mode,
        topic=payload.topic,
        game_id=payload.game_id,
        title=title,
        created_at=now,
        updated_at=now,
    )
    db.add(session)
    await db.commit()
    return await session_detail(db, user_id, session.id)


async def add_exercise(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, new: NewExercise
) -> ExerciseRead:
    if new.topic not in EXERCISE_TOPICS:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_topic", "Unknown topic.")
    try:
        chess.Board(new.fen)
    except ValueError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_position", "Invalid position."
        ) from None
    session = await get_owned_session(db, user_id, session_id, lock=True)
    if session.status is not SessionStatus.ACTIVE:
        raise ApiError(status.HTTP_409_CONFLICT, "session_closed", "This session has ended.")
    _check_source_allowed(session.mode, new.source)
    if new.game_id is not None and await get_game(db, user_id, new.game_id) is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "game_not_found", "Game not found.")
    position = int(
        await db.scalar(
            select(func.count())
            .select_from(TrainerExercise)
            .where(TrainerExercise.session_id == session.id)
        )
        or 0
    )
    exercise = TrainerExercise(
        user_id=user_id,
        session_id=session.id,
        position=position,
        topic=new.topic,
        source=new.source,
        game_id=new.game_id,
        ply=new.ply,
        fen=new.fen,
        user_color=new.user_color,
        played_move_uci=new.played_move_uci,
        played_move_san=new.played_move_san,
        best_move_uci=new.best_move_uci,
        best_move_san=new.best_move_san,
        accepted_moves=new.accepted_moves,
        engine=new.engine,
        engine_complete=new.engine_complete,
    )
    db.add(exercise)
    session.updated_at = utcnow()
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ApiError(
            status.HTTP_409_CONFLICT, "session_changed", "The session changed; reload it."
        ) from None
    return exercise_read(exercise, [])


@dataclass(frozen=True, slots=True)
class Judgement:
    uci: str
    san: str
    verdict: MoveVerdict
    win_chance_loss: float | None

    @property
    def correct(self) -> bool:
        return self.verdict is not MoveVerdict.INCORRECT


def judge_move(exercise: TrainerExercise, move_uci: str) -> Judgement:
    """Judge a move from the exercise's stored engine facts.

    Any legal move is accepted as an attempt; it is "correct" only when it is one of the
    moves certified at creation. A different legal move is never rejected as illegal: it is
    simply not (yet) supported by the engine data. Raises `ApiError` for an illegal move.
    """
    board = chess.Board(exercise.fen)
    try:
        move = chess.Move.from_uci(move_uci)
    except ValueError:
        move = None
    if move is None or move not in board.legal_moves:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "illegal_move", "That move isn't legal here."
        )
    san = board.san(move)
    for accepted in exercise.accepted_moves or []:
        if accepted["uci"] == move.uci():
            tier = MoveVerdict.BEST if accepted["tier"] == "best" else MoveVerdict.PLAYABLE
            return Judgement(move.uci(), san, tier, accepted.get("win_chance_loss"))
    return Judgement(move.uci(), san, MoveVerdict.INCORRECT, None)


async def record_attempt(
    db: AsyncSession,
    user_id: uuid.UUID,
    exercise_id: uuid.UUID,
    move_uci: str,
    reasoning: str | None = None,
    judgement: Judgement | None = None,
) -> tuple[ExerciseRead, AttemptRead]:
    """Store an attempt. Without `judgement` only the certified moves count as correct
    (no engine involved); `submit_move` supplies an engine-checked one for other moves."""
    if reasoning is not None and len(reasoning) > MAX_REASONING_CHARS:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "reasoning_too_long",
            f"Keep your explanation under {MAX_REASONING_CHARS} characters.",
        )
    exercise = await get_owned_exercise(db, user_id, exercise_id, lock=True)
    if exercise.status not in OPEN_STATUSES:
        raise ApiError(
            status.HTTP_409_CONFLICT, "exercise_closed", "This exercise is already finished."
        )
    judgement = judgement or judge_move(exercise, move_uci)
    now = utcnow()
    attempt = TrainerAttempt(
        user_id=user_id,
        exercise_id=exercise.id,
        number=exercise.attempt_count + 1,
        topic=exercise.topic,
        move_uci=judgement.uci,
        move_san=judgement.san,
        verdict=judgement.verdict,
        correct=judgement.correct,
        win_chance_loss=judgement.win_chance_loss,
        hints_before=exercise.hints_used,
        reasoning=(reasoning or "").strip() or None,
        created_at=now,
    )
    exercise.attempt_count += 1
    if judgement.correct:
        exercise.status = ExerciseStatus.SOLVED
        exercise.completed_at = now
    else:
        exercise.status = ExerciseStatus.IN_PROGRESS
    db.add(attempt)
    await _touch_session(db, user_id, exercise.session_id, now)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ApiError(
            status.HTTP_409_CONFLICT, "attempt_conflict", "Another move was just recorded."
        ) from None
    attempts = list(
        await db.scalars(select(TrainerAttempt).where(TrainerAttempt.exercise_id == exercise.id))
    )
    return exercise_read(exercise, attempts), _attempt_read(attempt)


def _attempt_read(a: TrainerAttempt) -> AttemptRead:
    return AttemptRead(
        number=a.number,
        move_san=a.move_san,
        verdict=a.verdict.value,
        correct=a.correct,
        win_chance_loss=a.win_chance_loss,
        hints_before=a.hints_before,
        created_at=a.created_at,
    )


async def _touch_session(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, now: Any
) -> None:
    session = await get_owned_session(db, user_id, session_id)
    session.updated_at = now


async def use_hint(db: AsyncSession, user_id: uuid.UUID, exercise_id: uuid.UUID) -> int:
    """Count one more hint (the hint text itself is produced by the trainer). Returns the total."""
    exercise = await get_owned_exercise(db, user_id, exercise_id, lock=True)
    if exercise.status not in OPEN_STATUSES:
        raise ApiError(
            status.HTTP_409_CONFLICT, "exercise_closed", "This exercise is already finished."
        )
    if exercise.hints_used >= MAX_HINTS:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "no_more_hints",
            "You've used all the hints. Ask for the answer or try a move.",
        )
    exercise.hints_used += 1
    if exercise.status is ExerciseStatus.PENDING:
        exercise.status = ExerciseStatus.IN_PROGRESS
    await _touch_session(db, user_id, exercise.session_id, utcnow())
    await db.commit()
    return exercise.hints_used


async def close_exercise(
    db: AsyncSession,
    user_id: uuid.UUID,
    exercise_id: uuid.UUID,
    outcome: Literal["revealed", "skipped"],
) -> ExerciseRead:
    exercise = await get_owned_exercise(db, user_id, exercise_id, lock=True)
    if exercise.status not in OPEN_STATUSES:
        raise ApiError(
            status.HTTP_409_CONFLICT, "exercise_closed", "This exercise is already finished."
        )
    exercise.status = ExerciseStatus(outcome)
    exercise.completed_at = utcnow()
    await _touch_session(db, user_id, exercise.session_id, exercise.completed_at)
    await db.commit()
    attempts = list(
        await db.scalars(select(TrainerAttempt).where(TrainerAttempt.exercise_id == exercise.id))
    )
    return exercise_read(exercise, attempts)


async def end_session(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    outcome: Literal["completed", "abandoned"],
) -> SessionDetail:
    session = await get_owned_session(db, user_id, session_id, lock=True)
    if session.status is SessionStatus.ACTIVE:
        session.status = SessionStatus(outcome)
        session.completed_at = session.updated_at = utcnow()
        await db.commit()
    return await session_detail(db, user_id, session.id)


# --- Engine-backed moves --------------------------------------------------------------------


def engine_unavailable() -> ApiError:
    return ApiError(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "engine_unavailable",
        "Stockfish isn't available right now, so your move couldn't be checked. "
        "Nothing was recorded; please try again in a moment.",
    )


def enforce_engine_limit(limiter: RateLimiter, user_id: uuid.UUID) -> None:
    """Budget for Stockfish searches started on behalf of the user (hit once per search)."""
    key = str(user_id)
    wait = limiter.retry_after(TRAINER_ENGINE_PER_USER, key)
    if wait is not None:
        raise ApiError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "trainer_rate_limited",
            "You're moving very quickly. Take a breath and try again.",
            headers={"Retry-After": str(wait)},
        )
    limiter.hit(TRAINER_ENGINE_PER_USER, key)


async def submit_move(
    db: AsyncSession,
    user_id: uuid.UUID,
    exercise_id: uuid.UUID,
    move_uci: str,
    reasoning: str | None,
    *,
    manager: AnalysisManager,
    limiter: RateLimiter,
) -> AttemptResult:
    """Judge and record a move.

    Certified moves are judged from the stored engine facts. The original mistake is
    judged from its recorded loss. Any other legal move is scored by Stockfish on the
    position after it, so a good move the certification did not list is accepted as
    `playable`, never rejected for differing from the engine's first choice. If Stockfish
    cannot answer, nothing is recorded (503).
    """
    exercise = await get_owned_exercise(db, user_id, exercise_id)
    if exercise.status not in OPEN_STATUSES:
        raise ApiError(
            status.HTTP_409_CONFLICT, "exercise_closed", "This exercise is already finished."
        )
    judgement = judge_move(exercise, move_uci)  # raises for illegal moves
    facts = exercise.engine or {}
    played = facts.get("played")
    if judgement.verdict is MoveVerdict.INCORRECT:
        if played and played["uci"] == judgement.uci:
            judgement = Judgement(
                judgement.uci, judgement.san, MoveVerdict.INCORRECT, played["win_chance_loss"]
            )
        elif facts.get("best"):
            board = chess.Board(exercise.fen)
            board.push(chess.Move.from_uci(judgement.uci))
            enforce_engine_limit(limiter, user_id)
            try:
                after = await manager.evaluate_position(
                    board, manager.clamp_depth(int(facts.get("depth") or 0) or None)
                )
            except EngineUnavailableError:
                raise engine_unavailable() from None
            tier, loss = judge_unlisted(
                chess.Board(exercise.fen),
                facts,
                {"cp": after.get("cp"), "mate": after.get("mate"), "turn": side_of(board)},
            )
            verdict = MoveVerdict.PLAYABLE if tier == "playable" else MoveVerdict.INCORRECT
            judgement = Judgement(judgement.uci, judgement.san, verdict, loss)
        else:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "exercise_not_certified",
                "This exercise has no engine data, so moves can't be judged.",
            )
    exercise_view, attempt = await record_attempt(
        db, user_id, exercise_id, move_uci, reasoning, judgement
    )
    return AttemptResult(
        exercise=exercise_view,
        attempt=attempt,
        solved=attempt.correct,
        can_retry=exercise_view.status in ("pending", "in_progress"),
    )
