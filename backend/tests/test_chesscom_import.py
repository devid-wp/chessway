"""Connecting a Chess.com account and importing its game history through the API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.types import utcnow
from app.main import app
from app.modules.chesscom.importer import archive_needs_fetch, insert_games, month_end
from app.modules.chesscom.models import (
    ArchiveStatus,
    ChessComAccount,
    GameArchiveSync,
    ImportStatus,
)
from app.modules.chesscom.service import ImportManager
from app.modules.games.models import GameOutcome, GameSource, ImportedGame, PlayerColor
from tests.conftest import FakeGoogle, csrf_headers, make_settings, sign_in
from tests.fakes.chesscom import FakeChessCom, make_game

pytestmark = pytest.mark.anyio

ACCOUNT = "/api/v1/chesscom/account"


def jan(day: int) -> datetime:
    return datetime(2024, 1, day, 12, tzinfo=UTC)


def dec(day: int) -> datetime:
    return datetime(2023, 12, day, 12, tzinfo=UTC)


def seed_history(fake: FakeChessCom) -> None:
    fake.add_player("ada")
    fake.add_games("ada", 2023, 12, make_game(1, end=dec(5)), make_game(2, end=dec(20)))
    fake.add_games(
        "ada",
        2024,
        1,
        make_game(
            3,
            end=jan(3),
            white="opponent",
            black="ada",
            white_result="win",
            black_result="checkmated",
        ),
        make_game(4, end=jan(9), rules="chess960"),
    )


async def signed_in(
    api: httpx.AsyncClient, fake_google: FakeGoogle, **claims: str
) -> dict[str, str]:
    await sign_in(api, fake_google, **claims)
    return await csrf_headers(api)


async def connect(
    api: httpx.AsyncClient,
    headers: dict[str, str],
    manager: ImportManager,
    username: str = "ada",
) -> httpx.Response:
    response = await api.put(ACCOUNT, json={"username": username}, headers=headers)
    await manager.jobs.wait_all()
    return response


async def status(api: httpx.AsyncClient) -> dict[str, object]:
    response = await api.get(ACCOUNT)
    assert response.status_code == 200, response.text
    connection = response.json()["connection"]
    assert connection is not None
    return dict(connection)


async def sync(
    api: httpx.AsyncClient, headers: dict[str, str], manager: ImportManager
) -> httpx.Response:
    response = await api.post(f"{ACCOUNT}/sync", headers=headers)
    await manager.jobs.wait_all()
    return response


@asynccontextmanager
async def other_client() -> AsyncIterator[httpx.AsyncClient]:
    """A second browser (separate cookie jar) against the same overridden app."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


# --- Connection ----------------------------------------------------------------------
async def test_connect_imports_full_history_chronologically(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)

    response = await connect(api, headers, import_manager, username="  ADA ")
    assert response.status_code == 201, response.text
    assert response.json()["username"] == "ada"
    assert response.json()["sync"]["status"] in ("running", "completed")

    connection = await status(api)
    assert connection["display_name"] == "Ada Player"
    assert connection["avatar_url"] == "https://images.chesscomfiles.com/uploads/ada.png"
    assert connection["games_imported"] == 3
    assert connection["archives_known"] == 2
    assert connection["archives_failed"] == 0
    assert connection["last_synced_at"] is not None
    assert "not affiliated" in str(connection["disclaimer"])
    sync_state = connection["sync"]
    assert isinstance(sync_state, dict)
    assert sync_state["status"] == "completed"
    assert (sync_state["archives_done"], sync_state["archives_total"]) == (2, 2)
    assert sync_state["games_added"] == 3
    # Oldest month first, one request at a time.
    assert [month for month, _ in fake_chesscom.month_requests()] == ["2023/12", "2024/01"]

    games = (await api.get("/api/v1/games")).json()
    assert games["total"] == 3
    assert [g["game_url"].rsplit("/", 1)[1] for g in games["items"]] == ["3", "2", "1"]
    newest = games["items"][0]
    assert newest["user_color"] == "black"
    assert newest["result"] == "loss"
    assert newest["opponent_username"] == "opponent"

    archives = (await api.get(f"{ACCOUNT}/archives")).json()
    assert [(a["year"], a["month"], a["games_imported"], a["games_skipped"]) for a in archives] == [
        (2024, 1, 1, 1),
        (2023, 12, 2, 0),
    ]
    assert all(a["status"] == "completed" for a in archives)


async def test_no_connection_yet(api: httpx.AsyncClient, fake_google: FakeGoogle) -> None:
    await signed_in(api, fake_google)
    response = await api.get(ACCOUNT)
    assert response.status_code == 200
    assert response.json()["connection"] is None
    assert (await api.get(f"{ACCOUNT}/archives")).json()["code"] == "chesscom_not_connected"
    assert (await api.get("/api/v1/games")).json()["total"] == 0


async def test_preview_profile(
    api: httpx.AsyncClient, fake_google: FakeGoogle, fake_chesscom: FakeChessCom
) -> None:
    fake_chesscom.add_player("ada", title="WFM")
    await signed_in(api, fake_google)
    response = await api.get("/api/v1/chesscom/profile", params={"username": "Ada"})
    assert response.status_code == 200
    assert response.json()["title"] == "WFM"
    missing = await api.get("/api/v1/chesscom/profile", params={"username": "nobody"})
    assert missing.status_code == 404
    assert missing.json()["code"] == "chesscom_profile_not_found"


@pytest.mark.parametrize("username", ["ab", "has space", "a" * 26, "../../x", "ünïcode"])
async def test_invalid_usernames(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    username: str,
) -> None:
    headers = await signed_in(api, fake_google)
    response = await connect(api, headers, import_manager, username=username)
    assert response.status_code == 422
    preview = await api.get("/api/v1/chesscom/profile", params={"username": username})
    assert preview.status_code == 422
    assert preview.json()["code"] == "chesscom_invalid_username"
    assert fake_chesscom.requests == []


async def test_unknown_and_closed_profiles_are_not_connected(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    fake_chesscom.add_player("closed")
    fake_chesscom.gone.add("closed")
    headers = await signed_in(api, fake_google)

    missing = await connect(api, headers, import_manager, username="nobody")
    assert missing.status_code == 404
    assert missing.json()["code"] == "chesscom_profile_not_found"
    closed = await connect(api, headers, import_manager, username="closed")
    assert closed.status_code == 404
    assert closed.json()["code"] == "chesscom_profile_unavailable"
    assert await db.scalar(select(func.count()).select_from(ChessComAccount)) == 0


async def test_chesscom_outage_is_reported(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    fake_chesscom.add_player("ada")
    fake_chesscom.fail("/pub/player/ada", *[503] * 10)
    headers = await signed_in(api, fake_google)
    response = await connect(api, headers, import_manager)
    assert response.status_code == 503
    assert response.json()["code"] == "chesscom_unavailable"


async def test_connect_requires_session_and_csrf(
    api: httpx.AsyncClient, fake_google: FakeGoogle, fake_chesscom: FakeChessCom
) -> None:
    fake_chesscom.add_player("ada")
    assert (await api.put(ACCOUNT, json={"username": "ada"})).status_code == 401
    assert (await api.get(ACCOUNT)).status_code == 401
    assert (await api.get("/api/v1/games")).status_code == 401
    assert (await api.post(f"{ACCOUNT}/sync")).status_code == 401

    await sign_in(api, fake_google)
    no_csrf = await api.put(
        ACCOUNT, json={"username": "ada"}, headers={"Origin": "http://localhost:3000"}
    )
    assert no_csrf.status_code == 403
    assert (await api.post(f"{ACCOUNT}/sync")).status_code == 403
    assert (await api.delete(ACCOUNT)).status_code == 403
    assert fake_chesscom.requests == []


async def test_one_chesscom_account_per_user(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    fake_chesscom.add_player("other")
    headers = await signed_in(api, fake_google)
    assert (await connect(api, headers, import_manager)).status_code == 201

    again = await connect(api, headers, import_manager, username="ADA")
    assert again.status_code == 200
    different = await connect(api, headers, import_manager, username="other")
    assert different.status_code == 409
    assert different.json()["code"] == "chesscom_already_connected"


# --- Synchronization -------------------------------------------------------------------
async def test_resync_never_duplicates_and_skips_final_months(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    month_requests = len(fake_chesscom.month_requests())

    response = await sync(api, headers, import_manager)
    assert response.status_code == 202, response.text
    connection = await status(api)
    assert connection["games_imported"] == 3
    assert connection["sync"]["games_added"] == 0  # type: ignore[index]
    # 2023-12 and 2024-01 ended long ago: never fetched again.
    assert len(fake_chesscom.month_requests()) == month_requests
    assert await db.scalar(select(func.count()).select_from(ImportedGame)) == 3


async def test_incremental_sync_of_the_current_month(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    now = utcnow()
    seed_history(fake_chesscom)
    fake_chesscom.add_games(
        "ada", now.year, now.month, make_game(10, end=now - timedelta(minutes=5))
    )
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    assert (await status(api))["games_imported"] == 4
    current = f"{now.year:04d}/{now.month:02d}"

    # A new game this month: only the current month is fetched again (conditionally).
    fake_chesscom.add_games(
        "ada", now.year, now.month, make_game(11, end=now - timedelta(minutes=1))
    )
    fake_chesscom.requests.clear()
    await sync(api, headers, import_manager)
    requests = fake_chesscom.month_requests()
    assert [month for month, _ in requests] == [current]
    assert requests[0][1] is not None  # If-None-Match sent
    connection = await status(api)
    assert connection["games_imported"] == 5
    assert connection["sync"]["games_added"] == 1  # type: ignore[index]

    # Nothing new: Chess.com answers 304 Not Modified.
    fake_chesscom.requests.clear()
    await sync(api, headers, import_manager)
    assert [month for month, _ in fake_chesscom.month_requests()] == [current]
    assert (await status(api))["games_imported"] == 5


async def test_new_months_are_picked_up(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    fake_chesscom.add_games("ada", 2024, 2, make_game(20, end=datetime(2024, 2, 2, tzinfo=UTC)))
    fake_chesscom.requests.clear()
    await sync(api, headers, import_manager)
    assert [m for m, _ in fake_chesscom.month_requests()] == ["2024/02"]
    assert (await status(api))["games_imported"] == 4


async def test_interrupted_import_resumes_where_it_stopped(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    fake_chesscom.add_games("ada", 2024, 2, make_game(20, end=datetime(2024, 2, 2, tzinfo=UTC)))
    # 2024-01 keeps failing: the run stops there.
    fake_chesscom.fail("/pub/player/ada/games/2024/01", *[503] * 5)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)

    connection = await status(api)
    sync_state = connection["sync"]
    assert isinstance(sync_state, dict)
    assert sync_state["status"] == "failed"
    assert sync_state["error_code"] == "chesscom_unavailable"
    assert sync_state["archives_done"] == 1
    assert connection["games_imported"] == 2  # December was committed
    assert connection["last_synced_at"] is None

    fake_chesscom.requests.clear()
    response = await sync(api, headers, import_manager)
    assert response.status_code == 202
    # December is done and final; the run continues with January.
    assert [m for m, _ in fake_chesscom.month_requests()] == ["2024/01", "2024/02"]
    connection = await status(api)
    assert connection["sync"]["status"] == "completed"  # type: ignore[index]
    assert connection["games_imported"] == 4


async def test_missing_archive_is_recorded_and_retried(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    fake_chesscom.fail("/pub/player/ada/games/2023/12", 404)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)

    connection = await status(api)
    assert connection["sync"]["status"] == "failed"  # type: ignore[index]
    assert connection["sync"]["error_code"] == "archives_failed"  # type: ignore[index]
    assert connection["archives_failed"] == 1
    assert connection["games_imported"] == 1
    archives = (await api.get(f"{ACCOUNT}/archives")).json()
    assert archives[1]["status"] == "failed"
    assert archives[1]["error_code"] == "chesscom_archive_not_found"

    await sync(api, headers, import_manager)
    connection = await status(api)
    assert connection["sync"]["status"] == "completed"  # type: ignore[index]
    assert connection["games_imported"] == 3


async def test_crashed_import_is_reported_and_resumable(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    # Simulate a process that died mid-import: running, heartbeat long gone.
    await db.execute(
        update(ChessComAccount).values(
            import_status=ImportStatus.RUNNING,
            import_heartbeat_at=utcnow() - timedelta(hours=1),
        )
    )
    await db.commit()

    assert (await status(api))["sync"]["status"] == "interrupted"  # type: ignore[index]
    assert await import_manager.resume_interrupted() == 1
    await import_manager.jobs.wait_all()
    assert (await status(api))["sync"]["status"] == "completed"  # type: ignore[index]


async def test_only_one_run_per_account(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    account_id = await db.scalar(select(ChessComAccount.id))
    assert account_id is not None

    # Another worker holds a fresh claim.
    assert await import_manager.importer.claim(account_id) is True
    assert await import_manager.importer.claim(account_id) is False
    response = await api.post(f"{ACCOUNT}/sync", headers=headers)
    assert response.status_code == 409
    assert response.json()["code"] == "sync_in_progress"
    assert await import_manager.resume_interrupted() == 0


async def test_manual_sync_cooldown(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    import_manager.settings = make_settings(chesscom_sync_cooldown_seconds=60)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    connection = await status(api)
    assert isinstance(connection["sync_available_in"], int)

    response = await api.post(f"{ACCOUNT}/sync", headers=headers)
    assert response.status_code == 429
    assert response.json()["code"] == "sync_cooldown"
    assert 0 < int(response.headers["Retry-After"]) <= 61


async def test_profile_closed_during_sync(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    fake_chesscom.gone.add("ada")
    await sync(api, headers, import_manager)
    connection = await status(api)
    assert connection["sync"]["status"] == "failed"  # type: ignore[index]
    assert connection["sync"]["error_code"] == "chesscom_profile_unavailable"  # type: ignore[index]
    # Already imported games stay.
    assert connection["games_imported"] == 3


# --- Disconnect, isolation, constraints -----------------------------------------------------
async def test_disconnect_deletes_imported_games(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)

    assert (await api.delete(ACCOUNT, headers=headers)).status_code == 204
    assert (await api.get(ACCOUNT)).json()["connection"] is None
    assert (await api.get("/api/v1/games")).json()["total"] == 0
    for model in (ImportedGame, GameArchiveSync, ChessComAccount):
        assert await db.scalar(select(func.count()).select_from(model)) == 0
    assert (await api.delete(ACCOUNT, headers=headers)).status_code == 404


async def test_users_never_see_each_others_games(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
) -> None:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    game_id = (await api.get("/api/v1/games")).json()["items"][0]["id"]

    async with other_client() as other:
        await sign_in(other, fake_google, sub="someone-else", email="bob@example.com")
        assert (await other.get("/api/v1/games")).json()["total"] == 0
        assert (await other.get(ACCOUNT)).json()["connection"] is None
        for path in (
            f"/api/v1/games/{game_id}",
            f"/api/v1/games/{game_id}/analysis",
            f"/api/v1/coach/games/{game_id}/context",
        ):
            response = await other.get(path)
            assert response.status_code == 404, path
            assert response.json()["code"] == "game_not_found"
        other_headers = await csrf_headers(other)
        start = await other.post(
            f"/api/v1/games/{game_id}/analysis", json={}, headers=other_headers
        )
        assert start.status_code == 404

        # The same public username can be connected by another user: own copies.
        assert (await connect(other, other_headers, import_manager)).status_code == 201
        assert (await other.get("/api/v1/games")).json()["total"] == 3
    assert (await api.get("/api/v1/games")).json()["total"] == 3


def _game(account: ChessComAccount, external_id: str = "live/1") -> dict[str, object]:
    return {
        "id": __import__("uuid").uuid4(),
        "user_id": account.user_id,
        "chesscom_account_id": account.id,
        "source": GameSource.CHESSCOM,
        "external_id": external_id,
        "game_url": f"https://www.chess.com/game/{external_id}",
        "archive_year": 2024,
        "archive_month": 1,
        "white_username": "ada",
        "black_username": "bob",
        "white_rating": 1500,
        "black_rating": 1500,
        "white_result": "win",
        "black_result": "resigned",
        "user_color": PlayerColor.WHITE,
        "opponent_username": "bob",
        "result": GameOutcome.WIN,
        "time_control": "180",
        "time_class": "blitz",
        "rules": "chess",
        "rated": True,
        "started_at": None,
        "ended_at": jan(1),
        "eco": None,
        "opening_name": None,
        "opening_url": None,
        "initial_fen": None,
        "ply_count": 2,
        "pgn": "1. e4 e5 *",
        "imported_at": utcnow(),
    }


async def test_database_rejects_duplicate_games(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    fake_chesscom.add_player("ada")
    headers = await signed_in(api, fake_google)
    await connect(api, headers, import_manager)
    account = await db.scalar(select(ChessComAccount))
    assert account is not None
    account_id = account.id

    assert await insert_games(db, [_game(account), _game(account, "live/2")]) == 2
    # ON CONFLICT DO NOTHING: re-inserting is a no-op, not an error.
    assert await insert_games(db, [_game(account), _game(account, "live/3")]) == 1
    await db.commit()

    db.add(ImportedGame(**_game(account)))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()

    db.add(GameArchiveSync(account_id=account_id, year=2024, month=13))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()

    db.add(GameArchiveSync(account_id=account_id, year=2024, month=1))
    db.add(GameArchiveSync(account_id=account_id, year=2024, month=1))
    with pytest.raises(IntegrityError):
        await db.commit()


def test_archive_finality_rule() -> None:
    row = GameArchiveSync(year=2024, month=1, status=ArchiveStatus.COMPLETED)
    assert month_end(2024, 1) == datetime(2024, 2, 1, tzinfo=UTC)
    assert month_end(2024, 12) == datetime(2025, 1, 1, tzinfo=UTC)

    row.last_synced_at = datetime(2024, 1, 31, 23, tzinfo=UTC)  # month still running
    assert archive_needs_fetch(row) is True
    row.last_synced_at = datetime(2024, 2, 1, 3, tzinfo=UTC)  # within the grace period
    assert archive_needs_fetch(row) is True
    row.last_synced_at = datetime(2024, 2, 2, tzinfo=UTC)
    assert archive_needs_fetch(row) is False
    row.status = ArchiveStatus.FAILED
    assert archive_needs_fetch(row) is True
