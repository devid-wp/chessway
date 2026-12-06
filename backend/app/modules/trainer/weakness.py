"""The personal weakness profile: evidence aggregated from the player's own analysed games.

Only mistakes and blunders (20+ winning-chance points lost, from `annotations.py`) played by
the user count, and a topic gets a status only when enough *distinct positions in distinct
games* back it. Below that it is reported as "insufficient evidence", never as a strength
or a weakness. Nothing here calls an engine or a model.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analysis.annotations import MIN_TRUSTED_DEPTH
from app.modules.analysis.evaluation import classify_moves
from app.modules.analysis.insights import MIN_ANALYZED_GAMES, load_analysed_games
from app.modules.analysis.models import GameAnalysis
from app.modules.games.models import ImportedGame
from app.modules.trainer.schemas import (
    Confidence,
    MomentRef,
    NotAssessed,
    OpeningHotspot,
    Status,
    TopicEvidence,
    Trend,
    WeaknessProfile,
)
from app.modules.trainer.themes import NOT_ASSESSED, TOPIC_BY_ID, TOPICS, detect_topics

MAX_GAMES = 100
# Bump whenever thresholds or detection rules change: invalidates cached profiles.
PROFILE_VERSION = 1
MISTAKE_KINDS = ("mistake", "blunder")

# --- Evidence thresholds (also returned to the client as methodology) ---------------
MIN_POSITIONS = 3  # relevant positions needed before a topic gets any status
MIN_GAMES_FOR_STATUS = 2  # ... spread over at least this many games
RECURRING_POSITIONS, RECURRING_GAMES = 5, 3
MIN_SCOPE_MOVES = 10  # opening/endgame topics need this many moves of that phase
MIN_GAMES_FOR_TREND = 6  # trends compare the older and newer half of the games
IMPROVING_MIN_OLD_POSITIONS = 3
IMPROVING_RATE_RATIO = 0.5  # newer rate must be at most half the older rate
HIGH_CONFIDENCE = (8, 5)  # (positions, games)
MEDIUM_CONFIDENCE = (4, 3)
EXAMPLES_PER_TOPIC = 3
HOTSPOT_MIN_GAMES = 2

METHODOLOGY = (
    "Counted from the mistakes (?) and blunders (??) you made in your analysed Chess.com games, "
    "as classified from stored Stockfish evaluations. Each topic is matched from Stockfish's "
    "best move, its line, and the board. A topic is only called a weakness when "
    f"at least {MIN_POSITIONS} positions in {MIN_GAMES_FOR_STATUS} games match; it is "
    f"'recurring' from {RECURRING_POSITIONS} positions in {RECURRING_GAMES} games. "
    "Confidence rises with positions and games and is capped at low when the analysis depth "
    f"is below {MIN_TRUSTED_DEPTH}. 'Improving' needs at least {MIN_GAMES_FOR_TREND} analysed "
    "games and a rate in the newer half at most half of the older half's."
)


@dataclass(slots=True)
class Moment:
    """One mistake with the topics it matched (also the source of trainer exercises)."""

    game_id: uuid.UUID
    ply: int
    san: str | None
    best_move_san: str | None
    best_move_uci: str | None
    uci: str | None
    fen_before: str
    category: str | None
    phase: str | None
    annotation: str
    win_chance_loss: float
    win_chance_before: float
    user_color: str
    ended_at: datetime
    topics: list[str]
    # The stored engine position before the move (scores, best move, runner-up, depth).
    before: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GameStats:
    game_id: uuid.UUID
    ended_at: datetime
    eco: str | None
    opening_name: str | None
    moves: dict[str, int] = field(default_factory=lambda: {"all": 0, "opening": 0, "endgame": 0})


def collect(
    analysed: list[tuple[GameAnalysis, ImportedGame]],
) -> tuple[list[Moment], list[GameStats]]:
    """Walk every analysed game once: per-game move counts and the matched mistakes."""
    moments: list[Moment] = []
    stats: list[GameStats] = []
    for analysis, game in analysed:
        positions: list[dict[str, Any]] = analysis.positions or []
        game_stats = GameStats(game.id, game.ended_at, game.eco, game.opening_name)
        stats.append(game_stats)
        for move in classify_moves(positions):
            if move["color"] != game.user_color.value:
                continue
            game_stats.moves["all"] += 1
            if move["phase"] == "opening":
                game_stats.moves["opening"] += 1
            elif move["phase"] == "endgame":
                game_stats.moves["endgame"] += 1
            if move["annotation"] not in MISTAKE_KINDS:
                continue
            before, after = positions[move["ply"] - 1], positions[move["ply"]]
            moments.append(
                Moment(
                    game_id=game.id,
                    ply=move["ply"],
                    san=move["san"],
                    best_move_san=move["best_move_san"],
                    best_move_uci=move["best_move_uci"],
                    uci=move["uci"],
                    fen_before=before["fen"],
                    category=move["category"],
                    phase=move["phase"],
                    annotation=move["annotation"],
                    win_chance_loss=move["win_chance_loss"],
                    win_chance_before=move["win_chance_before"],
                    user_color=game.user_color.value,
                    ended_at=game.ended_at,
                    before=before,
                    topics=detect_topics(
                        before,
                        after,
                        category=move["category"],
                        phase=move["phase"],
                        win_chance_before=move["win_chance_before"],
                    ),
                )
            )
    return moments, stats


def _ref(moment: Moment) -> MomentRef:
    return MomentRef(
        game_id=moment.game_id,
        ply=moment.ply,
        san=moment.san,
        best_move_san=moment.best_move_san,
        fen_before=moment.fen_before,
        category=moment.category,
        phase=moment.phase,
        annotation=moment.annotation,
        win_chance_loss=moment.win_chance_loss,
        user_color=moment.user_color,
    )


def _status_and_confidence(
    positions: int, games: int, scope_moves: int, scope: str, depth_ok: bool
) -> tuple[Status, Confidence]:
    scoped_short = scope != "all" and scope_moves < MIN_SCOPE_MOVES
    if positions < MIN_POSITIONS or games < MIN_GAMES_FOR_STATUS or scoped_short:
        return "insufficient_evidence", "low"
    status: Status = (
        "recurring" if positions >= RECURRING_POSITIONS and games >= RECURRING_GAMES else "moderate"
    )
    if positions >= HIGH_CONFIDENCE[0] and games >= HIGH_CONFIDENCE[1]:
        confidence: Confidence = "high"
    elif positions >= MEDIUM_CONFIDENCE[0] and games >= MEDIUM_CONFIDENCE[1]:
        confidence = "medium"
    else:
        confidence = "low"
    if not depth_ok:
        confidence = "low"
    return status, confidence


def _trend(
    topic_scope: str, topic_moments: list[Moment], stats: list[GameStats]
) -> tuple[Trend, bool]:
    """(trend, improving): newer half of the games vs the older half, by error rate."""
    if len(stats) < MIN_GAMES_FOR_TREND:
        return "unknown", False
    ordered = sorted(stats, key=lambda g: g.ended_at)
    half = len(ordered) // 2
    old_ids = {g.game_id for g in ordered[:half]}
    old_moves = sum(g.moves[topic_scope] for g in ordered[:half])
    new_moves = sum(g.moves[topic_scope] for g in ordered[half:])
    old_errors = sum(1 for m in topic_moments if m.game_id in old_ids)
    new_errors = len(topic_moments) - old_errors
    if old_moves == 0 or new_moves == 0 or old_errors < IMPROVING_MIN_OLD_POSITIONS:
        return "unknown", False
    old_rate, new_rate = old_errors / old_moves, new_errors / new_moves
    if new_rate <= old_rate * IMPROVING_RATE_RATIO:
        return "improving", True
    return "steady", False


def build_profile(
    moments: list[Moment],
    stats: list[GameStats],
    *,
    total_games: int,
    limited_evidence_games: int = 0,
    min_depth: int | None = None,
) -> WeaknessProfile:
    ready = len(stats) >= MIN_ANALYZED_GAMES
    profile = WeaknessProfile(
        total_games=total_games,
        analyzed_games=len(stats),
        min_games_required=MIN_ANALYZED_GAMES,
        ready=ready,
        moves_analyzed=sum(g.moves["all"] for g in stats),
        mistakes_considered=len(moments),
        limited_evidence_games=limited_evidence_games,
        min_depth=min_depth,
        not_assessed=[
            NotAssessed(topic=t, label=lb, area=a, reason=r) for t, lb, a, r in NOT_ASSESSED
        ],
        methodology=METHODOLOGY,
    )
    if not ready:
        return profile

    depth_ok = min_depth is None or min_depth >= MIN_TRUSTED_DEPTH
    by_topic: defaultdict[str, list[Moment]] = defaultdict(list)
    for moment in moments:
        for topic_id in moment.topics:
            by_topic[topic_id].append(moment)

    evidence: list[TopicEvidence] = []
    for topic in TOPICS:
        matched = by_topic.get(topic.id, [])
        games = len({m.game_id for m in matched})
        scope_moves = sum(g.moves[topic.scope] for g in stats)
        status, confidence = _status_and_confidence(
            len(matched), games, scope_moves, topic.scope, depth_ok
        )
        trend, improving = _trend(topic.scope, matched, stats)
        if improving and status != "insufficient_evidence":
            status = "improving"
        worst = sorted(matched, key=lambda m: m.win_chance_loss, reverse=True)
        evidence.append(
            TopicEvidence(
                topic=topic.id,
                label=topic.label,
                area=topic.area,
                status=status,
                confidence=confidence,
                relevant_positions=len(matched),
                games=games,
                moves_in_scope=scope_moves,
                rate_per_100_moves=(
                    round(100 * len(matched) / scope_moves, 1) if scope_moves else None
                ),
                trend=trend,
                how_detected=topic.how,
                examples=[_ref(m) for m in worst[:EXAMPLES_PER_TOPIC]],
            )
        )
    rank = {"recurring": 0, "moderate": 1, "improving": 2, "insufficient_evidence": 3}
    evidence.sort(key=lambda e: (rank[e.status], -e.relevant_positions, e.topic))
    profile.topics = evidence
    leading = next((e for e in evidence if e.status in ("recurring", "moderate")), None)
    profile.focus = leading.topic if leading else None
    profile.opening_hotspots = _hotspots(moments, stats)
    return profile


def _hotspots(moments: list[Moment], stats: list[GameStats]) -> list[OpeningHotspot]:
    """Openings (by ECO, else name) where mistakes keep happening in the opening phase."""

    def key(eco: str | None, name: str | None) -> str | None:
        return eco or name

    played: defaultdict[str, set[uuid.UUID]] = defaultdict(set)
    names: dict[str, str] = {}
    ecos: dict[str, str | None] = {}
    game_key: dict[uuid.UUID, str] = {}
    for g in stats:
        k = key(g.eco, g.opening_name)
        if k is None:
            continue
        played[k].add(g.game_id)
        names[k] = g.opening_name or k
        ecos[k] = g.eco
        game_key[g.game_id] = k
    errors: defaultdict[str, list[Moment]] = defaultdict(list)
    for m in moments:
        if m.phase == "opening" and m.game_id in game_key:
            errors[game_key[m.game_id]].append(m)
    spots = []
    for k, items in errors.items():
        games_with = len({m.game_id for m in items})
        if games_with < HOTSPOT_MIN_GAMES:
            continue
        worst = max(items, key=lambda m: m.win_chance_loss)
        spots.append(
            OpeningHotspot(
                eco=ecos[k],
                name=names[k],
                games_played=len(played[k]),
                games_with_errors=games_with,
                errors=len(items),
                example=_ref(worst),
            )
        )
    return sorted(spots, key=lambda s: (-s.games_with_errors, -s.errors, s.name))


async def weakness_profile(db: AsyncSession, user_id: uuid.UUID) -> WeaknessProfile:
    total, analysed = await load_analysed_games(db, user_id, MAX_GAMES)
    moments, stats = collect(analysed)
    positions = [a.positions or [] for a, _ in analysed]
    limited = sum(
        1
        for ps in positions
        if any(int(p.get("multipv") or 1) < 2 for p in ps if not p.get("terminal"))
    )
    depths = [a.depth for a, _ in analysed]
    return build_profile(
        moments,
        stats,
        total_games=total,
        limited_evidence_games=limited,
        min_depth=min(depths) if depths else None,
    )


__all__ = ["TOPIC_BY_ID", "GameStats", "Moment", "build_profile", "collect", "weakness_profile"]
