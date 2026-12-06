"""Small, dependency-free security helpers."""

import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

DEFAULT_NEXT_PATH = "/dashboard"


def new_token(nbytes: int = 32) -> str:
    """URL-safe random token with `nbytes` bytes of entropy."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """SHA-256 hex digest. Session tokens are high-entropy, so no salt/KDF is needed."""
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def safe_next_path(value: str | None, default: str = DEFAULT_NEXT_PATH) -> str:
    """Return `value` only if it is a same-origin absolute path; prevents open redirects.

    Rejects scheme/host-bearing URLs, protocol-relative `//host`, backslash
    tricks (`/\\host`), control characters and API paths.
    """
    if not value or len(value) > 512:
        return default
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return default
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return default
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return default
    if parts.path == "/api" or parts.path.startswith("/api/"):
        return default
    return value
