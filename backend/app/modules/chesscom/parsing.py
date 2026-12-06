"""Turn Chess.com monthly-archive game objects into normalized game records.

Pure functions (no I/O) so they are easy to test and can run in a worker
thread: validating PGN with python-chess is CPU-bound.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

import chess
import chess.pgn

GAME_URL_RE = re.compile(r"/game/(live|daily)/(\d+)")
OPENING_MOVES_RE = re.compile(r"-\d+\.")
SUPPORTED_RULES = frozenset({"chess"})

# Chess.com per-player result codes.
WIN_CODES = frozenset({"win"})
DRAW_CODES = frozenset(
    {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}
)

Color = Literal["white", "black"]
Outcome = Literal["win", "draw", "loss"]


class SkipGame(Exception):
    """The game can't be imported (variant, missing PGN, not the user's game...)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class ParsedGame:
    external_id: str
    game_url: str
    white_username: str
    black_username: str
    white_rating: int | None
    black_rating: int | None
    white_result: str
    black_result: str
    user_color: Color
    result: Outcome
    time_control: str
    time_class: str
    rules: str
    rated: bool
    started_at: datetime | None
    ended_at: datetime
    eco: str | None
    opening_name: str | None
    opening_url: str | None
    initial_fen: str | None
    ply_count: int
    pgn: str

    @property
    def opponent_username(self) -> str:
        return self.black_username if self.user_color == "white" else self.white_username


def external_game_id(url: str) -> str:
    """Stable id from the game URL: `live/123456789` or `daily/987654`."""
    match = GAME_URL_RE.search(urlsplit(url).path)
    if not match:
        raise SkipGame("unrecognised game URL")
    return f"{match.group(1)}/{match.group(2)}"


def player_outcome(code: str) -> Outcome:
    if code in WIN_CODES:
        return "win"
    if code in DRAW_CODES:
        return "draw"
    return "loss"


def opening_name_from_url(url: str | None) -> str | None:
    """`.../openings/Sicilian-Defense-Old-Sicilian-3.Nf3` -> `Sicilian Defense Old Sicilian`."""
    if not url:
        return None
    path = urlsplit(url).path
    if "/openings/" not in path:
        return None
    slug = unquote(path.rsplit("/openings/", 1)[1]).strip("/")
    slug = OPENING_MOVES_RE.split(slug, maxsplit=1)[0]
    name = " ".join(part for part in slug.split("-") if part)
    return name[:255] or None


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value, int) and value > 0:
        return datetime.fromtimestamp(value, UTC)
    return None


def _pgn_start(headers: chess.pgn.Headers) -> datetime | None:
    """Live games carry their start only in the PGN (`UTCDate` + `UTCTime`)."""
    date, clock = headers.get("UTCDate"), headers.get("UTCTime")
    if not date or not clock:
        return None
    try:
        return datetime.strptime(f"{date} {clock}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def _player(data: dict[str, Any], side: str) -> tuple[str, int | None, str]:
    player = data.get(side)
    if not isinstance(player, dict):
        raise SkipGame(f"missing {side} player")
    username = player.get("username")
    result = player.get("result")
    rating = player.get("rating")
    if not isinstance(username, str) or not username or not isinstance(result, str):
        raise SkipGame(f"incomplete {side} player")
    return username[:50], rating if isinstance(rating, int) else None, result[:32]


def parse_pgn(text: str) -> tuple[chess.pgn.Game, int]:
    """Parse and validate one PGN; returns the game and its number of half-moves."""
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None:
        raise SkipGame("empty PGN")
    if game.errors:
        raise SkipGame(f"invalid PGN: {game.errors[0]}")
    plies = sum(1 for _ in game.mainline_moves())
    return game, plies


def parse_archive_game(data: dict[str, Any], account_username: str) -> ParsedGame:
    """Normalize one game from `/games/{YYYY}/{MM}`. Raises SkipGame when unusable."""
    rules = data.get("rules")
    if rules not in SUPPORTED_RULES:
        raise SkipGame(f"unsupported variant: {rules}")
    url = data.get("url")
    pgn = data.get("pgn")
    if not isinstance(url, str) or not isinstance(pgn, str) or not pgn.strip():
        raise SkipGame("missing URL or PGN")
    ended_at = _timestamp(data.get("end_time"))
    if ended_at is None:
        raise SkipGame("missing end time")

    white, white_rating, white_result = _player(data, "white")
    black, black_rating, black_result = _player(data, "black")
    me = account_username.lower()
    if white.lower() == me:
        color: Color = "white"
    elif black.lower() == me:
        color = "black"
    else:
        raise SkipGame("game does not involve the account")

    game, plies = parse_pgn(pgn)
    headers = game.headers
    initial_fen = headers.get("FEN") if headers.get("SetUp") == "1" else None
    eco = headers.get("ECO")
    api_eco = data.get("eco")
    opening_url = headers.get("ECOUrl") or (api_eco if isinstance(api_eco, str) else None)

    return ParsedGame(
        external_id=external_game_id(url),
        game_url=url[:255],
        white_username=white,
        black_username=black,
        white_rating=white_rating,
        black_rating=black_rating,
        white_result=white_result,
        black_result=black_result,
        user_color=color,
        result=player_outcome(white_result if color == "white" else black_result),
        time_control=str(data.get("time_control") or "")[:32],
        time_class=str(data.get("time_class") or "unknown")[:16],
        rules=rules,
        rated=bool(data.get("rated", False)),
        started_at=_timestamp(data.get("start_time")) or _pgn_start(headers),
        ended_at=ended_at,
        eco=eco[:8] if eco and eco != "?" else None,
        opening_name=opening_name_from_url(opening_url),
        opening_url=opening_url[:512] if opening_url else None,
        initial_fen=initial_fen[:100] if initial_fen else None,
        ply_count=plies,
        pgn=pgn.strip(),
    )


@dataclass(slots=True)
class ArchiveParseResult:
    games: list[ParsedGame]
    skipped: dict[str, int]


def parse_archive(games: list[dict[str, Any]], account_username: str) -> ArchiveParseResult:
    """Parse a whole monthly archive; duplicates inside the archive are dropped."""
    parsed: dict[str, ParsedGame] = {}
    skipped: dict[str, int] = {}
    for data in games:
        try:
            game = parse_archive_game(data, account_username)
        except SkipGame as skip:
            key = skip.reason.split(":", 1)[0]
            skipped[key] = skipped.get(key, 0) + 1
            continue
        parsed.setdefault(game.external_id, game)
    return ArchiveParseResult(list(parsed.values()), skipped)


def time_control_label(time_control: str) -> str:
    """`180+2` -> `3+2`, `600` -> `10+0`, `1/259200` -> `3 days/move`."""
    if "/" in time_control:
        _, _, per_move = time_control.partition("/")
        if per_move.isdigit():
            days = int(per_move) // 86400
            return f"{days} day{'s' if days != 1 else ''}/move" if days else "Daily"
        return time_control
    base, _, increment = time_control.partition("+")
    if not base.isdigit():
        return time_control or "?"
    base_seconds = int(base)
    minutes = f"{base_seconds // 60}" if base_seconds % 60 == 0 else f"{base_seconds / 60:g}"
    return f"{minutes}+{int(increment) if increment.isdigit() else 0}"
