"""My Games: listing, filters, search, pagination and game detail."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.modules.chesscom.service import ImportManager
from tests.conftest import FakeGoogle
from tests.fakes.chesscom import FakeChessCom, make_game
from tests.test_chesscom_import import connect, signed_in

pytestmark = pytest.mark.anyio

START = datetime(2024, 3, 1, tzinfo=UTC)


@pytest.fixture
async def imported(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    fake_chesscom.add_player("ada")
    games = [
        # (id, opponent, ada's result code, opponent's code, time class)
        (1, "magnus", "win", "resigned", "bullet"),
        (2, "hikaru", "checkmated", "win", "blitz"),
        (3, "Hikaru", "agreed", "agreed", "blitz"),
        (4, "fabiano", "win", "timeout", "rapid"),
        (5, "ding_100", "timeout", "win", "daily"),
    ]
    for game_id, opponent, mine, theirs, time_class in games:
        fake_chesscom.add_games(
            "ada",
            2024,
            3,
            make_game(
                game_id,
                white="ada",
                black=opponent,
                white_result=mine,
                black_result=theirs,
                time_class=time_class,
                end=START + timedelta(hours=game_id),
                daily=time_class == "daily",
            ),
        )
    headers = await signed_in(api, fake_google)
    assert (await connect(api, headers, import_manager)).status_code == 201


async def _ids(api: httpx.AsyncClient, **params: str | int) -> list[str]:
    response = await api.get("/api/v1/games", params=params)
    assert response.status_code == 200, response.text
    return [item["game_url"].rsplit("/", 1)[1] for item in response.json()["items"]]


@pytest.mark.usefixtures("imported")
async def test_filters(api: httpx.AsyncClient) -> None:
    assert await _ids(api) == ["5", "4", "3", "2", "1"]
    assert await _ids(api, result="win") == ["4", "1"]
    assert await _ids(api, result="draw") == ["3"]
    assert await _ids(api, result="loss") == ["5", "2"]
    assert await _ids(api, time_class="bullet") == ["1"]
    assert await _ids(api, time_class="blitz") == ["3", "2"]
    assert await _ids(api, time_class="rapid") == ["4"]
    assert await _ids(api, time_class="daily") == ["5"]
    assert await _ids(api, time_class="blitz", result="loss") == ["2"]


@pytest.mark.usefixtures("imported")
async def test_search(api: httpx.AsyncClient) -> None:
    assert await _ids(api, q="hikaru") == ["3", "2"]  # case-insensitive
    assert await _ids(api, q="  MAG ") == ["1"]
    assert await _ids(api, q="morphy") == ["5", "4", "3", "2", "1"]  # opening name
    assert await _ids(api, q="c70") == ["5", "4", "3", "2", "1"]  # exact ECO
    assert await _ids(api, q="ding_") == ["5"]  # '_' is literal, not a wildcard
    assert await _ids(api, q="%") == []


@pytest.mark.usefixtures("imported")
async def test_pagination(api: httpx.AsyncClient) -> None:
    first = (await api.get("/api/v1/games", params={"page_size": 2})).json()
    assert first["total"] == 5
    assert (first["page"], first["page_size"], len(first["items"])) == (1, 2, 2)
    assert await _ids(api, page_size=2, page=3) == ["1"]
    assert await _ids(api, page_size=2, page=4) == []


@pytest.mark.usefixtures("imported")
@pytest.mark.parametrize(
    "params",
    [{"result": "won"}, {"time_class": "classical"}, {"page": 0}, {"page_size": 101}],
)
async def test_invalid_filters(api: httpx.AsyncClient, params: dict[str, str | int]) -> None:
    assert (await api.get("/api/v1/games", params=params)).status_code == 422


@pytest.mark.usefixtures("imported")
async def test_game_detail(api: httpx.AsyncClient) -> None:
    summary = (await api.get("/api/v1/games", params={"q": "fabiano"})).json()["items"][0]
    assert summary["time_control_label"] == "3+2"
    assert summary["user_rating"] == 1500
    assert summary["opponent_rating"] == 1480
    assert "pgn" not in summary

    detail = (await api.get(f"/api/v1/games/{summary['id']}")).json()
    assert detail["pgn"].startswith('[Event "Live Chess"]')
    assert detail["opening_name"] == "Ruy Lopez Opening Morphy Defense"
    assert detail["eco"] == "C70"
    assert detail["result"] == "win"
    assert detail["user_color"] == "white"
    assert detail["opponent_username"] == "fabiano"

    missing = await api.get("/api/v1/games/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    assert (await api.get("/api/v1/games/not-a-uuid")).status_code == 422
