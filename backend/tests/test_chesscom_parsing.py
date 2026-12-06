"""Monthly archive and PGN parsing (pure functions)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.modules.chesscom.parsing import (
    SkipGame,
    external_game_id,
    opening_name_from_url,
    parse_archive,
    parse_archive_game,
    parse_pgn,
    player_outcome,
    time_control_label,
)
from tests.fakes.chesscom import SCHOLARS_MATE, make_game


def test_game_as_white() -> None:
    game = parse_archive_game(make_game(123456789, white="Ada", black="Bob"), "ada")
    assert game.external_id == "live/123456789"
    assert game.user_color == "white"
    assert game.opponent_username == "Bob"
    assert game.result == "win"
    assert (game.white_rating, game.black_rating) == (1500, 1480)
    assert game.time_control == "180+2"
    assert game.time_class == "blitz"
    assert game.rated is True
    assert game.eco == "C70"
    assert game.opening_name == "Ruy Lopez Opening Morphy Defense"
    assert game.ply_count == 8
    assert game.ended_at == datetime(2024, 1, 15, 12, 0, tzinfo=UTC)
    # Live games have no start_time in the JSON: taken from the PGN.
    assert game.started_at == datetime(2024, 1, 15, 11, 50, tzinfo=UTC)
    assert game.initial_fen is None
    assert game.pgn.startswith('[Event "Live Chess"]')


def test_game_as_black_and_daily_url() -> None:
    data = make_game(
        77, white="Bob", black="ADA", white_result="checkmated", black_result="win", daily=True
    )
    data["start_time"] = 1_700_000_000
    game = parse_archive_game(data, "ada")
    assert game.external_id == "daily/77"
    assert game.user_color == "black"
    assert game.result == "win"
    assert game.opponent_username == "Bob"
    assert game.started_at == datetime.fromtimestamp(1_700_000_000, UTC)


@pytest.mark.parametrize(
    ("code", "outcome"),
    [
        ("win", "win"),
        ("agreed", "draw"),
        ("repetition", "draw"),
        ("stalemate", "draw"),
        ("insufficient", "draw"),
        ("50move", "draw"),
        ("timevsinsufficient", "draw"),
        ("resigned", "loss"),
        ("checkmated", "loss"),
        ("timeout", "loss"),
        ("abandoned", "loss"),
    ],
)
def test_result_codes(code: str, outcome: str) -> None:
    assert player_outcome(code) == outcome


def test_draw_from_the_users_side() -> None:
    data = make_game(5, white_result="agreed", black_result="agreed")
    assert parse_archive_game(data, "opponent").result == "draw"


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (make_game(1, rules="chess960"), "unsupported variant"),
        (make_game(2, white="x1", black="x2"), "game does not involve the account"),
        ({**make_game(3), "pgn": ""}, "missing URL or PGN"),
        ({**make_game(4), "end_time": None}, "missing end time"),
        ({**make_game(5), "url": "https://www.chess.com/analysis/1"}, "unrecognised game URL"),
        (make_game(6, pgn="1. e4 e5 2. Ke3 Ke6 3. Qh8 *"), "invalid PGN"),
        ({**make_game(7), "white": None}, "missing white player"),
    ],
)
def test_unusable_games_are_skipped(data: dict[str, object], reason: str) -> None:
    with pytest.raises(SkipGame) as excinfo:
        parse_archive_game(data, "ada")
    assert excinfo.value.reason.startswith(reason)


def test_archive_parsing_drops_duplicates_and_counts_skips() -> None:
    result = parse_archive(
        [make_game(1), make_game(1), make_game(2, rules="crazyhouse"), make_game(3)], "ada"
    )
    assert [g.external_id for g in result.games] == ["live/1", "live/3"]
    assert result.skipped == {"unsupported variant": 1}


def test_pgn_parsing() -> None:
    game, plies = parse_pgn(f'[Event "x"]\n\n{SCHOLARS_MATE} 1-0')
    assert plies == 7
    assert game.headers["Event"] == "x"
    with pytest.raises(SkipGame):
        parse_pgn("")


def test_custom_start_position_is_kept() -> None:
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    pgn = f'[SetUp "1"]\n[FEN "{fen}"]\n\n1. e4 Kd7 *'
    game = parse_archive_game(make_game(9, pgn=pgn), "ada")
    assert game.initial_fen == fen
    assert game.ply_count == 2


def test_external_id_ignores_query_and_host_details() -> None:
    assert external_game_id("https://www.chess.com/game/live/42?tab=review") == "live/42"


@pytest.mark.parametrize(
    ("url", "name"),
    [
        (
            "https://www.chess.com/openings/Sicilian-Defense-Old-Sicilian-3.Nf3",
            "Sicilian Defense Old Sicilian",
        ),
        ("https://www.chess.com/openings/Queens-Gambit-Declined", "Queens Gambit Declined"),
        ("https://www.chess.com/openings/Kings-Pawn-Opening-1...e5", "Kings Pawn Opening"),
        ("https://example.com/other", None),
        (None, None),
    ],
)
def test_opening_names(url: str | None, name: str | None) -> None:
    assert opening_name_from_url(url) == name


@pytest.mark.parametrize(
    ("control", "label"),
    [
        ("180+2", "3+2"),
        ("600", "10+0"),
        ("60", "1+0"),
        ("90+1", "1.5+1"),
        ("1/259200", "3 days/move"),
        ("1/86400", "1 day/move"),
        ("", "?"),
    ],
)
def test_time_control_labels(control: str, label: str) -> None:
    assert time_control_label(control) == label
