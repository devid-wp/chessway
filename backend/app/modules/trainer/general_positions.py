"""Small curated set of beginner positions for the explicitly selected "general" mode.

These are synthetic (not from the user's games) and always labelled so. They carry no
answers: the accepted moves are certified by Stockfish when an exercise is built, like
every other exercise. The `theme` is for maintainers only and is never sent to the client.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GeneralPosition:
    key: str
    fen: str
    theme: str


GENERAL_POSITIONS: tuple[GeneralPosition, ...] = (
    GeneralPosition("loose_queen", "4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1", "undefended piece"),
    GeneralPosition("loose_knight", "4k3/8/8/2n5/8/8/8/2R1K3 w - - 0 1", "undefended piece"),
    GeneralPosition("royal_fork", "r3k3/pp3ppp/8/3N4/8/8/PPP2PPP/4K3 w - - 0 1", "knight fork"),
    GeneralPosition("back_rank", "6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1", "back-rank mate"),
    GeneralPosition("queen_mate", "k7/8/1K6/8/8/8/8/6Q1 w - - 0 1", "mate in one"),
)
GENERAL_BY_FEN = {p.fen: p for p in GENERAL_POSITIONS}
