"""Certification of accepted moves from Stockfish scores (pure; scores are supplied by hand).

All scores are White's point of view, like everywhere else in Chessway. No engine runs here.
"""

from __future__ import annotations

from typing import Any

import chess
import pytest

from app.modules.trainer import certify as c
from app.modules.trainer.exercises import Seen, _usable, order_candidates, stored_lines


def line(
    board: chess.Board, san: str, cp: int | None = None, mate: int | None = None
) -> dict[str, Any]:
    move = board.parse_san(san)
    return {
        "move_uci": move.uci(),
        "move_san": san,
        "cp": cp,
        "mate": mate,
        "pv": [san],
        "depth": 16,
    }


START = chess.Board()


def test_best_and_playable_are_distinguished() -> None:
    lines = [
        line(START, "e4", 30),
        line(START, "d4", 28),
        line(START, "Nf3", 20),
        line(START, "a3", -90),
    ]
    cert = c.certify(START, lines, source="live")
    assert cert is not None
    assert [(m["san"], m["tier"]) for m in cert.accepted] == [
        ("e4", "best"),
        ("d4", "playable"),
        ("Nf3", "playable"),
    ]
    assert cert.best_san == "e4"
    # a3 is 90 cp (about 8 chance points) worse: not accepted, but it is listed with its loss.
    listed = {m["san"]: m for m in cert.facts["candidates"]}
    assert listed["a3"]["tier"] is None and listed["a3"]["win_chance_loss"] > c.PLAYABLE_MAX_LOSS
    assert not cert.unique_certified


def test_threshold_is_five_winning_chance_points() -> None:
    # Near 0 cp one centipawn is ~0.09 chance points: -54 cp loses 4.98, -55 cp loses 5.03.
    inside, outside = (
        c.evaluate_move("white", {"cp": 0, "turn": "white"}, {"cp": -54, "turn": "white"}),
        c.evaluate_move("white", {"cp": 0, "turn": "white"}, {"cp": -55, "turn": "white"}),
    )
    assert inside[0] is True and inside[1] <= 5.0
    assert outside[0] is False and outside[1] >= 5.0


def test_maximum_four_accepted_and_capped_flag() -> None:
    sans = ["e4", "d4", "Nf3", "c4", "g3"]
    cert = c.certify(START, [line(START, s, 20) for s in sans], source="live")
    assert cert is not None
    assert len(cert.accepted) == c.MAX_ACCEPTED == 4
    assert cert.facts["capped"] is True  # more good moves than we store


def test_unique_move_only_when_certified() -> None:
    only = c.certify(START, [line(START, "e4", 300), line(START, "d4", -100)], source="live")
    assert only is not None and only.unique_certified is True and len(only.accepted) == 1
    # One searched line proves nothing about alternatives.
    single = c.certify(START, [line(START, "e4", 300)], source="stored")
    assert single is not None and single.unique_certified is False
    assert single.facts["lines_searched"] == 1


def test_black_to_move_uses_blacks_view() -> None:
    board = chess.Board()
    board.push_san("e4")
    # White-POV scores: lower is better for Black.
    lines = [line(board, "e5", 10), line(board, "c5", 14), line(board, "a6", 120)]
    cert = c.certify(board, lines, source="live")
    assert cert is not None
    assert [m["san"] for m in cert.accepted] == ["e5", "c5"]


def test_best_is_chosen_by_score_not_by_list_order() -> None:
    cert = c.certify(START, [line(START, "d4", 10), line(START, "e4", 40)], source="stored")
    assert cert is not None and cert.best_san == "e4"
    assert cert.accepted[0]["tier"] == "best"


def test_forced_mate_must_be_kept() -> None:
    board = chess.Board("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
    lines = [line(board, "Ra8#", mate=1), line(board, "Kd2", cp=900)]
    cert = c.certify(board, lines, source="live")
    assert cert is not None
    # +9.00 is a huge advantage but it is not the mate: only the mating move is accepted.
    assert [m["san"] for m in cert.accepted] == ["Ra8#"]
    assert cert.unique_certified


def test_moves_that_allow_mate_are_never_playable() -> None:
    ok, loss = c.evaluate_move(
        "white", {"cp": 3, "mate": None, "turn": "white"}, {"cp": None, "mate": -2, "turn": "white"}
    )
    assert ok is False and loss > 45
    # In a lost position (everything mates) a faster loss is still not playable.
    assert (
        c.evaluate_move("white", {"mate": -5, "turn": "white"}, {"mate": -3, "turn": "white"})[0]
        is False
    )
    assert (
        c.evaluate_move("white", {"mate": -3, "turn": "white"}, {"mate": -5, "turn": "white"})[0]
        is True
    )


def test_a_winning_position_must_stay_winning() -> None:
    # 66% -> 49%: caught even though a looser threshold might allow it.
    best, worse = {"cp": 300, "turn": "white"}, {"cp": 20, "turn": "white"}
    assert c.evaluate_move("white", best, worse)[0] is False


def test_checkmate_after_the_move_counts_as_mate_for_the_mover() -> None:
    board = chess.Board("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
    facts = c.certify(
        board, [line(board, "Ra8#", mate=1), line(board, "Kd2", cp=900)], source="live"
    )
    assert facts is not None
    # A fresh search of the position after Ra8# reports "mate 0" for the side to move (Black).
    tier, loss = c.judge_unlisted(board, facts.facts, {"cp": None, "mate": 0, "turn": "black"})
    assert tier == "playable" and loss == 0.0


def test_unlisted_moves_are_judged_by_their_own_search() -> None:
    cert = c.certify(START, [line(START, "e4", 30), line(START, "d4", 28)], source="live")
    assert cert is not None
    assert c.judge_unlisted(START, cert.facts, {"cp": 25, "turn": "black"})[0] == "playable"
    tier, loss = c.judge_unlisted(START, cert.facts, {"cp": -150, "turn": "black"})
    assert tier is None and loss > 5


def test_unusable_lines_are_ignored_and_nothing_is_invented() -> None:
    assert c.certify(START, [], source="live") is None
    bogus = {"move_uci": "e2e5", "move_san": "e5", "cp": 10, "pv": [], "depth": 10}
    unscored = {"move_uci": "e2e4", "move_san": "e4", "cp": None, "mate": None, "depth": 10}
    assert c.certify(START, [bogus, unscored], source="live") is None
    cert = c.certify(START, [bogus, line(START, "e4", 20)], source="live")
    assert cert is not None and [m["san"] for m in cert.accepted] == ["e4"]


def test_played_move_is_recorded_with_its_loss() -> None:
    lines = [line(START, "e4", 30), line(START, "f3", -250)]
    cert = c.certify(START, lines, source="live", played_uci="f2f3")
    assert cert is not None
    assert cert.facts["played"]["uci"] == "f2f3" and cert.facts["played"]["win_chance_loss"] > 20
    assert _usable(cert, "f2f3") is True
    # If the engine now accepts the "mistake", the position is not instructive.
    fine = c.certify(
        START, [line(START, "e4", 30), line(START, "d4", 29)], source="live", played_uci="d2d4"
    )
    assert fine is not None and _usable(fine, "d2d4") is False


def test_eval_text_is_from_the_players_side() -> None:
    assert c.eval_text(150, None, "white") == "+1.50"
    assert c.eval_text(150, None, "black") == "-1.50"
    assert c.eval_text(None, 2, "white") == "mate in 2 for you"
    assert c.eval_text(None, 2, "black") == "mate in 2 for your opponent"
    assert c.eval_text(None, None, "white") == "unknown"


def test_stored_lines_use_best_and_runner_up_only_when_present() -> None:
    before = {
        "depth": 14,
        "cp": 40,
        "mate": None,
        "best_move_uci": "e2e4",
        "best_move_san": "e4",
        "pv": ["e4", "e5"],
        "multipv": 2,
        "alt_move_uci": "d2d4",
        "alt_move_san": "d4",
        "alt_cp": 35,
        "alt_mate": None,
    }
    assert [x["move_uci"] for x in stored_lines(before)] == ["e2e4", "d2d4"]
    old = {k: v for k, v in before.items() if k not in ("multipv", "alt_move_uci")}
    assert [x["move_uci"] for x in stored_lines(old)] == ["e2e4"]
    assert stored_lines({"cp": 3}) == []


@pytest.mark.parametrize("revise", [False, True])
def test_selection_order_avoids_solved_positions_unless_revising(revise: bool) -> None:
    keys = ["new", "tried", "solved_old", "solved_new"]
    from datetime import UTC, datetime

    seen = {
        "tried": Seen(times=1),
        "solved_old": Seen(times=1, solved=1, last_solved=datetime(2024, 1, 1, tzinfo=UTC)),
        "solved_new": Seen(times=2, solved=1, last_solved=datetime(2024, 6, 1, tzinfo=UTC)),
    }
    tie = {k: (i,) for i, k in enumerate(keys)}
    ordered = order_candidates(keys, seen, revise=revise, tie=tie)
    if revise:
        assert ordered == ["solved_old", "solved_new"]  # longest ago first
    else:
        assert ordered == ["new", "tried"]  # never-seen first, solved ones not repeated
