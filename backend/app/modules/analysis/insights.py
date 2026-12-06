"""Move-quality insights aggregated over the user's analysed games.

Everything here is counted from stored Stockfish analyses classified by
`annotations.py`; nothing is estimated. Until `MIN_ANALYZED_GAMES` games have a
completed analysis, no statistics are returned at all (`ready` is false), only
how many games are analysed and how many are not.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analysis.annotations import ErrorCategory, Phase
from app.modules.analysis.evaluation import ANNOTATION_KINDS, classify_moves
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.analysis.schemas import AnnotationCounts
from app.modules.games.models import ImportedGame

MIN_ANALYZED_GAMES = 3
# Newest analysed games considered (bounds the work done per request).
MAX_GAMES = 200
EXAMPLES_PER_CATEGORY = 1
MAX_BRILLIANT_EXAMPLES = 2
MIN_RECURRING_GAMES = 2
ERROR_KINDS = ("dubious", "mistake", "blunder")


class CategoryStat(BaseModel):
    category: ErrorCategory
    errors: int
    games: int


class PhaseStat(BaseModel):
    phase: Phase
    moves: int
    errors: int


class RecurringWeakness(BaseModel):
    category: ErrorCategory
    games: int
    errors: int
    game_ids: list[uuid.UUID]


class ExampleMove(BaseModel):
    game_id: uuid.UUID
    ply: int
    san: str | None
    symbol: str | None
    annotation: str
    category: ErrorCategory | None
    fen_before: str
    best_move_san: str | None
    explanation: str | None
    win_chance_loss: float
    opponent_username: str
    user_color: Literal["white", "black"]
    ended_at: datetime


class MoveInsights(BaseModel):
    total_games: int
    analyzed_games: int
    unanalyzed_games: int
    min_games: int
    ready: bool
    # Everything below is null / empty until `ready`.
    moves_analyzed: int | None = None
    counts: AnnotationCounts | None = None
    # Games whose analysis predates runner-up lines: `!`/`!!` could not be certified there.
    limited_evidence_games: int | None = None
    categories: list[CategoryStat] = []
    phases: list[PhaseStat] = []
    recurring: list[RecurringWeakness] = []
    examples: list[ExampleMove] = []


async def load_analysed_games(
    db: AsyncSession, user_id: uuid.UUID, max_games: int = MAX_GAMES
) -> tuple[int, list[tuple[GameAnalysis, ImportedGame]]]:
    """(total imported games, newest-first (deepest completed analysis, game) pairs).

    Shared by Insights and the AI Trainer so both read exactly the same evidence.
    """
    total = int(
        await db.scalar(
            select(func.count()).select_from(ImportedGame).where(ImportedGame.user_id == user_id)
        )
        or 0
    )
    rows = (
        await db.execute(
            select(GameAnalysis, ImportedGame)
            .join(ImportedGame, ImportedGame.id == GameAnalysis.game_id)
            .where(ImportedGame.user_id == user_id, GameAnalysis.status == AnalysisStatus.COMPLETED)
            .order_by(ImportedGame.ended_at.desc(), GameAnalysis.depth.desc())
            # A few depths per game at most: bounds how many stored analyses are loaded.
            .limit(max_games * 3)
        )
    ).all()
    deepest: dict[uuid.UUID, tuple[GameAnalysis, ImportedGame]] = {}
    for analysis, game in rows:
        deepest.setdefault(game.id, (analysis, game))  # rows are deepest-first per game
    analysed = [pair for pair in deepest.values() if pair[0].positions][:max_games]
    return total, analysed


async def move_insights(
    db: AsyncSession, user_id: uuid.UUID, max_games: int = MAX_GAMES
) -> MoveInsights:
    total, analysed = await load_analysed_games(db, user_id, max_games)
    result = MoveInsights(
        total_games=total,
        analyzed_games=len(analysed),
        unanalyzed_games=max(0, total - len(analysed)),
        min_games=MIN_ANALYZED_GAMES,
        ready=len(analysed) >= MIN_ANALYZED_GAMES,
    )
    if not result.ready:
        return result
    return _aggregate(result, analysed)


def _aggregate(
    result: MoveInsights, analysed: list[tuple[GameAnalysis, ImportedGame]]
) -> MoveInsights:
    counts = dict.fromkeys(ANNOTATION_KINDS, 0)
    category_errors: Counter[str] = Counter()
    category_games: defaultdict[str, set[uuid.UUID]] = defaultdict(set)
    phase_moves: Counter[str] = Counter()
    phase_errors: Counter[str] = Counter()
    candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
    brilliant: list[dict[str, Any]] = []
    limited = 0
    moves_total = 0

    for analysis, game in analysed:
        positions = analysis.positions or []
        if any(int(p.get("multipv") or 1) < 2 for p in positions if not p.get("terminal")):
            limited += 1
        for move in classify_moves(positions):
            if move["color"] != game.user_color.value:
                continue
            moves_total += 1
            if move["phase"]:
                phase_moves[move["phase"]] += 1
            kind = move["annotation"]
            if kind is None:
                continue
            counts[kind] += 1
            entry = {**move, "_game": game, "_fen": positions[move["ply"] - 1]["fen"]}
            if kind in ERROR_KINDS and move["category"]:
                category_errors[move["category"]] += 1
                category_games[move["category"]].add(game.id)
                if move["phase"]:
                    phase_errors[move["phase"]] += 1
                candidates[move["category"]].append(entry)
            elif kind == "brilliant":
                brilliant.append(entry)

    result.moves_analyzed = moves_total
    result.counts = AnnotationCounts.model_validate(counts)
    result.limited_evidence_games = limited
    result.categories = [
        CategoryStat(category=c, errors=n, games=len(category_games[c]))
        for c, n in category_errors.most_common()
    ]
    result.phases = [
        PhaseStat(phase=p, moves=phase_moves[p], errors=phase_errors[p])
        for p in ("opening", "middlegame", "endgame")
        if phase_moves[p]
    ]
    result.recurring = [
        RecurringWeakness(
            category=c,
            games=len(category_games[c]),
            errors=category_errors[c],
            game_ids=sorted(category_games[c], key=str),
        )
        for c, _ in category_errors.most_common()
        if len(category_games[c]) >= MIN_RECURRING_GAMES
    ]
    examples: list[dict[str, Any]] = []
    for category, _ in category_errors.most_common():
        worst = sorted(candidates[category], key=lambda m: m["win_chance_loss"], reverse=True)
        examples.extend(worst[:EXAMPLES_PER_CATEGORY])
    examples.extend(sorted(brilliant, key=lambda m: m["ply"])[:MAX_BRILLIANT_EXAMPLES])
    result.examples = [_example(entry) for entry in examples]
    return result


def _example(entry: dict[str, Any]) -> ExampleMove:
    game: ImportedGame = entry["_game"]
    return ExampleMove(
        game_id=game.id,
        ply=entry["ply"],
        san=entry["san"],
        symbol=entry["symbol"],
        annotation=entry["annotation"],
        category=entry["category"],
        fen_before=entry["_fen"],
        best_move_san=entry["best_move_san"],
        explanation=entry["explanation"],
        win_chance_loss=entry["win_chance_loss"],
        opponent_username=game.opponent_username,
        user_color=game.user_color.value,
        ended_at=game.ended_at,
    )
