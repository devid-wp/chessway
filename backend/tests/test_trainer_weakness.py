"""Weakness profile: topic detection, evidence thresholds, honesty and user isolation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import chess
import httpx
import pytest

from app.main import app
from app.modules.analysis.service import AnalysisManager
from app.modules.chesscom.service import ImportManager
from app.modules.trainer import themes
from app.modules.trainer.schemas import WeaknessProfile
from app.modules.trainer.weakness import (
    MIN_POSITIONS,
    GameStats,
    Moment,
    build_profile,
)
from tests.conftest import FakeGoogle, sign_in
from tests.fakes.chesscom import SCHOLARS_MATE, FakeChessCom, make_game
from tests.fakes.engine import FakeEngine
from tests.test_chesscom_import import connect, signed_in
from tests.test_insights import analyse

pytestmark = pytest.mark.anyio

URL = "/api/v1/trainer/weaknesses"


# --- Geometry detectors -------------------------------------------------------------


def test_hanging_piece_is_detected_only_when_undefended() -> None:
    # White's knight on e5 is attacked by the d6 pawn; Black takes it.
    board = chess.Board("4k3/8/3p4/4N3/8/8/8/4K3 b - - 0 1")
    capture = chess.Move.from_uci("d6e5")
    assert themes._is_hanging(board, capture, chess.WHITE)
    # Defended by a rook, but a pawn is cheaper than a knight: still a lost piece.
    defended = chess.Board("4k3/8/3p4/4N3/8/8/8/4RK2 b - - 0 1")
    assert themes._is_hanging(defended, capture, chess.WHITE)
    # A rook defended by a pawn, attacked by a bishop of equal-or-lower worth: fine.
    equal = chess.Board("4k3/8/8/3b4/2P5/8/8/R3K3 b - - 0 1")
    assert not themes._is_hanging(equal, chess.Move.from_uci("d5a2"), chess.WHITE)


def test_knight_fork_is_recognised() -> None:
    # Nb5 attacks neither rook nor king: not a fork.
    board = chess.Board("r3k2r/8/8/8/3N4/8/8/4K3 w - - 0 1")
    assert not themes._is_fork(board, chess.Move.from_uci("d4b5"))
    # Nd4-f5? attacks nothing of value; Nd5-c7 is the royal fork below.
    # Royal fork: Nc7+ hits the king on e8 and the rook on a8.
    royal = chess.Board("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1")
    assert themes._is_fork(royal, chess.Move.from_uci("d5c7"))


def test_back_rank_mate_needs_a_rook_or_queen_on_the_back_rank() -> None:
    mate = chess.Board("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
    mate.push_san("Ra8#")
    assert themes._is_back_rank_mate(mate)
    other = chess.Board("7k/8/6K1/8/8/8/8/7Q w - - 0 1")
    other.push_san("Qh7#")
    assert not themes._is_back_rank_mate(other)  # queen mate, not delivered along the rank
    assert not themes._is_back_rank_mate(chess.Board())


def test_pin_and_discovered_check() -> None:
    pin = chess.Board("4k3/4n3/8/8/8/8/8/R3KB2 w - - 0 1")
    assert themes._creates_pin(pin, chess.Move.from_uci("a1e1"))
    disc = chess.Board("4k3/8/8/8/8/8/4B3/4RK2 w - - 0 1")
    assert themes._is_discovered_check(disc, chess.Move.from_uci("e2d3"))
    assert not themes._is_discovered_check(disc, chess.Move.from_uci("e1d1"))


def test_unusable_data_yields_no_topics() -> None:
    assert themes.detect_topics({}, {}, category=None, phase=None, win_chance_before=50) == []
    before = {"fen": chess.STARTING_FEN, "best_move_uci": "e2e4"}
    assert (
        themes.detect_topics(
            before,
            {"move_uci": "e2e5"},
            category="positional_slip",
            phase="opening",
            win_chance_before=50,
        )
        == []
    )


# --- Aggregation (pure, hand-made evidence) --------------------------------------------


def _moment(game: uuid.UUID, ply: int, topics: list[str], when: datetime) -> Moment:
    return Moment(
        game_id=game,
        ply=ply,
        san="Nf3",
        best_move_san="e4",
        best_move_uci="e2e4",
        uci="g1f3",
        fen_before=chess.STARTING_FEN,
        category="lost_material",
        phase="middlegame",
        annotation="blunder",
        win_chance_loss=35.0,
        win_chance_before=60.0,
        user_color="white",
        ended_at=when,
        topics=topics,
    )


def _games(count: int) -> tuple[list[uuid.UUID], list[GameStats]]:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    ids = [uuid.uuid4() for _ in range(count)]
    stats = [
        GameStats(
            ids[i],
            start + timedelta(days=i),
            "C20",
            "King's Pawn",
            {"all": 30, "opening": 10, "endgame": 12},
        )
        for i in range(count)
    ]
    return ids, stats


def _topic(profile: WeaknessProfile, name: str):  # type: ignore[no-untyped-def]
    return next(t for t in profile.topics if t.topic == name)


def test_nothing_is_claimed_before_enough_games_are_analysed() -> None:
    ids, stats = _games(2)
    moments = [_moment(ids[0], p, ["forks"], stats[0].ended_at) for p in range(1, 9)]
    profile = build_profile(moments, stats, total_games=10)
    assert profile.ready is False
    assert profile.topics == [] and profile.focus is None
    assert profile.not_assessed  # honest list of what is not measured


def test_single_game_pile_up_is_not_a_pattern() -> None:
    ids, stats = _games(4)
    moments = [_moment(ids[0], p, ["forks"], stats[0].ended_at) for p in range(1, 9)]
    topic = _topic(build_profile(moments, stats, total_games=4), "forks")
    assert topic.relevant_positions == 8 and topic.games == 1
    assert topic.status == "insufficient_evidence" and topic.confidence == "low"


def test_too_few_positions_is_insufficient() -> None:
    ids, stats = _games(4)
    moments = [_moment(ids[i], 5, ["forks"], stats[i].ended_at) for i in range(MIN_POSITIONS - 1)]
    assert _topic(build_profile(moments, stats, total_games=4), "forks").status == (
        "insufficient_evidence"
    )


def test_moderate_then_recurring_with_confidence() -> None:
    ids, stats = _games(5)
    three = [_moment(ids[i], 5, ["forks"], stats[i].ended_at) for i in range(3)]
    topic = _topic(build_profile(three, stats, total_games=5), "forks")
    assert (topic.status, topic.confidence) == ("moderate", "low")
    assert topic.rate_per_100_moves == 2.0  # 3 mistakes over 150 moves
    four = [_moment(ids[i], 5, ["forks"], stats[i].ended_at) for i in range(4)]
    profile = build_profile(four, stats, total_games=5)
    topic = _topic(profile, "forks")
    assert (topic.status, topic.confidence) == ("moderate", "medium")
    assert profile.focus == "forks"

    many = [_moment(ids[i % 5], 5 + i, ["forks"], stats[i % 5].ended_at) for i in range(9)]
    topic = _topic(build_profile(many, stats, total_games=5), "forks")
    assert (topic.status, topic.confidence) == ("recurring", "high")


def test_shallow_analysis_caps_confidence() -> None:
    ids, stats = _games(5)
    many = [_moment(ids[i % 5], 5 + i, ["forks"], stats[i % 5].ended_at) for i in range(9)]
    topic = _topic(build_profile(many, stats, total_games=5, min_depth=6), "forks")
    assert topic.status == "recurring" and topic.confidence == "low"


def test_phase_topics_need_enough_moves_in_that_phase() -> None:
    ids, stats = _games(4)
    for s in stats:
        s.moves["endgame"] = 2
    moments = [_moment(ids[i], 40, ["endgame_defense"], stats[i].ended_at) for i in range(4)]
    topic = _topic(build_profile(moments, stats, total_games=4), "endgame_defense")
    assert topic.status == "insufficient_evidence" and topic.moves_in_scope == 8


def test_improving_requires_a_clearly_lower_recent_rate() -> None:
    ids, stats = _games(8)
    old = [_moment(ids[i % 4], 5 + i, ["forks"], stats[i % 4].ended_at) for i in range(6)]
    recent = [_moment(ids[7], 9, ["forks"], stats[7].ended_at)]
    topic = _topic(build_profile(old + recent, stats, total_games=8), "forks")
    assert topic.trend == "improving" and topic.status == "improving"
    same = [_moment(ids[i], 5, ["forks"], stats[i].ended_at) for i in range(8)]
    steady = _topic(build_profile(same, stats, total_games=8), "forks")
    assert steady.trend == "steady" and steady.status == "recurring"


def test_classification_is_deterministic_and_order_independent() -> None:
    ids, stats = _games(5)
    moments = [
        _moment(ids[i % 5], 5 + i, ["forks", "hanging_pieces"], stats[i % 5].ended_at)
        for i in range(6)
    ]
    first = build_profile(moments, stats, total_games=5)
    second = build_profile(list(reversed(moments)), list(reversed(stats)), total_games=5)
    assert [(t.topic, t.status, t.relevant_positions) for t in first.topics] == [
        (t.topic, t.status, t.relevant_positions) for t in second.topics
    ]


def test_opening_hotspots_need_repeats_in_two_games() -> None:
    ids, stats = _games(4)
    one = [_moment(ids[0], 6, ["opening_development"], stats[0].ended_at)]
    for m in one:
        m.phase = "opening"
    assert build_profile(one, stats, total_games=4).opening_hotspots == []
    two = [_moment(ids[i], 6, [], stats[i].ended_at) for i in range(2)]
    for m in two:
        m.phase = "opening"
    spots = build_profile(two, stats, total_games=4).opening_hotspots
    assert len(spots) == 1 and spots[0].games_with_errors == 2 and spots[0].games_played == 4


# --- End to end through the API ----------------------------------------------------------


@pytest.fixture
async def analysed_games(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    fake_engine: FakeEngine,
    analysis_manager: AnalysisManager,
) -> list[str]:
    fake_chesscom.add_player("ada")
    for number in range(1, 5):
        fake_chesscom.add_games(
            "ada", 2024, 1, make_game(number, moves=SCHOLARS_MATE, black_result="checkmated")
        )
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    ids = [item["id"] for item in (await api.get("/api/v1/games")).json()["items"]]
    board = chess.Board()
    board.push_san("e4")
    fake_engine.scores[board.fen()] = -900  # 1.e4 is a blunder in every game
    await analyse(api, ids, headers, analysis_manager)
    return ids


async def test_profile_from_real_stored_analyses(
    api: httpx.AsyncClient, analysed_games: list[str]
) -> None:
    data = (await api.get(URL)).json()
    assert data["ready"] is True and data["analyzed_games"] == 4
    assert data["mistakes_considered"] == 4  # one blunder per game, the player's own
    assert data["min_depth"] == 12
    by_topic = {t["topic"]: t for t in data["topics"]}
    # Every topic is always reported with its sample size, never a bare label.
    assert set(by_topic) == {t.id for t in themes.TOPICS}
    assert all("relevant_positions" in t and "games" in t for t in data["topics"])
    assert data["methodology"] and data["not_assessed"]
    for example in (e for t in data["topics"] for e in t["examples"]):
        assert example["san"] == "e4" and example["fen_before"] == chess.STARTING_FEN


async def test_unanalysed_account_gets_no_profile(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google)
    data = (await api.get(URL)).json()
    assert data["ready"] is False and data["topics"] == [] and data["focus"] is None


async def test_other_users_see_nothing_of_it(
    api: httpx.AsyncClient, fake_google: FakeGoogle, analysed_games: list[str]
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as eve:
        await sign_in(eve, fake_google, sub="google-sub-2", email="eve@example.com")
        data = (await eve.get(URL)).json()
    assert (data["total_games"], data["analyzed_games"], data["mistakes_considered"]) == (0, 0, 0)
    assert data["topics"] == []


async def test_requires_sign_in(api: httpx.AsyncClient) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as anonymous:
        assert (await anonymous.get(URL)).status_code == 401
