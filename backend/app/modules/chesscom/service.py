"""Chess.com connection use cases and the process-wide import manager."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.jobs import BackgroundJobs
from app.db.types import utcnow
from app.modules.chesscom.client import ChessComClient, PlayerProfile
from app.modules.chesscom.importer import ChessComImporter, Clock, SessionFactory, apply_profile
from app.modules.chesscom.models import (
    ArchiveStatus,
    ChessComAccount,
    GameArchiveSync,
    ImportStatus,
)
from app.modules.games.models import ImportedGame

logger = logging.getLogger(__name__)


class AlreadyConnectedError(Exception):
    def __init__(self, username: str) -> None:
        super().__init__(username)
        self.username = username


class ImportManager:
    """Owns the Chess.com client, the importer and the background import tasks."""

    def __init__(
        self,
        session_factory: SessionFactory,
        client: ChessComClient,
        settings: Settings,
        clock: Clock = utcnow,
    ) -> None:
        self.client = client
        self.settings = settings
        self.clock = clock
        self.importer = ChessComImporter(session_factory, client, settings, clock)
        self.jobs = BackgroundJobs("chesscom-import")

    async def start(self, account_id: uuid.UUID) -> bool:
        """Claim the account and import in the background. False if already running."""
        if self.jobs.running(account_id) or not await self.importer.claim(account_id):
            return False
        self.jobs.start(account_id, lambda: self.importer.run(account_id))
        return True

    async def resume_interrupted(self) -> int:
        resumed = 0
        for account_id in await self.importer.resumable_accounts():
            if await self.start(account_id):
                resumed += 1
        if resumed:
            logger.info("Resumed %d interrupted Chess.com import(s)", resumed)
        return resumed

    async def wait(self, account_id: uuid.UUID) -> None:
        await self.jobs.wait(account_id)

    async def cancel(self, account_id: uuid.UUID) -> None:
        await self.jobs.cancel(account_id)

    async def shutdown(self) -> None:
        await self.jobs.shutdown()
        await self.client.aclose()

    def effective_status(self, account: ChessComAccount) -> ImportStatus:
        """`running` with a dead heartbeat (crash, restart) is reported as interrupted."""
        if account.import_status is ImportStatus.RUNNING and self.importer.is_stale(account):
            return ImportStatus.INTERRUPTED
        return account.import_status

    def sync_retry_after(self, account: ChessComAccount) -> int | None:
        """Seconds until a manual sync is allowed again (cooldown after the last run)."""
        last = account.import_finished_at
        if last is None:
            return None
        ready = last + timedelta(seconds=self.settings.chesscom_sync_cooldown_seconds)
        remaining = (ready - self.clock()).total_seconds()
        return int(remaining) + 1 if remaining > 0 else None


_manager: ImportManager | None = None


def get_import_manager() -> ImportManager:
    """FastAPI dependency: the process-wide manager (overridden in tests)."""
    global _manager
    if _manager is None:
        from app.db.session import SessionLocal

        settings = get_settings()
        _manager = ImportManager(SessionLocal, ChessComClient(settings), settings)
    return _manager


async def shutdown_import_manager() -> None:
    global _manager
    if _manager is not None:
        await _manager.shutdown()
        _manager = None


# --- Queries -------------------------------------------------------------------
async def get_account(db: AsyncSession, user_id: uuid.UUID) -> ChessComAccount | None:
    return await db.scalar(select(ChessComAccount).where(ChessComAccount.user_id == user_id))


async def connect_account(
    db: AsyncSession, user_id: uuid.UUID, profile: PlayerProfile, now: datetime
) -> tuple[ChessComAccount, bool]:
    """Create the user's connection. Returns (account, created).

    Reconnecting the same username is a no-op; a different username must be
    disconnected first (its games and analyses are deleted with it).
    """
    existing = await get_account(db, user_id)
    if existing is not None:
        if existing.username != profile.username:
            raise AlreadyConnectedError(existing.username)
        return existing, False
    account = ChessComAccount(user_id=user_id, username=profile.username, connected_at=now)
    apply_profile(account, profile, now)
    db.add(account)
    await db.commit()
    return account, True


async def account_counts(db: AsyncSession, account: ChessComAccount) -> tuple[int, int, int]:
    """(games stored, archives known, archives failed)."""
    games = await db.scalar(
        select(func.count())
        .select_from(ImportedGame)
        .where(ImportedGame.chesscom_account_id == account.id)
    )
    archives = await db.scalar(
        select(func.count())
        .select_from(GameArchiveSync)
        .where(GameArchiveSync.account_id == account.id)
    )
    failed = await db.scalar(
        select(func.count())
        .select_from(GameArchiveSync)
        .where(
            GameArchiveSync.account_id == account.id,
            GameArchiveSync.status == ArchiveStatus.FAILED,
        )
    )
    return games or 0, archives or 0, failed or 0


async def list_archives(db: AsyncSession, account: ChessComAccount) -> list[GameArchiveSync]:
    rows = await db.scalars(
        select(GameArchiveSync)
        .where(GameArchiveSync.account_id == account.id)
        .order_by(GameArchiveSync.year.desc(), GameArchiveSync.month.desc())
    )
    return list(rows)


async def disconnect_account(db: AsyncSession, account: ChessComAccount) -> None:
    # Imported games, their analyses and archive rows go with it (ON DELETE CASCADE).
    await db.execute(delete(ChessComAccount).where(ChessComAccount.id == account.id))
    await db.commit()
