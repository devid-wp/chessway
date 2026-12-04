"""Chess.com game-history import.

One run ("sync") of an account:

1. Claim the account: a conditional UPDATE sets `import_status = running`
   unless another run holds it with a fresh heartbeat. Only one run per
   account can exist, across tasks and processes.
2. Refresh the public profile and fetch the list of monthly archives.
3. Pick the archives that still need work, oldest first:
   - never fetched, or failed last time;
   - fetched while the month was still in progress (the current month, or a
     month whose last sync happened before it ended). These are re-fetched
     conditionally (ETag / Last-Modified), so unchanged ones cost a 304.
   A month fetched completely after it ended is final and is never fetched
   again.
4. For each archive: parse, insert with ON CONFLICT DO NOTHING on
   `(user_id, source, external_id)`, update the archive row and heartbeat,
   and COMMIT. Progress is durable per month, so an interrupted run resumes
   where it stopped and re-processing a month can't create duplicates.

Rate limiting or an unreachable Chess.com stops the run (status `failed`);
the next sync continues from the first unfinished month.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.types import utcnow
from app.modules.chesscom.client import (
    ArchiveMonth,
    ArchiveNotFoundError,
    ChessComClient,
    ChessComError,
    PlayerProfile,
)
from app.modules.chesscom.models import (
    ArchiveStatus,
    ChessComAccount,
    GameArchiveSync,
    ImportStatus,
)
from app.modules.chesscom.parsing import ParsedGame, parse_archive
from app.modules.games.models import GameOutcome, GameSource, ImportedGame, PlayerColor

logger = logging.getLogger(__name__)

SessionFactory = async_sessionmaker[AsyncSession]
Clock = Callable[[], datetime]

INSERT_CHUNK = 200
# Archives are keyed by the month a game ended (UTC). A month synced at least
# this long after it ended is considered complete.
FINAL_GRACE = timedelta(hours=6)


def month_end(year: int, month: int) -> datetime:
    """First instant (UTC) after the given month."""
    return datetime(year + month // 12, month % 12 + 1, 1, tzinfo=UTC)


def archive_needs_fetch(row: GameArchiveSync) -> bool:
    if row.status is not ArchiveStatus.COMPLETED or row.last_synced_at is None:
        return True
    return row.last_synced_at < month_end(row.year, row.month) + FINAL_GRACE


def apply_profile(account: ChessComAccount, profile: PlayerProfile, now: datetime) -> None:
    account.username = profile.username
    account.player_id = profile.player_id
    account.display_name = profile.name
    account.avatar_url = profile.avatar_url
    account.profile_url = profile.profile_url
    account.title = profile.title
    account.joined_at = profile.joined_at
    account.profile_refreshed_at = now


def _game_row(
    game: ParsedGame, account: ChessComAccount, month: ArchiveMonth, now: datetime
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "user_id": account.user_id,
        "chesscom_account_id": account.id,
        "source": GameSource.CHESSCOM,
        "external_id": game.external_id,
        "game_url": game.game_url,
        "archive_year": month.year,
        "archive_month": month.month,
        "white_username": game.white_username,
        "black_username": game.black_username,
        "white_rating": game.white_rating,
        "black_rating": game.black_rating,
        "white_result": game.white_result,
        "black_result": game.black_result,
        "user_color": PlayerColor(game.user_color),
        "opponent_username": game.opponent_username,
        "result": GameOutcome(game.result),
        "time_control": game.time_control,
        "time_class": game.time_class,
        "rules": game.rules,
        "rated": game.rated,
        "started_at": game.started_at,
        "ended_at": game.ended_at,
        "eco": game.eco,
        "opening_name": game.opening_name,
        "opening_url": game.opening_url,
        "initial_fen": game.initial_fen,
        "ply_count": game.ply_count,
        "pgn": game.pgn,
        "imported_at": now,
    }


async def insert_games(db: AsyncSession, rows: Sequence[dict[str, Any]]) -> int:
    """Insert rows, silently skipping games the user already has. Returns rows inserted."""
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        insert_fn: Any = pg_insert
    elif dialect == "sqlite":
        insert_fn = sqlite_insert
    else:  # pragma: no cover - only PostgreSQL and SQLite are supported
        raise RuntimeError(f"Unsupported database dialect: {dialect}")
    inserted = 0
    for start in range(0, len(rows), INSERT_CHUNK):
        chunk = rows[start : start + INSERT_CHUNK]
        stmt = (
            insert_fn(ImportedGame)
            .values(list(chunk))
            .on_conflict_do_nothing(index_elements=["user_id", "source", "external_id"])
            # Count via RETURNING: cursor.rowcount is -1 for this statement on the
            # async psycopg driver, so it can't tell inserted rows from skipped ones.
            .returning(ImportedGame.id)
        )
        inserted += len((await db.execute(stmt)).all())
    return inserted


class ChessComImporter:
    def __init__(
        self,
        session_factory: SessionFactory,
        client: ChessComClient,
        settings: Settings,
        clock: Clock = utcnow,
    ) -> None:
        self._sessions = session_factory
        self._client = client
        self._stale = timedelta(seconds=settings.chesscom_stale_import_seconds)
        self._clock = clock

    def is_stale(self, account: ChessComAccount) -> bool:
        heartbeat = account.import_heartbeat_at
        return heartbeat is None or heartbeat < self._clock() - self._stale

    async def claim(self, account_id: uuid.UUID) -> bool:
        """Mark the account's import as running. False if a live run holds it."""
        now = self._clock()
        async with self._sessions() as db:
            stmt = (
                update(ChessComAccount)
                .where(
                    ChessComAccount.id == account_id,
                    or_(
                        ChessComAccount.import_status != ImportStatus.RUNNING,
                        ChessComAccount.import_heartbeat_at.is_(None),
                        ChessComAccount.import_heartbeat_at < now - self._stale,
                    ),
                )
                .values(
                    import_status=ImportStatus.RUNNING,
                    import_started_at=now,
                    import_finished_at=None,
                    import_heartbeat_at=now,
                    import_error=None,
                    import_error_code=None,
                    archives_total=0,
                    archives_done=0,
                    games_added_last_run=0,
                )
                .execution_options(synchronize_session=False)
            )
            result = cast(CursorResult[Any], await db.execute(stmt))
            await db.commit()
            return result.rowcount == 1

    async def resumable_accounts(self) -> list[uuid.UUID]:
        """Accounts whose last run did not finish (crash, restart, cancellation)."""
        stale_before = self._clock() - self._stale
        async with self._sessions() as db:
            ids = await db.scalars(
                select(ChessComAccount.id).where(
                    or_(
                        ChessComAccount.import_status.in_(
                            [ImportStatus.PENDING, ImportStatus.INTERRUPTED]
                        ),
                        (ChessComAccount.import_status == ImportStatus.RUNNING)
                        & or_(
                            ChessComAccount.import_heartbeat_at.is_(None),
                            ChessComAccount.import_heartbeat_at < stale_before,
                        ),
                    )
                )
            )
            return list(ids)

    async def run(self, account_id: uuid.UUID) -> None:
        """Run a claimed sync to completion. Never raises (except cancellation)."""
        async with self._sessions() as db:
            account = await db.get(ChessComAccount, account_id)
            if account is None:
                return
            try:
                await self._sync(db, account)
            except asyncio.CancelledError:
                await db.rollback()
                await self._finish(account_id, ImportStatus.INTERRUPTED, None, None)
                raise
            except ChessComError as exc:
                await db.rollback()
                await self._finish(account_id, ImportStatus.FAILED, exc.code, str(exc))
            except Exception:
                logger.exception("Chess.com import of account %s crashed", account_id)
                await db.rollback()
                await self._finish(
                    account_id,
                    ImportStatus.FAILED,
                    "import_error",
                    "The import stopped because of an internal error. Try syncing again.",
                )

    async def _finish(
        self, account_id: uuid.UUID, status: ImportStatus, code: str | None, message: str | None
    ) -> None:
        async with self._sessions() as db:
            await db.execute(
                update(ChessComAccount)
                .where(ChessComAccount.id == account_id)
                .values(
                    import_status=status,
                    import_error_code=code,
                    import_error=message[:500] if message else None,
                    import_finished_at=self._clock(),
                    import_heartbeat_at=None,
                )
                .execution_options(synchronize_session=False)
            )
            await db.commit()

    async def _sync(self, db: AsyncSession, account: ChessComAccount) -> None:
        profile = await self._client.get_profile(account.username)
        apply_profile(account, profile, self._clock())
        months = await self._client.get_archive_months(account.username)

        rows = {
            (row.year, row.month): row
            for row in await db.scalars(
                select(GameArchiveSync).where(GameArchiveSync.account_id == account.id)
            )
        }
        for month in months:
            if (month.year, month.month) not in rows:
                row = GameArchiveSync(account_id=account.id, year=month.year, month=month.month)
                db.add(row)
                rows[(month.year, month.month)] = row
        todo = [
            (month, rows[(month.year, month.month)])
            for month in months
            if archive_needs_fetch(rows[(month.year, month.month)])
        ]
        account.archives_total = len(todo)
        account.archives_done = 0
        account.import_heartbeat_at = self._clock()
        await db.commit()

        failed = 0
        for month, row in todo:  # `months` is sorted: oldest first
            if not await self._sync_month(db, account, month, row):
                failed += 1
            account.archives_done += 1
            account.import_heartbeat_at = self._clock()
            await db.commit()

        now = self._clock()
        account.import_finished_at = now
        account.import_heartbeat_at = None
        if failed:
            account.import_status = ImportStatus.FAILED
            account.import_error_code = "archives_failed"
            account.import_error = (
                f"{failed} monthly archive{'s' if failed != 1 else ''} could not be "
                "imported. Sync again to retry."
            )
        else:
            account.import_status = ImportStatus.COMPLETED
            account.last_synced_at = now
        await db.commit()

    async def _sync_month(
        self, db: AsyncSession, account: ChessComAccount, month: ArchiveMonth, row: GameArchiveSync
    ) -> bool:
        now = self._clock()
        row.last_attempt_at = now
        conditional = row.status is ArchiveStatus.COMPLETED
        try:
            archive = await self._client.get_monthly_archive(
                account.username,
                month,
                etag=row.etag if conditional else None,
                last_modified=row.last_modified if conditional else None,
            )
        except ArchiveNotFoundError as exc:
            row.status = ArchiveStatus.FAILED
            row.error_code, row.error = exc.code, str(exc)[:500]
            return False

        if archive.games is not None:
            parsed = await asyncio.to_thread(parse_archive, archive.games, account.username)
            game_rows = [_game_row(game, account, month, now) for game in parsed.games]
            added = await insert_games(db, game_rows)
            account.games_added_last_run += added
            row.games_imported = (
                await db.scalar(
                    select(func.count())
                    .select_from(ImportedGame)
                    .where(
                        ImportedGame.chesscom_account_id == account.id,
                        ImportedGame.archive_year == month.year,
                        ImportedGame.archive_month == month.month,
                    )
                )
                or 0
            )
            row.games_skipped = sum(parsed.skipped.values())
            if parsed.skipped:
                logger.info(
                    "Chess.com %s %04d-%02d: skipped %s",
                    account.username,
                    month.year,
                    month.month,
                    parsed.skipped,
                )
        row.etag, row.last_modified = archive.etag, archive.last_modified
        row.status = ArchiveStatus.COMPLETED
        row.error_code = row.error = None
        row.last_synced_at = self._clock()
        return True
