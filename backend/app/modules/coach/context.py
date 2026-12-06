"""Game context for the future AI Coach (OpenRouter). No LLM is called here.

The coach must *explain* engine findings, never invent moves or evaluations.
So the context carries only facts: the original PGN, the game metadata and,
when a Stockfish analysis has completed, its evaluations and the critical
moments it found. Without a completed analysis, `engine` is null and the
coach must say that the game has not been analysed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.modules.analysis.engine import game_boards
from app.modules.analysis.evaluation import (
    annotation_counts,
    classify_moves,
    summarize,
    white_win_chance,
)
from app.modules.analysis.insights import MoveInsights
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.games.models import ImportedGame

KEY_MOMENTS = 6
NEIGHBOUR_MOVES = 4
RELEVANT_ANNOTATIONS = 8
TREND_PLIES = 3
MAX_MOVETEXT_PLIES = 400

# Shown to the user by GET /coach/games/{id}/context: the public grounding principles. The
# coach's actual instructions live in prompts.py and are never sent to the browser.
COACH_RULES = (
    "Only cite moves, variations and evaluations that appear in this context. If the engine "
    "analysis is missing, say the game hasn't been analysed and do not evaluate positions "
    "yourself. Never claim to be or speak for Chess.com."
)


def _eval_text(position: dict[str, Any]) -> str:
    if position.get("mate") is not None:
        mate = position["mate"]
        if mate == 0:
            return "checkmate"
        return f"mate in {abs(mate)} for {'White' if mate > 0 else 'Black'}"
    cp = position.get("cp")
    return "unknown" if cp is None else f"{cp / 100:+.2f}"


def build_coach_context(game: ImportedGame, analysis: GameAnalysis | None) -> dict[str, Any]:
    context: dict[str, Any] = {
        "rules": COACH_RULES,
        "game": {
            "source": game.source.value,
            "url": game.game_url,
            "player_color": game.user_color.value,
            "player_rating": game.user_rating,
            "opponent": {"username": game.opponent_username, "rating": game.opponent_rating},
            "white": {"username": game.white_username, "rating": game.white_rating},
            "black": {"username": game.black_username, "rating": game.black_rating},
            "result_for_player": game.result.value,
            "termination": {"white": game.white_result, "black": game.black_result},
            "time_control": game.time_control,
            "time_class": game.time_class,
            "rated": game.rated,
            "ended_at": game.ended_at.isoformat(),
            "opening": {"eco": game.eco, "name": game.opening_name},
            "pgn": game.pgn,
        },
        "engine": None,
    }
    if analysis is None or analysis.status is not AnalysisStatus.COMPLETED:
        return context
    if not analysis.positions:
        return context

    positions = analysis.positions
    moves = classify_moves(positions)
    player = game.user_color.value
    critical = sorted(
        (m for m in moves if m["classification"] in ("inaccuracy", "mistake", "blunder")),
        key=lambda m: m["win_chance_loss"],
        reverse=True,
    )[:KEY_MOMENTS]
    moments = []
    for move in sorted(critical, key=lambda m: m["ply"]):
        before, after = positions[move["ply"] - 1], positions[move["ply"]]
        moments.append(
            {
                "ply": move["ply"],
                "move_number": (move["ply"] + 1) // 2,
                "side": move["color"],
                "by_player": move["color"] == player,
                "fen_before": before["fen"],
                "played": move["san"],
                "classification": move["classification"],
                "engine_best": move["best_move_san"],
                "engine_line": before.get("pv", []),
                "eval_before": _eval_text(before),
                "eval_after": _eval_text(after),
                "win_chance_loss": move["win_chance_loss"],
            }
        )
    context["engine"] = {
        "name": analysis.engine,
        "depth": analysis.depth,
        "scores_from": "white",
        "summary": summarize(moves),
        "key_moments": moments,
        "evaluations": [
            {"ply": p["ply"], "move": p.get("move_san"), "eval": _eval_text(p)} for p in positions
        ],
    }
    return context


def _label(ply: int, san: str | None) -> str:
    number = (ply + 1) // 2
    return f"{number}{'.' if ply % 2 == 1 else '...'}{san}"


def _movetext(sans: list[str]) -> str:
    parts = []
    for index, san in enumerate(sans[:MAX_MOVETEXT_PLIES]):
        parts.append(f"{index // 2 + 1}. {san}" if index % 2 == 0 else san)
    return " ".join(parts)


def _chance_text(move: dict[str, Any]) -> str:
    return f"{move['win_chance_before']:.0f}% -> {move['win_chance_after']:.0f}%"


def _move_facts(
    move: dict[str, Any], positions: list[dict[str, Any]], player: str
) -> dict[str, Any]:
    """Everything verified about one move, from the mover's point of view."""
    before = positions[move["ply"] - 1]
    facts: dict[str, Any] = {
        "label": _label(move["ply"], move["san"]),
        "san": move["san"],
        "played_by": "player" if move["color"] == player else "opponent",
        "color": move["color"],
        "eval_before": _eval_text(before),
        "eval_after": _eval_text(positions[move["ply"]]),
        "mover_win_chance_before_after": _chance_text(move),
        "win_chance_loss": move["win_chance_loss"],
        "loss_tier": move["classification"],
        "annotation": move["annotation"],
        "symbol": move["symbol"],
        "annotation_explanation": move["explanation"],
        "annotation_basis": move["reason"],
        "evidence": move["evidence"],
        "engine_best_move": move["best_move_san"],
        "engine_best_line": before.get("pv", []),
        "played_was_engine_best": move["best_move_uci"] == move["uci"],
    }
    if before.get("alt_move_san"):
        facts["runner_up"] = {
            "san": before["alt_move_san"],
            "eval": _eval_text({"cp": before.get("alt_cp"), "mate": before.get("alt_mate")}),
        }
    if move["sacrifice"]:
        facts["material_sacrificed_points"] = move["sacrifice"]
    if move["category"]:
        facts["error_category"] = move["category"]
    return facts


def build_position_context(
    game: ImportedGame,
    analysis: GameAnalysis | None,
    ply: int,
    *,
    analysis_runs: list[tuple[int, str | None, datetime | None]] | None = None,
    insights: MoveInsights | None = None,
) -> dict[str, Any]:
    """Verified facts for one position of one game, the only thing the coach may rely on.

    Raises ValueError if the PGN can't be read or `ply` is outside the game. Anything the
    stored analysis does not contain is listed under `limitations` instead of being filled in.
    """
    boards = game_boards(game.pgn)
    total = len(boards) - 1
    if not 0 <= ply <= total:
        raise ValueError("ply out of range")
    sans = [san or "" for _, _, san in boards[1:]]
    board = boards[ply][0]
    player = game.user_color.value
    limitations: list[str] = []

    def neighbours(rng: range) -> list[dict[str, Any]]:
        return [
            {
                "label": _label(i, sans[i - 1]),
                "played_by": "player" if (i % 2 == 1) == (player == "white") else "opponent",
            }
            for i in rng
            if 1 <= i <= total
        ]

    position: dict[str, Any] = {
        "ply": ply,
        "total_plies": total,
        "fen": board.fen(),
        "side_to_move": "white" if board.turn else "black",
        "last_move": _label(ply, sans[ply - 1]) if ply > 0 else None,
        "previous_moves": neighbours(range(max(1, ply - NEIGHBOUR_MOVES + 1), ply + 1)),
        "following_moves": neighbours(range(ply + 1, ply + NEIGHBOUR_MOVES + 1)),
        "in_check": board.is_check(),
    }
    context: dict[str, Any] = {
        "game": {
            "player_color": player,
            "player": {"rating": game.user_rating},
            "opponent": {"username": game.opponent_username, "rating": game.opponent_rating},
            "result_for_player": game.result.value,
            "termination": {"white": game.white_result, "black": game.black_result},
            "time_control": game.time_control,
            "time_class": game.time_class,
            "rated": game.rated,
            "opening": {"eco": game.eco, "name": game.opening_name},
            "movetext_san": _movetext(sans),
        },
        "position": position,
        "engine": None,
        "analysis_history": {
            "stockfish_runs": [
                {
                    "depth": depth,
                    "engine": engine,
                    "completed_at": done.isoformat() if done else None,
                }
                for depth, engine, done in (analysis_runs or [])
            ],
        },
        "limitations": limitations,
    }
    if insights is not None and insights.ready and insights.categories:
        context["analysis_history"]["recurring_weaknesses_across_games"] = {
            "analysed_games": insights.analyzed_games,
            "most_frequent_error_types": [
                {"type": c.category, "errors": c.errors, "games": c.games}
                for c in insights.categories[:3]
            ],
        }

    positions = (
        analysis.positions if analysis and analysis.status is AnalysisStatus.COMPLETED else None
    )
    if not positions:
        limitations.append(
            "This game has no completed Stockfish analysis: there are no engine evaluations, "
            "best moves or move annotations. Do not state any."
        )
        return context
    if len(positions) != total + 1 or any(p.get("ply") != i for i, p in enumerate(positions)):
        limitations.append(
            "The stored Stockfish analysis does not line up with this game's moves; ignore it."
        )
        return context

    moves = classify_moves(positions)
    here = positions[ply]
    engine: dict[str, Any] = {
        "name": analysis.engine if analysis else None,
        "depth": analysis.depth if analysis else None,
        "scores_from": "white",
        "position_eval": _eval_text(here),
        "position_win_chance_white": round(white_win_chance(here), 1),
        "best_move_here": None
        if here.get("terminal")
        else {"san": here.get("best_move_san"), "line": here.get("pv", [])},
        "eval_trend": [
            {"label": _label(i, sans[i - 1]) if i else "start", "eval": _eval_text(positions[i])}
            for i in range(max(0, ply - TREND_PLIES), min(total, ply + TREND_PLIES) + 1)
        ],
        "played_move": _move_facts(moves[ply - 1], positions, player) if ply > 0 else None,
        "next_move": _move_facts(moves[ply], positions, player) if ply < total else None,
        "game_annotation_counts": annotation_counts(moves),
        "game_mistake_counts": summarize(moves),
    }
    notable = sorted(
        (m for m in moves if m["annotation"]),
        key=lambda m: (
            m["color"] != player,
            -m["win_chance_loss"] if m["annotation"] in ("dubious", "mistake", "blunder") else 0.0,
            m["ply"],
        ),
    )[:RELEVANT_ANNOTATIONS]
    engine["relevant_annotations"] = [
        {
            "label": _label(m["ply"], m["san"]),
            "played_by": "player" if m["color"] == player else "opponent",
            "symbol": m["symbol"],
            "annotation": m["annotation"],
            "engine_best_move": m["best_move_san"],
            "win_chance_loss": m["win_chance_loss"],
        }
        for m in sorted(notable, key=lambda m: m["ply"])
    ]
    context["engine"] = engine
    if not all(int(p.get("multipv") or 1) >= 2 for p in positions if not p.get("terminal")):
        limitations.append(
            "This analysis stored only the best engine line per position (no runner-up), so "
            "'!' and '!!' could not be certified and 'is this the only move?' can't be answered "
            "from engine data."
        )
    if (analysis.depth if analysis else 0) < 12:
        limitations.append("The analysis depth is shallow; treat close evaluations as uncertain.")
    return context
