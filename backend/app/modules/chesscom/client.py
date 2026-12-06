"""Read-only client for the Chess.com Published-Data API (PubAPI).

https://support.chess.com/en/articles/9650547-what-is-the-pubapi-and-how-do-i-use-it

Etiquette followed here:
- every request carries a descriptive User-Agent;
- requests are strictly serial (one process-wide lock) with a minimum gap
  between them, so there are never parallel bursts;
- 429 honours `Retry-After`; 5xx and network errors back off exponentially;
- monthly archives are fetched conditionally (ETag / Last-Modified) so an
  unchanged archive costs a 304 and no body;
- only public endpoints are used. No credentials exist or are sent.

URLs are always built from a validated username and integer year/month, never
taken from a response, so a response cannot make the server fetch other hosts.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

# Chess.com usernames: 3-25 letters, digits, '_' or '-'.
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,25}$")
ARCHIVE_URL_RE = re.compile(r"/games/(\d{4})/(\d{2})/?$")
MAX_RETRY_AFTER_SECONDS = 120.0


class ChessComError(Exception):
    """Base class. `code` is stable and shown to API clients."""

    code = "chesscom_error"


class InvalidUsernameError(ChessComError):
    code = "chesscom_invalid_username"


class ProfileNotFoundError(ChessComError):
    """404: no such player."""

    code = "chesscom_profile_not_found"


class ProfileGoneError(ChessComError):
    """410: the account was closed or its data is no longer published."""

    code = "chesscom_profile_unavailable"


class ArchiveNotFoundError(ChessComError):
    code = "chesscom_archive_not_found"


class RateLimitedError(ChessComError):
    code = "chesscom_rate_limited"


class UnavailableError(ChessComError):
    """Chess.com unreachable, timing out or answering 5xx after retries."""

    code = "chesscom_unavailable"


def normalize_username(value: str) -> str:
    """Validated, lower-cased Chess.com username (the API is case-insensitive)."""
    username = value.strip()
    if not USERNAME_RE.fullmatch(username):
        raise InvalidUsernameError(
            "Chess.com usernames are 3-25 characters: letters, digits, '_' or '-'."
        )
    return username.lower()


@dataclass(frozen=True, slots=True)
class PlayerProfile:
    username: str
    player_id: int | None
    name: str | None
    avatar_url: str | None
    profile_url: str | None
    title: str | None
    status: str | None
    joined_at: datetime | None


@dataclass(frozen=True, slots=True)
class ArchiveMonth:
    year: int
    month: int

    def __lt__(self, other: ArchiveMonth) -> bool:
        return (self.year, self.month) < (other.year, other.month)


@dataclass(frozen=True, slots=True)
class MonthlyArchive:
    """One `/games/{YYYY}/{MM}` response. `games` is None on 304 Not Modified."""

    games: list[dict[str, Any]] | None
    etag: str | None
    last_modified: str | None

    @property
    def not_modified(self) -> bool:
        return self.games is None


def _str_or_none(value: Any, limit: int) -> str | None:
    return value[:limit] if isinstance(value, str) and value else None


def _https_or_none(value: Any) -> str | None:
    url = _str_or_none(value, 2048)
    return url if url and url.startswith("https://") else None


def parse_profile(data: dict[str, Any]) -> PlayerProfile:
    username = data.get("username")
    if not isinstance(username, str) or not username:
        raise UnavailableError("Chess.com returned a profile without a username.")
    joined = data.get("joined")
    player_id = data.get("player_id")
    return PlayerProfile(
        username=username.lower(),
        player_id=player_id if isinstance(player_id, int) else None,
        name=_str_or_none(data.get("name"), 100),
        avatar_url=_https_or_none(data.get("avatar")),
        profile_url=_https_or_none(data.get("url")),
        title=_str_or_none(data.get("title"), 8),
        status=_str_or_none(data.get("status"), 32),
        joined_at=datetime.fromtimestamp(joined, UTC) if isinstance(joined, int) else None,
    )


def parse_archive_list(data: dict[str, Any]) -> list[ArchiveMonth]:
    """Months listed by `/games/archives`, oldest first, duplicates removed."""
    urls = data.get("archives")
    if not isinstance(urls, list):
        raise UnavailableError("Chess.com returned an unexpected archive list.")
    months: set[ArchiveMonth] = set()
    for url in urls:
        match = ARCHIVE_URL_RE.search(url) if isinstance(url, str) else None
        if not match:
            continue
        year, month = int(match.group(1)), int(match.group(2))
        if 2000 <= year <= 9999 and 1 <= month <= 12:
            months.add(ArchiveMonth(year, month))
    return sorted(months)


Sleep = Callable[[float], Awaitable[None]]


class ChessComClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._base = settings.chesscom_api_base.rstrip("/")
        self._interval = settings.chesscom_request_interval_seconds
        self._max_retries = max(0, settings.chesscom_max_retries)
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._last_request = 0.0
        self._http = httpx.AsyncClient(
            transport=transport,
            timeout=settings.chesscom_timeout_seconds,
            follow_redirects=False,
            headers={
                "User-Agent": settings.chesscom_user_agent,
                "Accept": "application/json",
            },
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # --- Endpoints -----------------------------------------------------------
    async def get_profile(self, username: str) -> PlayerProfile:
        user = normalize_username(username)
        response = await self._get(f"/player/{user}")
        self._raise_for_player(response)
        return parse_profile(self._json(response))

    async def get_archive_months(self, username: str) -> list[ArchiveMonth]:
        user = normalize_username(username)
        response = await self._get(f"/player/{user}/games/archives")
        self._raise_for_player(response)
        return parse_archive_list(self._json(response))

    async def get_monthly_archive(
        self,
        username: str,
        month: ArchiveMonth,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> MonthlyArchive:
        user = normalize_username(username)
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        response = await self._get(
            f"/player/{user}/games/{month.year:04d}/{month.month:02d}", headers
        )
        new_etag = response.headers.get("etag") or etag
        new_modified = response.headers.get("last-modified") or last_modified
        if response.status_code == 304:
            return MonthlyArchive(None, new_etag, new_modified)
        if response.status_code in (404, 410):
            raise ArchiveNotFoundError(
                f"Chess.com has no archive for {month.year}-{month.month:02d}."
            )
        self._raise_unexpected(response)
        games = self._json(response).get("games")
        if not isinstance(games, list):
            raise UnavailableError("Chess.com returned an unexpected monthly archive.")
        return MonthlyArchive([g for g in games if isinstance(g, dict)], new_etag, new_modified)

    # --- Transport -----------------------------------------------------------
    async def _get(self, path: str, headers: dict[str, str] | None = None) -> httpx.Response:
        """GET with serialisation, pacing and retries for 429 / 5xx / network errors."""
        attempt = 0
        while True:
            async with self._lock:
                wait = self._last_request + self._interval - time.monotonic()
                if wait > 0:
                    await self._sleep(wait)
                try:
                    response = await self._http.get(f"{self._base}{path}", headers=headers)
                    error: Exception | None = None
                except httpx.TransportError as exc:  # timeouts, DNS, connection resets
                    response, error = None, exc
                finally:
                    self._last_request = time.monotonic()

            retry_in: float | None = None
            if error is not None or (response is not None and response.status_code >= 500):
                retry_in = min(2.0**attempt, 30.0)
            elif response is not None and response.status_code == 429:
                retry_in = _retry_after(response, default=min(5.0 * 2**attempt, 60.0))
            if retry_in is None and response is not None:
                return response

            attempt += 1
            if attempt > self._max_retries:
                if response is not None and response.status_code == 429:
                    raise RateLimitedError("Chess.com is rate limiting requests; try again later.")
                detail = f"HTTP {response.status_code}" if response is not None else repr(error)
                raise UnavailableError(f"Chess.com is not responding ({detail}).")
            logger.info("Chess.com %s: retrying in %.1fs", path, retry_in)
            await self._sleep(retry_in or 0)

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            raise UnavailableError("Chess.com returned invalid JSON.") from None
        if not isinstance(data, dict):
            raise UnavailableError("Chess.com returned an unexpected response.")
        return data

    @classmethod
    def _raise_for_player(cls, response: httpx.Response) -> None:
        if response.status_code == 404:
            raise ProfileNotFoundError("No Chess.com player with this username.")
        if response.status_code == 410:
            raise ProfileGoneError("This Chess.com account is closed or no longer public.")
        cls._raise_unexpected(response)

    @staticmethod
    def _raise_unexpected(response: httpx.Response) -> None:
        if response.status_code != 200:
            raise UnavailableError(f"Chess.com answered HTTP {response.status_code}.")


def _retry_after(response: httpx.Response, default: float) -> float:
    try:
        seconds = float(response.headers.get("retry-after", ""))
    except ValueError:
        return default
    return min(max(seconds, 1.0), MAX_RETRY_AFTER_SECONDS)
