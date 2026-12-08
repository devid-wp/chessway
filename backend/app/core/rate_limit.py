"""Rate limiting for unauthenticated auth endpoints.

`RateLimiter` is the abstraction routes depend on. `InMemoryRateLimiter` keeps
sliding windows in this process. That is enough for a single backend process.
Several workers or hosts each keep their own counters, so the effective limit
scales with the number of processes. A shared store (Redis, PostgreSQL)
can implement the same protocol later without touching the routes.
"""

from __future__ import annotations

import ipaddress
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from fastapi import Request

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    max_hits: int
    window_seconds: float


# Policies. Keys are namespaced by the limit name, so one bucket per (limit, key).
LOGIN_PER_IP = Limit("login-ip", 30, 15 * 60)
# Failed passwords per account. Counting failures only (not successes) means a
# legitimate user who signs in normally never trips it.
LOGIN_FAILURES_PER_EMAIL = Limit("login-email", 8, 15 * 60)
REGISTER_PER_IP = Limit("register-ip", 10, 60 * 60)
# Anything that sends an email: protects inboxes from mail bombing.
EMAIL_SEND_PER_IP = Limit("mail-ip", 10, 60 * 60)
EMAIL_SEND_PER_ADDRESS = Limit("mail-address", 3, 60 * 60)
TOKEN_SUBMIT_PER_IP = Limit("token-ip", 30, 15 * 60)
USERNAME_CHECK_PER_IP = Limit("username-ip", 120, 5 * 60)
# AI coach questions per signed-in user: a short burst allowance and an hourly budget
# (each question costs money, whatever the answer).
COACH_BURST_PER_USER = Limit("coach-burst", 6, 60)
COACH_PER_USER = Limit("coach-hour", 40, 60 * 60)
# AI Trainer searches on Stockfish (building an exercise, checking a move the engine has not
# certified yet). Cheap next to a model call, but each one starts an engine process.
TRAINER_ENGINE_PER_USER = Limit("trainer-engine", 60, 60)
# One engine turn (analysis of the move + the opponent's reply) per request.
PLAY_ENGINE_PER_USER = Limit("play-engine", 120, 60)


class RateLimiter(Protocol):
    def retry_after(self, limit: Limit, key: str) -> int | None:
        """Seconds until `key` may try again, or None if it is under the limit."""

    def hit(self, limit: Limit, key: str) -> None:
        """Record one attempt."""

    def reset(self, limit: Limit, key: str) -> None:
        """Forget all attempts (e.g. after a successful login)."""


class InMemoryRateLimiter:
    """Sliding-window log. Single event loop, so no locking is needed."""

    MAX_BUCKETS = 100_000

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def _window(self, limit: Limit, key: str) -> deque[float] | None:
        bucket = self._hits.get((limit.name, key))
        if bucket is None:
            return None
        cutoff = self._clock() - limit.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            del self._hits[(limit.name, key)]
            return None
        return bucket

    def retry_after(self, limit: Limit, key: str) -> int | None:
        bucket = self._window(limit, key)
        if bucket is None or len(bucket) < limit.max_hits:
            return None
        wait = bucket[0] + limit.window_seconds - self._clock()
        return max(1, math.ceil(wait))

    def hit(self, limit: Limit, key: str) -> None:
        if len(self._hits) >= self.MAX_BUCKETS:
            self._evict()
        bucket = self._window(limit, key)
        if bucket is None:
            bucket = self._hits[(limit.name, key)] = deque()
        bucket.append(self._clock())

    def reset(self, limit: Limit, key: str) -> None:
        self._hits.pop((limit.name, key), None)

    def _evict(self) -> None:
        # Bounded memory under a flood of distinct keys: drop the oldest half.
        oldest = sorted(self._hits, key=lambda k: self._hits[k][-1] if self._hits[k] else 0.0)
        for name in oldest[: len(oldest) // 2]:
            del self._hits[name]


_limiter = InMemoryRateLimiter()


def get_rate_limiter() -> RateLimiter:
    return _limiter


def client_ip(request: Request, settings: Settings) -> str:
    """The client's IP. `X-Forwarded-For` is honoured only from trusted proxies.

    Walks the header right-to-left and returns the first address that is not
    itself a trusted proxy, so a client can't spoof its IP by sending the header.
    """
    peer = request.client.host if request.client else "unknown"
    trusted = set(settings.trusted_proxies)
    if peer not in trusted:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    for raw in reversed([part.strip() for part in forwarded.split(",") if part.strip()]):
        try:
            address = str(ipaddress.ip_address(raw))
        except ValueError:
            break
        if address not in trusted:
            return address
    return peer
