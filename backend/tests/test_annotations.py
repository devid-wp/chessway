"""Traditional move annotations: every verdict, perspective, mate scores, forced moves,
sacrifices, incomplete analyses.

Positions are real and legal; scores are crafted (White's point of view, as stored) so each
rule is exercised in isolation.
"""

from __future__ import annotations

from typing import Any

import chess
import pytest

from app.modules.analysis.annotations import annotate_move, mate_for, settled_deficit
from app.modules.analysis.evaluation import annotation_counts, classify_moves

START = chess.STARTING_FEN
# After 1.e4 e5 2.Nf3 Nc6 3.Bc4 Nf6 4.Ng5 d5 5.exd5 Nxd5: White to play 6.Nxf7 (Fried Liver).
FRIED_LIVER = "r1bqkb1r/ppp2ppp/2n5/3np1N1/2B5/8/PPPP1PPP/RNBQK2R w KQkq - 0 6"
# White king in check from the rook on a1 with exactly one legal move (Kh2).
ONE_LEGAL_MOVE = "6k1/5pp1/8/8/8/8/5PP1/r5K1 w - - 0 1"


def position(
    fen: str,
    ply: int,
    *,
    cp: int | None = None,
    mate: int | None = None,
    best: str | None = None,
    pv: list[str] | None = None,
    alt: tuple[str, int] | None = None,
    multipv: int | None = 2,
    depth: int = 16,
    move: str | None = None,
    terminal: str | None = None,
) -> dict[str, Any]:
    """A stored position; `best`/`alt`/`move` are SAN relative to this position / its parent."""
    board = chess.Board(fen)
    best_move = board.parse_san(best) if best else None
    entry: dict[str, Any] = {
        "ply": ply,
        "fen": fen,
        "turn": "white" if board.turn else "black",
        "move_uci": move,
        "move_san": None,
        "cp": cp,
        "mate": mate,
        "terminal": terminal,
        "best_move_uci": best_move.uci() if best_move else None,
        "best_move_san": best,
        "pv": pv or [],
        "depth": depth,
    }
    if multipv is not None:
        entry["multipv"] = multipv
        entry["alt_move_uci"] = entry["alt_move_san"] = entry["alt_cp"] = entry["alt_mate"] = None
        if alt:
            alt_move = board.parse_san(alt[0])
            entry.update(alt_move_uci=alt_move.uci(), alt_move_san=alt[0], alt_cp=alt[1])
    return entry


def played(
    fen: str,
    san: str,
    *,
    before_cp: int | None = None,
    after_cp: int | None = None,
    before_mate: int | None = None,
    after_mate: int | None = None,
    best: str | None = None,
    pv_after: list[str] | None = None,
    alt: tuple[str, int] | None = None,
    multipv: int | None = 2,
    depth: int = 16,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Annotate `san` played from `fen`; `best` defaults to the played move."""
    board = chess.Board(fen)
    move = board.parse_san(san)
    best_san = best or san
    before = position(
        fen,
        0,
        cp=before_cp,
        mate=before_mate,
        best=best_san,
        alt=alt,
        multipv=multipv,
        depth=depth,
    )
    board.push(move)
    after = position(
        board.fen(),
        1,
        cp=after_cp,
        mate=after_mate,
        pv=pv_after,
        move=move.uci(),
        depth=depth,
        multipv=multipv,
    )
    return annotate_move(before, after, previous)


FRIED_SAC_PV = ["Kxf7", "Qf3+", "Ke6"]  # the knight is gone for a pawn and stays gone


# --- !! Brilliant ------------------------------------------------------------------
def test_brilliant_sacrifice_that_is_best_and_clearly_better_than_the_alternative() -> None:
    verdict = played(
        FRIED_LIVER,
        "Nxf7",
        before_cp=60,
        after_cp=55,
        pv_after=FRIED_SAC_PV,
        alt=("Bxd5", -30),
    )
    assert verdict["annotation"] == "brilliant"
    assert verdict["symbol"] == "!!"
    assert verdict["sacrifice"] == 2
    assert verdict["evidence"] == "full"
    assert "Bxd5" in verdict["explanation"]


def test_a_best_move_is_not_automatically_brilliant() -> None:
    quiet = played(START, "e4", before_cp=30, after_cp=30, alt=("d4", 28))
    assert quiet["annotation"] is None
    assert quiet["reason"] == "no_claim"


def test_trades_and_recaptured_material_are_not_sacrifices() -> None:
    fen = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    verdict = played(
        fen, "Bxc6", before_cp=20, after_cp=20, pv_after=["dxc6", "Nxe5"], alt=("O-O", -40)
    )
    assert verdict["sacrifice"] is None
    assert verdict["annotation"] != "brilliant"


def test_sacrifice_is_not_brilliant_when_the_alternative_is_as_good() -> None:
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=60, after_cp=58, pv_after=FRIED_SAC_PV, alt=("Bxd5", 55)
    )
    assert verdict["annotation"] == "interesting"
    assert verdict["reason"] == "sacrifice_not_unique"


def test_sacrifice_when_already_winning_is_not_annotated() -> None:
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=900, after_cp=880, pv_after=FRIED_SAC_PV, alt=("Bxd5", 100)
    )
    assert verdict["annotation"] is None
    assert verdict["reason"] == "sacrifice_when_winning"


def test_material_that_was_falling_anyway_is_not_a_sacrifice() -> None:
    # The knight goes to f7 but the engine's reply ignores it: nothing was given up.
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=60, after_cp=55, pv_after=["Qd7", "Nxh8"], alt=("Bxd5", -30)
    )
    assert verdict["sacrifice"] is None


def test_a_king_move_is_never_a_sacrifice() -> None:
    fen = "r1bq1bnr/ppp1kppp/2n5/3pp3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQ - 0 5"
    verdict = played(fen, "Ke2", before_cp=60, after_cp=55, pv_after=["Nxe4", "Nxe5"])
    assert verdict["sacrifice"] is None


def test_sacrifice_that_leaves_the_mover_worse_is_not_brilliant() -> None:
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=-10, after_cp=-60, best="Bxd5", pv_after=FRIED_SAC_PV
    )
    # Not near-best (loss > 2) and below the compensation bar for `!!`.
    assert verdict["annotation"] != "brilliant"


def test_brilliant_needs_the_runner_up_line_so_old_analyses_get_a_limited_interesting() -> None:
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=60, after_cp=55, pv_after=FRIED_SAC_PV, multipv=None
    )
    assert verdict["annotation"] == "interesting"
    assert verdict["reason"] == "sacrifice_unconfirmed"
    assert verdict["evidence"] == "limited"


def test_brilliant_is_withheld_at_shallow_depth() -> None:
    verdict = played(
        FRIED_LIVER,
        "Nxf7",
        before_cp=60,
        after_cp=55,
        pv_after=FRIED_SAC_PV,
        alt=("Bxd5", -30),
        depth=8,
    )
    assert verdict["annotation"] is None
    assert verdict["evidence"] == "limited"


def test_an_unreplayable_line_cannot_certify_a_sacrifice() -> None:
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=60, after_cp=55, pv_after=["Qd8"], alt=("Bxd5", -30)
    )
    assert verdict["sacrifice"] is None
    assert verdict["annotation"] is None


def test_sacrifice_deficit_is_measured_after_the_exchange_settles() -> None:
    board = chess.Board(FRIED_LIVER)
    move = board.parse_san("Nxf7")
    # Knight takes a pawn, king takes the knight: down two.
    assert settled_deficit(board, move, ["Kxf7", "Qf3+"]) == (2, True)
    # Same line but the opponent's capture is the last thing on the board: the mover's
    # answer is unseen, so only the position after the played move counts (+1).
    assert settled_deficit(board, move, ["Kxf7"]) == (-1, True)
    assert settled_deficit(board, move, ["Qxx"]) == (-1, False)


# --- !? Interesting ----------------------------------------------------------------
def test_interesting_sacrifice_that_costs_a_little_but_gives_counterplay() -> None:
    verdict = played(
        FRIED_LIVER,
        "Nxf7",
        before_cp=60,
        after_cp=10,
        best="Bxd5",
        pv_after=FRIED_SAC_PV,
        alt=("Nxf7", 10),
    )
    assert verdict["annotation"] == "interesting"
    assert verdict["symbol"] == "!?"
    assert verdict["reason"] == "sacrifice_playable"


def test_a_sacrifice_that_loses_too_much_is_an_error_not_interesting() -> None:
    verdict = played(
        FRIED_LIVER, "Nxf7", before_cp=60, after_cp=-250, best="Bxd5", pv_after=FRIED_SAC_PV
    )
    assert verdict["annotation"] in ("mistake", "blunder")


# --- ! Good ------------------------------------------------------------------------
def test_good_is_the_practically_only_move() -> None:
    fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    verdict = played(fen, "exd5", before_cp=60, after_cp=55, alt=("Nc3", -250))
    assert verdict["annotation"] == "good"
    assert verdict["symbol"] == "!"
    assert "Nc3" in verdict["explanation"]


def test_good_needs_a_real_gap_to_the_runner_up() -> None:
    fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    assert played(fen, "exd5", before_cp=60, after_cp=55, alt=("Nc3", 20))["annotation"] is None


def test_good_is_never_given_without_the_runner_up_line() -> None:
    fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    assert played(fen, "exd5", before_cp=60, after_cp=55, multipv=None)["annotation"] is None


def test_obvious_recaptures_are_not_good_moves() -> None:
    fen = "rnbqkbnr/ppp1pppp/8/3P4/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2"  # 1.e4 d5 2.exd5
    previous = position(START, 0, cp=0)
    previous["move_uci"] = "e4d5"  # White just captured on d5
    kwargs: dict[str, Any] = {"before_cp": 0, "after_cp": 0, "alt": ("a6", 320)}
    # Control: the same facts without knowing about the last move would earn a `!`...
    assert played(fen, "Qxd5", **kwargs)["annotation"] == "good"
    # ...but taking back on the square the opponent just captured on is obvious.
    assert played(fen, "Qxd5", previous=previous, **kwargs)["annotation"] is None


def test_taking_a_piece_is_obvious_and_not_a_good_move() -> None:
    fen = "rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3"
    verdict = played(fen, "Nxh4", before_cp=900, after_cp=900, alt=("Nxe5", 100))
    assert verdict["annotation"] is None


def test_delivering_checkmate_is_obvious_and_not_a_good_move() -> None:
    fen = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
    board = chess.Board(fen)
    before = position(fen, 0, mate=1, best="Qh4#", alt=("a6", 0))
    board.push_san("Qh4#")
    after = position(board.fen(), 1, mate=0, terminal="checkmate", move="d8h4", depth=0)
    verdict = annotate_move(before, after)
    assert verdict["annotation"] is None


# --- Forced moves ------------------------------------------------------------------
def test_a_single_legal_move_is_never_annotated_whatever_the_scores() -> None:
    before = position(ONE_LEGAL_MOVE, 0, cp=-900, best="Kh2", alt=None)
    board = chess.Board(ONE_LEGAL_MOVE)
    board.push_san("Kh2")
    after = position(board.fen(), 1, cp=-1500, move="g1h2")  # noise: worse than "before"
    verdict = annotate_move(before, after)
    assert verdict["annotation"] is None
    assert verdict["reason"] == "forced"
    moves = classify_moves([before, after])
    assert moves[0]["classification"] == "best"


def test_practically_forced_moves_are_not_good_or_brilliant() -> None:
    # In check with two legal moves.
    fen = "4k3/8/8/8/8/8/3q4/4K3 w - - 0 1"  # Kxd2 or Kf1
    assert chess.Board(fen).legal_moves.count() == 2
    verdict = played(fen, "Kxd2", before_cp=-900, after_cp=0, alt=("Kf1", -900))
    assert verdict["annotation"] is None
    assert verdict["reason"] == "no_claim"


# --- Errors, perspective ----------------------------------------------------------
@pytest.mark.parametrize(
    ("after_cp", "expected"),
    [(20, None), (-150, "dubious"), (-280, "mistake"), (-900, "blunder")],
)
def test_error_tiers_for_white(after_cp: int, expected: str | None) -> None:
    verdict = played(START, "a3", before_cp=20, after_cp=after_cp, best="e4")
    assert verdict["annotation"] == expected


@pytest.mark.parametrize(
    ("after_cp", "expected"),
    [(20, None), (150, "dubious"), (280, "mistake"), (900, "blunder")],
)
def test_error_tiers_for_black_use_blacks_perspective(after_cp: int, expected: str | None) -> None:
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    # Scores are White's: for Black, a rising score is a loss.
    verdict = played(fen, "a6", before_cp=20, after_cp=after_cp, best="e5")
    assert verdict["annotation"] == expected


def test_white_and_black_are_symmetric() -> None:
    white = played(START, "a3", before_cp=0, after_cp=-300, best="e4")
    black = played(
        "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        "a6",
        before_cp=0,
        after_cp=300,
        best="e5",
    )
    assert white["annotation"] == black["annotation"] == "mistake"
    assert white["explanation"] == black["explanation"].replace("e5", "e4")


def test_the_engines_best_move_is_never_an_error_even_if_the_two_searches_disagree() -> None:
    assert played(START, "e4", before_cp=100, after_cp=-50)["annotation"] is None


def test_error_explanation_names_the_engine_move_and_the_loss() -> None:
    verdict = played(START, "a3", before_cp=20, after_cp=-900, best="e4")
    assert verdict["explanation"].startswith("Blunder: winning chances fall from")
    assert "Stockfish preferred e4" in verdict["explanation"]


# --- Mate scores ---------------------------------------------------------------------
def test_mate_perspective_helper() -> None:
    assert mate_for({"mate": 3}, "white") == 3
    assert mate_for({"mate": 3}, "black") == -3
    assert mate_for({"mate": -2}, "black") == 2
    assert mate_for({"mate": 0, "turn": "black"}, "black") == -1  # black is mated
    assert mate_for({"mate": 0, "turn": "black"}, "white") == 1
    assert mate_for({"cp": 10}, "white") is None


def test_allowing_a_forced_mate_is_a_blunder_with_the_right_category() -> None:
    verdict = played(START, "f3", before_cp=20, after_mate=-4, best="e4")
    assert verdict["annotation"] == "blunder"
    assert verdict["category"] == "allowed_mate"
    assert "mate in 4" in verdict["explanation"]


def test_allowing_mate_as_black_reads_the_sign_from_blacks_side() -> None:
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    # White-POV mate in 3 (> 0) is mate against Black.
    verdict = played(fen, "f6", before_cp=20, after_mate=3, best="e5")
    assert verdict["annotation"] == "blunder"
    assert verdict["category"] == "allowed_mate"


def test_a_slower_mate_is_not_an_error() -> None:
    assert played(START, "a3", before_mate=2, after_mate=5, best="e4")["annotation"] is None


def test_already_getting_mated_is_not_a_further_error() -> None:
    assert played(START, "a3", before_mate=-3, after_mate=-2, best="e4")["annotation"] is None


def test_delivering_mate_is_never_an_error() -> None:
    fen = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
    before = position(fen, 0, cp=-800, best="Qh4#")
    board = chess.Board(fen)
    board.push_san("Qh4#")
    after = position(board.fen(), 1, mate=0, terminal="checkmate", move="d8h4", depth=0)
    verdict = annotate_move(before, after)
    assert verdict["annotation"] is None


# --- Categories -----------------------------------------------------------------------
def test_error_categories() -> None:
    hung = "r1bqkbnr/pppp1ppp/2n5/4p2Q/4P3/8/PPPP1PPP/RNB1KBNR w KQkq - 2 3"
    lost = played(hung, "Qxe5+", before_cp=30, after_cp=-450, best="Bc4", pv_after=["Nxe5", "Nf3"])
    assert lost["annotation"] == "blunder"
    assert lost["category"] == "lost_material"

    missed = played(
        "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
        "Nc3",
        before_cp=60,
        after_cp=-150,
        best="exd5",
    )
    assert missed["category"] == "missed_tactic"

    thrown = played(START, "a3", before_cp=400, after_cp=-50, best="e4")
    assert thrown["category"] == "threw_away_advantage"

    slip = played(START, "a3", before_cp=0, after_cp=-250, best="e4")
    assert slip["category"] == "positional_slip"
    assert slip["phase"] == "opening"


# --- Incomplete analysis -------------------------------------------------------------
def test_missing_scores_produce_no_annotation_instead_of_a_guess() -> None:
    verdict = played(START, "a3", before_cp=20, after_cp=None, best="e4")
    assert verdict["annotation"] is None
    assert verdict["reason"] == "incomplete_analysis"
    assert verdict["evidence"] == "limited"


def test_unreadable_position_data_produces_no_annotation() -> None:
    before = position(START, 0, cp=0, best="e4")
    after = position(START, 1, cp=-900, move="zzzz")
    assert annotate_move(before, after)["reason"] == "incomplete_analysis"
    after["move_uci"] = "e2e4"
    after["fen"] = "not a fen"
    before["fen"] = "not a fen"
    assert annotate_move(before, after)["reason"] == "incomplete_analysis"


def test_counts_per_side() -> None:
    positions = [
        position(START, 0, cp=0, best="e4"),
    ]
    board = chess.Board()
    board.push_san("a3")
    positions.append(position(board.fen(), 1, cp=-900, move="a2a3"))
    counts = annotation_counts(classify_moves(positions))
    assert counts["white"]["blunder"] == 1
    assert counts["black"]["blunder"] == 0
