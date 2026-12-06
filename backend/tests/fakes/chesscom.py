"""In-memory stand-in for the Chess.com Published-Data API (httpx MockTransport)."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

BASE = "https://api.chess.com/pub"
PROFILE_RE = re.compile(r"^/pub/player/([^/]+)$")
ARCHIVES_RE = re.compile(r"^/pub/player/([^/]+)/games/archives$")
MONTH_RE = re.compile(r"^/pub/player/([^/]+)/games/(\d{4})/(\d{2})$")

RUY_LOPEZ = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6"
SCHOLARS_MATE = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7#"


def _with_clocks(moves: str) -> str:
    """Add Chess.com-style clock comments after every move."""
    out = []
    for token in moves.split():
        out.append(token)
        if not token.endswith("."):
            out.append("{[%clk 0:02:59.9]}")
    return " ".join(out)


def make_game(
    game_id: int,
    *,
    white: str = "ada",
    black: str = "opponent",
    white_result: str = "win",
    black_result: str = "resigned",
    end: datetime = datetime(2024, 1, 15, 12, 0, tzinfo=UTC),
    moves: str = RUY_LOPEZ,
    time_class: str = "blitz",
    time_control: str = "180+2",
    rules: str = "chess",
    rated: bool = True,
    white_rating: int = 1500,
    black_rating: int = 1480,
    daily: bool = False,
    pgn: str | None = None,
) -> dict[str, Any]:
    """A game object shaped like the ones in `/games/{YYYY}/{MM}`."""
    kind = "daily" if daily else "live"
    result = "1-0" if white_result == "win" else "0-1" if black_result == "win" else "1/2-1/2"
    eco_url = "https://www.chess.com/openings/Ruy-Lopez-Opening-Morphy-Defense-4.Ba4-Nf6"
    if pgn is None:
        pgn = "\n".join(
            [
                '[Event "Live Chess"]',
                '[Site "Chess.com"]',
                f'[Date "{end:%Y.%m.%d}"]',
                f'[White "{white}"]',
                f'[Black "{black}"]',
                f'[Result "{result}"]',
                '[ECO "C70"]',
                f'[ECOUrl "{eco_url}"]',
                f'[UTCDate "{end:%Y.%m.%d}"]',
                '[UTCTime "11:50:00"]',
                f'[TimeControl "{time_control}"]',
                "",
                f"{_with_clocks(moves)} {result}",
            ]
        )
    return {
        "url": f"https://www.chess.com/game/{kind}/{game_id}",
        "pgn": pgn,
        "time_control": time_control,
        "end_time": int(end.timestamp()),
        "rated": rated,
        "uuid": f"uuid-{game_id}",
        "time_class": time_class,
        "rules": rules,
        "eco": eco_url,
        "white": {
            "rating": white_rating,
            "result": white_result,
            "@id": f"{BASE}/player/{white.lower()}",
            "username": white,
        },
        "black": {
            "rating": black_rating,
            "result": black_result,
            "@id": f"{BASE}/player/{black.lower()}",
            "username": black,
        },
    }


@dataclass
class FakeChessCom:
    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)
    gone: set[str] = field(default_factory=set)
    # username -> (year, month) -> games
    archives: dict[str, dict[tuple[int, int], list[dict[str, Any]]]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    # Path -> status codes to answer before behaving normally (failure injection).
    failures: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    retry_after: str | None = None
    requests: list[httpx.Request] = field(default_factory=list)

    # --- Setup ---------------------------------------------------------------
    def add_player(self, username: str, **profile: Any) -> None:
        name = username.lower()
        self.profiles[name] = {
            "@id": f"{BASE}/player/{name}",
            "url": f"https://www.chess.com/member/{username}",
            "username": name,
            "player_id": 1000 + len(self.profiles),
            "name": f"{username.title()} Player",
            "avatar": f"https://images.chesscomfiles.com/uploads/{name}.png",
            "status": "basic",
            "joined": 1_600_000_000,
            "last_online": 1_700_000_000,
            **profile,
        }

    def add_games(self, username: str, year: int, month: int, *games: dict[str, Any]) -> None:
        self.archives[username.lower()].setdefault((year, month), []).extend(games)

    def fail(self, path: str, *statuses: int) -> None:
        self.failures[path].extend(statuses)

    # --- Inspection ----------------------------------------------------------
    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]

    def month_requests(self) -> list[tuple[str, str | None]]:
        """(YYYY/MM, If-None-Match) of every monthly archive request."""
        result = []
        for request in self.requests:
            match = MONTH_RE.match(request.url.path)
            if match:
                result.append(
                    (f"{match.group(2)}/{match.group(3)}", request.headers.get("if-none-match"))
                )
        return result

    # --- Transport -----------------------------------------------------------
    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if self.failures.get(path):
            status = self.failures[path].pop(0)
            headers = {"Retry-After": self.retry_after} if self.retry_after else {}
            return httpx.Response(status, headers=headers, json={"message": "error"})

        if match := PROFILE_RE.match(path):
            return self._player(match.group(1)) or httpx.Response(
                200, json=self.profiles[match.group(1)]
            )
        if match := ARCHIVES_RE.match(path):
            user = match.group(1)
            missing = self._player(user)
            if missing:
                return missing
            urls = [
                f"{BASE}/player/{user}/games/{year:04d}/{month:02d}"
                for year, month in sorted(self.archives.get(user, {}))
            ]
            return httpx.Response(200, json={"archives": urls})
        if match := MONTH_RE.match(path):
            user, year, month = match.group(1), int(match.group(2)), int(match.group(3))
            games = self.archives.get(user, {}).get((year, month))
            if games is None:
                return httpx.Response(404, json={"message": "Not found", "code": 0})
            body = json.dumps({"games": games}).encode()
            etag = f'"{hashlib.sha256(body).hexdigest()[:16]}"'
            if request.headers.get("if-none-match") == etag:
                return httpx.Response(304, headers={"ETag": etag})
            return httpx.Response(
                200,
                content=body,
                headers={"ETag": etag, "Content-Type": "application/json"},
            )
        return httpx.Response(404, json={"message": "unknown endpoint"})

    def _player(self, user: str) -> httpx.Response | None:
        if user in self.gone:
            return httpx.Response(410, json={"message": "gone"})
        if user not in self.profiles:
            return httpx.Response(404, json={"message": f'User "{user}" not found.', "code": 0})
        return None
