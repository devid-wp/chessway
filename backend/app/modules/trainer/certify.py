"""Which moves count as correct in an exercise: decided by Stockfish scores, nothing else.

Pure functions over engine output (scores in White's point of view, as stored everywhere
else in Chessway). A move is

- `best`: the engine's first choice, or
- `playable`: objectively fine, i.e. it gives up at most `PLAYABLE_MAX_LOSS` winning-chance
  points compared with the best move, does not walk into a forced mate, keeps a forced mate
  if the best move had one, and does not throw a clearly winning position away.

The language model never takes part in this decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import chess

from app.modules.analysis.annotations import mate_for
from app.modules.analysis.evaluation import Side, side_win_chance

PLAYABLE_MAX_LOSS = 5.0  # winning-chance points (same unit as Chessway's move classes)
MAX_ACCEPTED = 4
SEARCH_LINES = 4
WINNING = 65.0
NOT_WINNING = 50.0

Tier = Literal["best", "playable"]
Score = dict[str, Any]  # {"cp": int | None, "mate": int | None, "turn": "white" | "black"}


def side_of(board: chess.Board) -> Side:
    return "white" if board.turn == chess.WHITE else "black"


def _score(line: dict[str, Any], turn: Side) -> Score:
    return {"cp": line.get("cp"), "mate": line.get("mate"), "turn": turn}


def chance(score: Score, side: Side) -> float:
    """`side`'s winning chance (0-100) for a White-POV score."""
    return side_win_chance(score, side)


def evaluate_move(side: Side, best: Score, candidate: Score) -> tuple[bool, float]:
    """(is the candidate objectively playable, winning-chance points lost vs. the best)."""
    best_chance, cand_chance = chance(best, side), chance(candidate, side)
    loss = max(0.0, best_chance - cand_chance)
    best_mate, cand_mate = mate_for(best, side), mate_for(candidate, side)
    ok = loss <= PLAYABLE_MAX_LOSS
    if cand_mate is not None and cand_mate < 0:
        # Walking into mate is only "playable" when everything loses and it is not faster.
        ok = ok and best_mate is not None and best_mate < 0 and abs(cand_mate) >= abs(best_mate)
    if best_mate is not None and best_mate > 0:
        ok = ok and cand_mate is not None and cand_mate > 0
    if best_chance >= WINNING and cand_chance < NOT_WINNING:
        ok = False
    return ok, round(loss, 1)


@dataclass(frozen=True, slots=True)
class Certification:
    accepted: list[dict[str, Any]]  # {"uci", "san", "tier", "win_chance_loss"}
    facts: dict[str, Any]  # the engine facts stored on the exercise

    @property
    def best_uci(self) -> str:
        return str(self.accepted[0]["uci"])

    @property
    def best_san(self) -> str:
        return str(self.accepted[0]["san"])

    @property
    def unique_certified(self) -> bool:
        return bool(self.facts["unique_certified"])


def certify(
    board: chess.Board,
    lines: list[dict[str, Any]],
    *,
    source: Literal["live", "stored"],
    played_uci: str | None = None,
    played_loss: float | None = None,
) -> Certification | None:
    """Certify the accepted moves of the position from engine `lines` (best first).

    Returns None when there is nothing to certify (no usable lines). Lines whose move is
    not legal on `board` are ignored. `source` records whether the lines come from a fresh
    Stockfish search ("live") or from an analysis stored earlier ("stored").
    """
    side = side_of(board)
    usable = [
        line
        for line in lines
        if isinstance(line.get("move_uci"), str)
        and chess.Move.from_uci(line["move_uci"]) in board.legal_moves
        and (line.get("cp") is not None or line.get("mate") is not None)
    ]
    if not usable:
        return None
    scores = [_score(line, side) for line in usable]
    top = max(range(len(usable)), key=lambda i: (chance(scores[i], side), -i))
    best_line, best_score = usable[top], scores[top]
    ordered = [top, *[i for i in range(len(usable)) if i != top]]

    judged: list[dict[str, Any]] = []
    for rank, index in enumerate(ordered):
        line = usable[index]
        playable, loss = (
            (True, 0.0) if rank == 0 else evaluate_move(side, best_score, scores[index])
        )
        judged.append(
            {
                "uci": line["move_uci"],
                "san": line.get("move_san") or board.san(chess.Move.from_uci(line["move_uci"])),
                "cp": line.get("cp"),
                "mate": line.get("mate"),
                "win_chance_loss": loss,
                "tier": ("best" if rank == 0 else "playable") if playable else None,
                "pv": list(line.get("pv") or []),
            }
        )
    good = [m for m in judged if m["tier"] is not None]
    accepted = [
        {k: m[k] for k in ("uci", "san", "tier", "win_chance_loss")} for m in good[:MAX_ACCEPTED]
    ]
    searched = len(usable)
    facts = {
        "source": source,
        "scores_from": "white",
        "depth": int(best_line.get("depth") or 0),
        "lines_searched": searched,
        "best": {k: judged[0][k] for k in ("uci", "san", "cp", "mate", "pv")},
        "candidates": [
            {k: m[k] for k in ("uci", "san", "cp", "mate", "win_chance_loss", "tier")}
            for m in judged
        ],
        # Only claimed when at least one alternative was searched and none is playable.
        "unique_certified": searched >= 2 and len(good) == 1,
        # More good moves may exist than the ones stored.
        "capped": len(good) > MAX_ACCEPTED or (searched >= SEARCH_LINES and len(good) == searched),
        "played": None,
    }
    if played_uci is not None:
        played = next((m for m in judged if m["uci"] == played_uci), None)
        known: float | None = played["win_chance_loss"] if played else played_loss
        facts["played"] = (
            {"uci": played_uci, "win_chance_loss": known} if known is not None else None
        )
    return Certification(accepted=accepted, facts=facts)


def judge_unlisted(
    board: chess.Board, facts: dict[str, Any], after: Score
) -> tuple[Tier | None, float]:
    """A legal move that was not among the certified ones, scored by a fresh search of the
    position after it. Returns (`playable` or None for "not supported", loss)."""
    side = side_of(board)
    best = {"cp": facts["best"]["cp"], "mate": facts["best"]["mate"], "turn": side}
    ok, loss = evaluate_move(side, best, after)
    return ("playable" if ok else None), loss


def eval_text(cp: int | None, mate: int | None, side: Side) -> str:
    """A White-POV score as seen by `side` ("+0.35", "mate in 2 for you")."""
    if mate is not None:
        pov = mate if side == "white" else -mate
        if pov == 0:
            return "checkmate"
        return f"mate in {abs(pov)} for {'you' if pov > 0 else 'your opponent'}"
    if cp is None:
        return "unknown"
    return f"{(cp if side == 'white' else -cp) / 100:+.2f}"
