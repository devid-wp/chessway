"""Chess.com PubAPI client: validation, endpoints, retries and error mapping."""

from __future__ import annotations

import httpx
import pytest

from app.modules.chesscom.client import (
    ArchiveMonth,
    ArchiveNotFoundError,
    ChessComClient,
    InvalidUsernameError,
    ProfileGoneError,
    ProfileNotFoundError,
    RateLimitedError,
    UnavailableError,
    normalize_username,
    parse_archive_list,
)
from tests.conftest import make_settings
from tests.fakes.chesscom import FakeChessCom, make_game

pytestmark = pytest.mark.anyio


def _client(fake: FakeChessCom, sleeps: list[float], **overrides: object) -> ChessComClient:
    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)

    settings = make_settings(**{"chesscom_request_interval_seconds": 0, **overrides})
    return ChessComClient(settings, transport=httpx.MockTransport(fake.handler), sleep=_sleep)


@pytest.mark.parametrize("name", ["ab", "a" * 26, "bad name", "../etc", "ünï", "a/b", ""])
def test_invalid_usernames_are_rejected(name: str) -> None:
    with pytest.raises(InvalidUsernameError):
        normalize_username(name)


def test_usernames_are_normalized() -> None:
    assert normalize_username("  Hikaru ") == "hikaru"
    assert normalize_username("Some_User-1") == "some_user-1"


async def test_profile_is_parsed(fake_chesscom: FakeChessCom, sleeps: list[float]) -> None:
    fake_chesscom.add_player("Hikaru", title="GM", name="Hikaru Nakamura")
    client = _client(fake_chesscom, sleeps)
    profile = await client.get_profile("HIKARU")
    await client.aclose()

    assert profile.username == "hikaru"
    assert profile.name == "Hikaru Nakamura"
    assert profile.title == "GM"
    assert profile.avatar_url == "https://images.chesscomfiles.com/uploads/hikaru.png"
    assert profile.joined_at is not None
    request = fake_chesscom.requests[0]
    assert request.url.path == "/pub/player/hikaru"
    assert "Chessway" in request.headers["user-agent"]
    assert "not affiliated" in request.headers["user-agent"]
    assert "authorization" not in request.headers


async def test_profile_without_https_avatar_drops_it(
    fake_chesscom: FakeChessCom, sleeps: list[float]
) -> None:
    fake_chesscom.add_player("ada", avatar="http://insecure.example/a.png")
    del fake_chesscom.profiles["ada"]["name"]
    client = _client(fake_chesscom, sleeps)
    profile = await client.get_profile("ada")
    await client.aclose()
    assert profile.avatar_url is None
    assert profile.name is None


async def test_missing_and_closed_profiles(
    fake_chesscom: FakeChessCom, sleeps: list[float]
) -> None:
    fake_chesscom.add_player("closed")
    fake_chesscom.gone.add("closed")
    client = _client(fake_chesscom, sleeps)
    with pytest.raises(ProfileNotFoundError):
        await client.get_profile("nobody")
    with pytest.raises(ProfileGoneError):
        await client.get_profile("closed")
    with pytest.raises(InvalidUsernameError):
        await client.get_profile("x")
    await client.aclose()
    # The invalid name never reached Chess.com.
    assert fake_chesscom.paths() == ["/pub/player/nobody", "/pub/player/closed"]


def test_archive_list_is_sorted_deduplicated_and_strict() -> None:
    base = "https://api.chess.com/pub/player/ada/games"
    months = parse_archive_list(
        {
            "archives": [
                f"{base}/2024/02",
                f"{base}/2023/11",
                f"{base}/2024/02",
                f"{base}/2024/13",
                "https://evil.example/whatever",
                42,
            ]
        }
    )
    assert months == [ArchiveMonth(2023, 11), ArchiveMonth(2024, 2)]


def test_archive_list_rejects_unexpected_shape() -> None:
    with pytest.raises(UnavailableError):
        parse_archive_list({"archives": "nope"})


async def test_archives_and_monthly_archive(
    fake_chesscom: FakeChessCom, sleeps: list[float]
) -> None:
    fake_chesscom.add_player("ada")
    fake_chesscom.add_games("ada", 2024, 1, make_game(1))
    fake_chesscom.add_games("ada", 2023, 12, make_game(2))
    client = _client(fake_chesscom, sleeps)

    months = await client.get_archive_months("ada")
    assert months == [ArchiveMonth(2023, 12), ArchiveMonth(2024, 1)]

    first = await client.get_monthly_archive("ada", ArchiveMonth(2024, 1))
    assert first.games is not None and len(first.games) == 1
    assert first.etag

    # Conditional request: unchanged archive -> 304, no body.
    again = await client.get_monthly_archive("ada", ArchiveMonth(2024, 1), etag=first.etag)
    assert again.not_modified
    assert again.etag == first.etag

    with pytest.raises(ArchiveNotFoundError):
        await client.get_monthly_archive("ada", ArchiveMonth(2020, 5))
    await client.aclose()


async def test_rate_limit_is_retried_after_the_advertised_delay(
    fake_chesscom: FakeChessCom, sleeps: list[float]
) -> None:
    fake_chesscom.add_player("ada")
    fake_chesscom.fail("/pub/player/ada", 429)
    fake_chesscom.retry_after = "7"
    client = _client(fake_chesscom, sleeps)
    profile = await client.get_profile("ada")
    await client.aclose()
    assert profile.username == "ada"
    assert sleeps == [7.0]
    assert len(fake_chesscom.requests) == 2


async def test_server_errors_back_off_then_give_up(
    fake_chesscom: FakeChessCom, sleeps: list[float]
) -> None:
    fake_chesscom.add_player("ada")
    fake_chesscom.fail("/pub/player/ada", 500, 502, 503)
    client = _client(fake_chesscom, sleeps, chesscom_max_retries=2)
    with pytest.raises(UnavailableError):
        await client.get_profile("ada")
    await client.aclose()
    assert sleeps == [1.0, 2.0]  # exponential backoff
    assert len(fake_chesscom.requests) == 3


async def test_persistent_rate_limit_raises(
    fake_chesscom: FakeChessCom, sleeps: list[float]
) -> None:
    fake_chesscom.add_player("ada")
    fake_chesscom.fail("/pub/player/ada", 429, 429)
    client = _client(fake_chesscom, sleeps, chesscom_max_retries=1)
    with pytest.raises(RateLimitedError):
        await client.get_profile("ada")
    await client.aclose()


async def test_network_errors_are_retried(sleeps: list[float]) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectTimeout("timed out", request=request)
        return httpx.Response(200, json={"username": "ada"})

    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)

    client = ChessComClient(
        make_settings(chesscom_request_interval_seconds=0),
        transport=httpx.MockTransport(handler),
        sleep=_sleep,
    )
    assert (await client.get_profile("ada")).username == "ada"
    await client.aclose()
    assert calls == 2


async def test_invalid_json_is_an_unavailable_error(sleeps: list[float]) -> None:
    client = ChessComClient(
        make_settings(chesscom_request_interval_seconds=0),
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"<html>")),
    )
    with pytest.raises(UnavailableError):
        await client.get_profile("ada")
    await client.aclose()


async def test_requests_are_paced(fake_chesscom: FakeChessCom, sleeps: list[float]) -> None:
    fake_chesscom.add_player("ada")
    client = _client(fake_chesscom, sleeps, chesscom_request_interval_seconds=5)
    await client.get_profile("ada")
    await client.get_profile("ada")
    await client.aclose()
    # The second request waited for (almost) the whole interval.
    assert len(sleeps) == 1 and 4 < sleeps[0] <= 5
