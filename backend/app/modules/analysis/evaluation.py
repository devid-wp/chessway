"""Pure functions over stored engine output (no engine, no I/O).

Scores are stored from White's point of view. Move quality uses the change
in winning chances, as Lichess does: a centipawn swing matters far less in a
position that is already won or lost. Thresholds (percentage points of
winning chance lost by the mover): inaccuracy >= 10, mistake >= 20,
blunder >= 30.
"""

from __future__ import annotations

import itertools
import math
from typing import Any, Literal

Classification = Literal["best", "good", "inaccuracy", "mistake", "blunder"]
Side = Literal["white", "black"]

INACCURACY, MISTAKE, BLUNDER = 10.0, 20.0, 30.0
# Lichess's fitted logistic coefficient for centipawns -> winning chance.
WIN_CHANCE_K = 0.00368208


def white_win_chance(position: dict[str, Any]) -> float:
    """White's winning chance in percent (0-100) for a stored position."""
    mate = position.get("mate")
    if mate is not None:
        if mate > 0:
            return 100.0
        if mate < 0:
            return 0.0
        # mate == 0: the side to move is checkmated.
        return 0.0 if position.get("turn") == "white" else 100.0
    cp = position.get("cp")
    if cp is None:
        return 50.0
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-WIN_CHANCE_K * cp)) - 1.0)


def side_win_chance(position: dict[str, Any], side: Side) -> float:
    chance = white_win_chance(position)
    return chance if side == "white" else 100.0 - chance


def classify(loss: float, played_best: bool) -> Classification:
    if played_best:
        return "best"
    if loss >= BLUNDER:
        return "blunder"
    if loss >= MISTAKE:
        return "mistake"
    if loss >= INACCURACY:
        return "inaccuracy"
    return "good"


def classify_moves(positions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per move (ply 1..n), comparing the position before and after it.

    Besides the loss tier (`classification`) every move carries the traditional
    annotation (`annotation`, `symbol`, `explanation`, ...) from `annotations.py`.
    """
    from app.modules.analysis.annotations import annotate_move

    moves: list[dict[str, Any]] = []
    for index, (before, after) in enumerate(itertools.pairwise(positions)):
        side: Side = before["turn"]
        chance_before = side_win_chance(before, side)
        chance_after = side_win_chance(after, side)
        loss = max(0.0, chance_before - chance_after)
        played_best = before.get("best_move_uci") is not None and (
            before.get("best_move_uci") == after.get("move_uci")
        )
        verdict = annotate_move(before, after, positions[index - 1] if index > 0 else None)
        # A move with no alternative cannot be an error, whatever the two searches say.
        tier = "best" if verdict["reason"] == "forced" else classify(loss, played_best)
        moves.append(
            {
                "ply": after["ply"],
                "san": after.get("move_san"),
                "uci": after.get("move_uci"),
                "color": side,
                "win_chance_before": round(chance_before, 1),
                "win_chance_after": round(chance_after, 1),
                "win_chance_loss": round(loss, 1),
                "classification": tier,
                "best_move_san": before.get("best_move_san"),
                "best_move_uci": before.get("best_move_uci"),
                **verdict,
            }
        )
    return moves


def summarize(moves: list[dict[str, Any]]) -> dict[Side, dict[str, int]]:
    summary: dict[Side, dict[str, int]] = {
        side: {"inaccuracy": 0, "mistake": 0, "blunder": 0} for side in ("white", "black")
    }
    for move in moves:
        kind = move["classification"]
        if kind in summary[move["color"]]:
            summary[move["color"]][kind] += 1
    return summary


ANNOTATION_KINDS = ("brilliant", "good", "interesting", "dubious", "mistake", "blunder")


def annotation_counts(moves: list[dict[str, Any]]) -> dict[Side, dict[str, int]]:
    """Per side, how many moves carry each traditional annotation."""
    counts: dict[Side, dict[str, int]] = {
        side: dict.fromkeys(ANNOTATION_KINDS, 0) for side in ("white", "black")
    }
    for move in moves:
        if move.get("annotation") in counts[move["color"]]:
            counts[move["color"]][move["annotation"]] += 1
    return counts
