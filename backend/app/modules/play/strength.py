"""Opponent strength, expressed in Stockfish's own controls.

Two real mechanisms exist: `UCI_LimitStrength` + `UCI_Elo` (1320-3190, an approximate
calibration against other engines at a fixed time control) and `Skill Level` (0-20, used
below 1320 where UCI_Elo cannot go). Neither guarantees a human rating; the UI says so.
"""

from __future__ import annotations

from dataclasses import dataclass

ELO_MIN, ELO_MAX = 1320, 3190
SKILL_MIN, SKILL_MAX = 0, 20


@dataclass(frozen=True)
class Strength:
    label: str
    skill_level: int
    uci_elo: int | None  # None: Skill Level only (or full strength when skill_level == 20)
    move_time_ms: int

    @property
    def limited_by_elo(self) -> bool:
        return self.uci_elo is not None


PRESETS: dict[str, Strength] = {
    "beginner": Strength("Beginner", 2, None, 300),
    "casual": Strength("Casual", 20, 1400, 500),
    "club": Strength("Club", 20, 1800, 700),
    "advanced": Strength("Advanced", 20, 2200, 1000),
    "expert": Strength("Expert", 20, 2600, 1200),
    "maximum": Strength("Maximum", 20, None, 1500),
}
DEFAULT_PRESET = "casual"


def custom_elo(elo: int) -> Strength:
    return Strength(f"Elo {elo}", 20, elo, 700)


def custom_skill(level: int) -> Strength:
    return Strength(f"Skill {level}", level, None, 500)
