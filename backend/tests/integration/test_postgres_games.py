"""Chess.com import behaviour that depends on PostgreSQL itself.

- `INSERT ... ON CONFLICT DO NOTHING` against the real unique constraint,
  including two transactions inserting the same games at once;
- the conditional-UPDATE claim under concurrent callers (one winner);
- native types (uuid, timestamptz, jsonb) and ON DELETE CASCADE chains.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.types import utcnow
from app.modules.analysis.models import AnalysisStatus, GameAnalysis
from app.modules.chesscom.importer import insert_games
from app.modules.chesscom.models import ChessComAccount
from app.modules.chesscom.service import ImportManager
from app.modules.games.models import ImportedGame
from tests.conftest import FakeGoogle
from tests.fakes.chesscom import FakeChessCom, make_game
from tests.test_chesscom_import import _game, connect, seed_history, signed_in

pytestmark = pytest.mark.anyio


async def _account(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> ChessComAccount:
    seed_history(fake_chesscom)
    headers = await signed_in(api, fake_google)
    assert (await connect(api, headers, import_manager)).status_code == 201
    account: ChessComAccount | None = await db.scalar(select(ChessComAccount))
    assert account is not None
    return account


async def test_import_on_postgres(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    account = await _account(api, fake_google, fake_chesscom, import_manager, db)
    assert await db.scalar(select(func.count()).select_from(ImportedGame)) == 3
    types: dict[str, str] = dict(
        (
            await db.execute(
                text(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_name = 'imported_games'"
                )
            )
        ).all()
    )
    assert types["id"] == "uuid"
    assert types["ended_at"] == "timestamp with time zone"
    assert types["pgn"] == "text"
    # Sync again: nothing new, nothing duplicated.
    await import_manager.start(account.id)
    await import_manager.jobs.wait_all()
    assert await db.scalar(select(func.count()).select_from(ImportedGame)) == 3


async def test_concurrent_inserts_of_the_same_games(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    account = await _account(api, fake_google, fake_chesscom, import_manager, db)
    rows = [_game(account, f"live/{900 + i}") for i in range(50)]

    async def insert() -> int:
        async with session_factory() as session:
            fresh: list[dict[str, Any]] = [{**row, "id": uuid.uuid4()} for row in rows]
            inserted = await insert_games(session, fresh)
            await asyncio.sleep(0.05)  # hold the transaction open
            await session.commit()
            return inserted

    results = await asyncio.gather(*(insert() for _ in range(4)))
    assert sum(results) == 50
    stored = await db.scalar(
        select(func.count())
        .select_from(ImportedGame)
        .where(ImportedGame.external_id.like("live/9%"))
    )
    assert stored == 50


async def test_concurrent_claims_have_one_winner(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    account = await _account(api, fake_google, fake_chesscom, import_manager, db)
    claims = await asyncio.gather(*(import_manager.importer.claim(account.id) for _ in range(8)))
    assert claims.count(True) == 1


async def test_jsonb_analysis_and_cascades(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    account = await _account(api, fake_google, fake_chesscom, import_manager, db)
    game_id = await db.scalar(select(ImportedGame.id).limit(1))
    assert game_id is not None
    positions = [{"ply": 0, "fen": "x", "cp": 12, "pv": ["e4", "e5"]}]
    db.add(
        GameAnalysis(
            game_id=game_id,
            depth=10,
            status=AnalysisStatus.COMPLETED,
            positions=positions,
            completed_at=utcnow(),
        )
    )
    await db.commit()
    kind = await db.scalar(
        text("SELECT jsonb_typeof(positions) FROM game_analyses WHERE game_id = :g"),
        {"g": game_id},
    )
    assert kind == "array"

    await db.execute(text("DELETE FROM chesscom_accounts WHERE id = :id"), {"id": account.id})
    await db.commit()
    for table in ("imported_games", "game_analyses", "chesscom_archive_syncs"):
        assert await db.scalar(text(f"SELECT count(*) FROM {table}")) == 0


async def test_unique_constraint_is_per_user(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    fake_chesscom.add_games("ada", 2024, 5, make_game(55))
    account = await _account(api, fake_google, fake_chesscom, import_manager, db)
    other_user = uuid.uuid4()
    await db.execute(
        text(
            "INSERT INTO users (id, username, display_name, email_verified, status, created_at, "
            "updated_at) VALUES (:id, 'bob', 'Bob', false, 'active', now(), now())"
        ),
        {"id": other_user},
    )
    row = _game(account, "live/55")
    row.update(user_id=other_user, chesscom_account_id=None)
    assert await insert_games(db, [row]) == 1
    await db.commit()


async def test_insert_count_ignores_skipped_duplicates(
    api: httpx.AsyncClient,
    fake_google: FakeGoogle,
    fake_chesscom: FakeChessCom,
    import_manager: ImportManager,
    db: AsyncSession,
) -> None:
    """The returned count is rows actually inserted: overlap is skipped, not counted."""
    account = await _account(api, fake_google, fake_chesscom, import_manager, db)
    first = [_game(account, f"live/{700 + i}") for i in range(3)]
    assert await insert_games(db, first) == 3
    overlap = [{**row, "id": uuid.uuid4()} for row in first[1:]] + [_game(account, "live/703")]
    assert await insert_games(db, overlap) == 1
    assert await insert_games(db, []) == 0
    await db.commit()
