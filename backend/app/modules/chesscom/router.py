"""Chess.com account connection and import endpoints (signed-in user only)."""

from __future__ import annotations

from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.errors import ApiError
from app.core.rate_limit import Limit, RateLimiter, get_rate_limiter
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser, DbSession
from app.modules.chesscom.client import (
    ChessComError,
    InvalidUsernameError,
    ProfileGoneError,
    ProfileNotFoundError,
    normalize_username,
)
from app.modules.chesscom.models import ChessComAccount, ImportStatus
from app.modules.chesscom.schemas import (
    ArchiveRead,
    ConnectionRead,
    ConnectionStatus,
    ConnectRequest,
    ImportProgress,
    ProfileRead,
)
from app.modules.chesscom.service import (
    AlreadyConnectedError,
    ImportManager,
    account_counts,
    connect_account,
    disconnect_account,
    get_account,
    get_import_manager,
    list_archives,
)

router = APIRouter(prefix="/chesscom", tags=["chesscom"])

Manager = Annotated[ImportManager, Depends(get_import_manager)]
Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]

# Profile lookups hit Chess.com directly; keep one user from using us as a proxy.
PROFILE_LOOKUPS_PER_USER = Limit("chesscom-lookup", 30, 5 * 60)


def _raise_chesscom(exc: ChessComError) -> NoReturn:
    if isinstance(exc, InvalidUsernameError):
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.code, str(exc)) from None
    if isinstance(exc, ProfileNotFoundError | ProfileGoneError):
        raise ApiError(status.HTTP_404_NOT_FOUND, exc.code, str(exc)) from None
    raise ApiError(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        exc.code,
        f"{exc} Chess.com may be busy; try again in a few minutes.",
    ) from None


def _limit(limiter: RateLimiter, key: str) -> None:
    retry = limiter.retry_after(PROFILE_LOOKUPS_PER_USER, key)
    if retry is not None:
        raise ApiError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate_limited",
            "Too many Chess.com lookups. Please wait and try again.",
            headers={"Retry-After": str(retry)},
        )
    limiter.hit(PROFILE_LOOKUPS_PER_USER, key)


async def _connection(
    db: DbSession, manager: ImportManager, account: ChessComAccount
) -> ConnectionRead:
    await db.refresh(account)
    games, archives, failed = await account_counts(db, account)
    return ConnectionRead(
        username=account.username,
        display_name=account.display_name,
        avatar_url=account.avatar_url,
        profile_url=account.profile_url,
        title=account.title,
        connected_at=account.connected_at,
        last_synced_at=account.last_synced_at,
        games_imported=games,
        archives_known=archives,
        archives_failed=failed,
        sync=ImportProgress(
            status=manager.effective_status(account),
            started_at=account.import_started_at,
            finished_at=account.import_finished_at,
            archives_total=account.archives_total,
            archives_done=account.archives_done,
            games_added=account.games_added_last_run,
            error_code=account.import_error_code,
            error=account.import_error,
        ),
        sync_available_in=manager.sync_retry_after(account),
    )


async def _require_account(db: DbSession, user: CurrentUser) -> ChessComAccount:
    account = await get_account(db, user.id)
    if account is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "chesscom_not_connected", "No Chess.com account connected."
        )
    return account


@router.get("/profile", response_model=ProfileRead)
async def preview_profile(
    user: CurrentUser,
    manager: Manager,
    limiter: Limiter,
    username: Annotated[str, Query(min_length=1, max_length=64)],
) -> ProfileRead:
    """Look up a public Chess.com profile (to confirm it before connecting)."""
    try:
        name = normalize_username(username)
    except InvalidUsernameError as exc:
        _raise_chesscom(exc)
    _limit(limiter, str(user.id))
    try:
        profile = await manager.client.get_profile(name)
    except ChessComError as exc:
        _raise_chesscom(exc)
    return ProfileRead.from_profile(profile)


@router.get("/account", response_model=ConnectionStatus)
async def read_connection(db: DbSession, user: CurrentUser, manager: Manager) -> ConnectionStatus:
    account = await get_account(db, user.id)
    if account is None:
        return ConnectionStatus(connection=None)
    return ConnectionStatus(connection=await _connection(db, manager, account))


@router.put(
    "/account",
    response_model=ConnectionRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_200_OK: {"description": "Already connected to this username"},
        status.HTTP_404_NOT_FOUND: {"description": "No such public Chess.com profile"},
        status.HTTP_409_CONFLICT: {"description": "Another username is connected"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Chess.com unreachable"},
    },
)
async def connect(
    payload: ConnectRequest,
    response: Response,
    db: DbSession,
    session: CsrfProtectedSession,
    manager: Manager,
    limiter: Limiter,
) -> ConnectionRead:
    """Validate the public profile, connect it and start the full-history import."""
    user = session.user
    existing = await get_account(db, user.id)
    if existing is not None and existing.username == payload.username:
        response.status_code = status.HTTP_200_OK
        return await _connection(db, manager, existing)
    if existing is not None:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "chesscom_already_connected",
            f"Chess.com account '{existing.username}' is already connected. Disconnect it first.",
        )
    _limit(limiter, str(user.id))
    try:
        profile = await manager.client.get_profile(payload.username)
    except ChessComError as exc:
        _raise_chesscom(exc)
    try:
        account, _ = await connect_account(db, user.id, profile, manager.clock())
    except AlreadyConnectedError as exc:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "chesscom_already_connected",
            f"Chess.com account '{exc.username}' is already connected. Disconnect it first.",
        ) from None
    await manager.start(account.id)
    return await _connection(db, manager, account)


@router.post(
    "/account/sync",
    response_model=ConnectionRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "No Chess.com account connected"},
        status.HTTP_409_CONFLICT: {"description": "An import is already running"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Synced too recently"},
    },
)
async def sync(db: DbSession, session: CsrfProtectedSession, manager: Manager) -> ConnectionRead:
    """Import new games (incremental) or resume an interrupted import."""
    account = await _require_account(db, session.user)
    retry = manager.sync_retry_after(account)
    # Cooldown after any finished run (also failed ones: retrying a rate-limited
    # import immediately would only make it worse). Interrupted runs may resume.
    if retry is not None and manager.effective_status(account) is not ImportStatus.INTERRUPTED:
        raise ApiError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "sync_cooldown",
            "Synced moments ago. Please wait before syncing again.",
            headers={"Retry-After": str(retry)},
        )
    if not await manager.start(account.id):
        raise ApiError(
            status.HTTP_409_CONFLICT, "sync_in_progress", "An import is already running."
        )
    return await _connection(db, manager, account)


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(db: DbSession, session: CsrfProtectedSession, manager: Manager) -> None:
    """Disconnect and delete every game (and analysis) imported from Chess.com."""
    account = await _require_account(db, session.user)
    await manager.cancel(account.id)
    await disconnect_account(db, account)


@router.get("/account/archives", response_model=list[ArchiveRead])
async def archives(db: DbSession, user: CurrentUser) -> list[ArchiveRead]:
    account = await _require_account(db, user)
    return [ArchiveRead.model_validate(row) for row in await list_archives(db, account)]
