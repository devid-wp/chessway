"""Password hashing (Argon2id) and the password policy.

Hashing is CPU- and memory-heavy by design, so it runs in a worker thread and
a semaphore caps how many hashes run at once (each one allocates
`ARGON2_MEMORY_KIB`). Without the cap, a burst of login attempts could exhaust
memory.
"""

from __future__ import annotations

import asyncio
import threading
import unicodedata
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings

PASSWORD_MAX_LENGTH = 128
MAX_CONCURRENT_HASHES = 4

# A thread semaphore (taken inside the worker) is loop-agnostic.
_hash_slots = threading.BoundedSemaphore(MAX_CONCURRENT_HASHES)

# The most common passwords that still satisfy the length rule. A real breach
# corpus (e.g. a k-anonymity lookup) is a possible future improvement.
COMMON_PASSWORDS = frozenset(
    {
        "1234567890", "12345678910", "123456789a", "0123456789", "0987654321",
        "1q2w3e4r5t", "1qaz2wsx3edc", "qwertyuiop", "qwerty12345", "qwerty123456",
        "asdfghjkl1", "zaq12wsxcde", "password12", "password123", "password1234",
        "passw0rd123", "iloveyou12", "letmein123", "welcome123", "admin12345",
        "abcdefghij", "abcd123456", "aaaaaaaaaa", "1111111111", "chessway123",
        "chesschess", "checkmate1", "checkmate123", "football123", "princess123",
        "sunshine123", "superman123", "trustno1234", "monkey12345", "dragon12345",
    }
)  # fmt: skip


@lru_cache(maxsize=4)
def _hasher(time_cost: int, memory_kib: int, parallelism: int) -> PasswordHasher:
    return PasswordHasher(
        time_cost=time_cost,
        memory_cost=memory_kib,
        parallelism=parallelism,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


def password_hasher(settings: Settings) -> PasswordHasher:
    return _hasher(
        settings.argon2_time_cost, settings.argon2_memory_kib, settings.argon2_parallelism
    )


def _normalize(password: str) -> str:
    # NFKC so the same password typed on different keyboards/OSes still matches.
    return unicodedata.normalize("NFKC", password)


async def hash_password(password: str, settings: Settings) -> str:
    hasher = password_hasher(settings)
    normalized = _normalize(password)

    def _hash() -> str:
        with _hash_slots:
            return hasher.hash(normalized)

    return await asyncio.to_thread(_hash)


async def verify_password(stored_hash: str, password: str, settings: Settings) -> tuple[bool, bool]:
    """Return `(matches, needs_rehash)`. Never raises for bad input."""
    hasher = password_hasher(settings)

    def _verify() -> tuple[bool, bool]:
        with _hash_slots:
            try:
                hasher.verify(stored_hash, _normalize(password))
            except (VerifyMismatchError, VerificationError, InvalidHashError):
                return False, False
            return True, hasher.check_needs_rehash(stored_hash)

    return await asyncio.to_thread(_verify)


@lru_cache(maxsize=4)
def _dummy_hash(time_cost: int, memory_kib: int, parallelism: int) -> str:
    return _hasher(time_cost, memory_kib, parallelism).hash("chessway-timing-equalizer")


async def burn_verification_time(password: str, settings: Settings) -> None:
    """Spend the same time as a real verification (unknown email on login).

    Without this, "no such account" answers noticeably faster than "wrong
    password" and leaks which emails are registered.
    """
    dummy = _dummy_hash(
        settings.argon2_time_cost, settings.argon2_memory_kib, settings.argon2_parallelism
    )
    await verify_password(dummy, password, settings)


def password_problems(
    password: str, *, min_length: int, email: str | None = None, username: str | None = None
) -> list[str]:
    """Human-readable reasons the password is rejected (empty list = acceptable).

    Follows NIST SP 800-63B: a length floor, a blocklist and context checks
    instead of composition rules ("one symbol, one digit, ...").
    """
    problems: list[str] = []
    normalized = _normalize(password)
    if len(normalized) < min_length:
        problems.append(f"Use at least {min_length} characters.")
    if len(normalized) > PASSWORD_MAX_LENGTH:
        problems.append(f"Use at most {PASSWORD_MAX_LENGTH} characters.")
    if any(unicodedata.category(ch) == "Cc" for ch in normalized):
        problems.append("Remove control characters.")
    lowered = normalized.lower()
    if lowered in COMMON_PASSWORDS or len(set(lowered)) <= 2:
        problems.append("This password is too common or easy to guess.")
    if username and len(username) >= 3 and username.lower() in lowered:
        problems.append("Don't include your username.")
    local = email.split("@", 1)[0].lower() if email else ""
    if len(local) >= 3 and local in lowered:
        problems.append("Don't include your email address.")
    return problems
