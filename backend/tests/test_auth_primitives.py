"""Building blocks of email + password auth: hashing, policy, limiter, mail, tokens."""

from __future__ import annotations

import stat
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.core.mail import InvalidEmailError, OutboxMailer, OutgoingEmail, normalize_email
from app.core.passwords import hash_password, password_problems, verify_password
from app.core.rate_limit import InMemoryRateLimiter, Limit, client_ip
from app.modules.auth.models import AuthIdentity, AuthProvider, TokenPurpose
from app.modules.auth.tokens import TokenError, TokenProblem, consume_token, issue_token
from app.modules.users.models import User
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio


# --- Email normalization -----------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Ada@Example.COM ", "ada@example.com"),
        ("first.last+chess@gmail.com", "first.last+chess@gmail.com"),
        ("a@bücher.de", "a@xn--bcher-kva.de"),
    ],
)
def test_normalize_email(raw: str, expected: str) -> None:
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    "raw", ["", "plain", "a@b", "a@localhost", "ä@example.com", f"{'a' * 250}@example.com"]
)
def test_normalize_email_rejects(raw: str) -> None:
    with pytest.raises(InvalidEmailError):
        normalize_email(raw)


# --- Password hashing & policy -----------------------------------------------
async def test_argon2id_hash_and_verify() -> None:
    settings = make_settings()
    hashed = await hash_password("correct horse battery", settings)
    assert hashed.startswith("$argon2id$v=19$m=1024,t=1,p=1$")
    assert await verify_password(hashed, "correct horse battery", settings) == (True, False)
    assert await verify_password(hashed, "Correct horse battery", settings) == (False, False)
    assert await verify_password("not a hash", "x", settings) == (False, False)
    # Two hashes of one password differ (random salt).
    assert hashed != await hash_password("correct horse battery", settings)


async def test_unicode_passwords_are_normalized() -> None:
    settings = make_settings()
    hashed = await hash_password("café au lait 42", settings)  # precomposed é
    matches, _ = await verify_password(hashed, "café au lait 42", settings)  # e + accent
    assert matches


def test_needs_rehash_when_parameters_change() -> None:
    import asyncio

    weak = make_settings()
    strong = make_settings(argon2_time_cost=2)
    hashed = asyncio.run(hash_password("correct horse battery", weak))
    assert asyncio.run(verify_password(hashed, "correct horse battery", strong)) == (True, True)


def test_password_policy() -> None:
    def ok(password: str, **context: Any) -> bool:
        return not password_problems(password, min_length=10, **context)

    assert ok("correct horse battery")
    assert ok("Tr0ub4dor&3xx")
    assert ok("ünïcödé pässwörd")
    assert not ok("short")
    assert not ok("password123")
    assert not ok("zzzzzzzzzzzz")
    assert not ok("x" * 129)
    assert not ok("bad\x00password123")
    assert not ok("i am magnus carlsen", username="Magnus")
    assert not ok("hikaru-is-best", email="hikaru@example.com")


# --- Rate limiter ------------------------------------------------------------
def test_sliding_window_rate_limiter() -> None:
    now = [1000.0]
    limiter = InMemoryRateLimiter(clock=lambda: now[0])
    limit = Limit("test", 3, 60)

    for _ in range(3):
        assert limiter.retry_after(limit, "k") is None
        limiter.hit(limit, "k")
    assert limiter.retry_after(limit, "k") == 60
    assert limiter.retry_after(limit, "other") is None

    now[0] += 30
    assert limiter.retry_after(limit, "k") == 30
    now[0] += 30.5
    assert limiter.retry_after(limit, "k") is None

    limiter.hit(limit, "k")
    limiter.reset(limit, "k")
    assert limiter.retry_after(limit, "k") is None


def test_rate_limiter_memory_is_bounded() -> None:
    limiter = InMemoryRateLimiter()
    limiter.MAX_BUCKETS = 10
    limit = Limit("test", 1, 60)
    for i in range(50):
        limiter.hit(limit, str(i))
    assert len(limiter._hits) <= 10


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        ("203.0.113.9", None, "203.0.113.9"),
        # Untrusted peers can't choose their IP via the header.
        ("203.0.113.9", "1.2.3.4", "203.0.113.9"),
        # The Next.js proxy on localhost appends the real client.
        ("127.0.0.1", "198.51.100.7", "198.51.100.7"),
        # A client-supplied value in front of the real one is ignored.
        ("127.0.0.1", "1.2.3.4, 198.51.100.7", "198.51.100.7"),
        ("127.0.0.1", "garbage", "127.0.0.1"),
        ("127.0.0.1", None, "127.0.0.1"),
    ],
)
def test_client_ip_behind_trusted_edge_proxy(
    peer: str, forwarded: str | None, expected: str
) -> None:
    settings = make_settings(trusted_proxies=["127.0.0.1", "::1"])
    assert client_ip(_request(peer, forwarded), settings) == expected


def test_client_ip_ignores_forwarded_header_by_default() -> None:
    """The Next.js rewrite passes a client's X-Forwarded-For through unchanged
    (verified against `next start`), so by default it must not be trusted."""
    assert client_ip(_request("127.0.0.1", "6.6.6.6"), make_settings()) == "127.0.0.1"


# --- Mail --------------------------------------------------------------------
async def test_outbox_mailer_writes_private_files(tmp_path: Path) -> None:
    settings = make_settings(
        mail_outbox_dir=str(tmp_path / "outbox"), mail_from="Chessway <no-reply@chessway.test>"
    )
    mailer = OutboxMailer(settings)
    await mailer.send(
        OutgoingEmail(to="ada@example.com", subject="Hi", text="Link: x#token=abc", template="t")
    )
    files = list((tmp_path / "outbox").iterdir())
    assert len(files) == 1
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "outbox").stat().st_mode) == 0o700
    content = files[0].read_text()
    assert "To: ada@example.com" in content and "token=abc" in content


# --- Tokens ------------------------------------------------------------------
async def _identity(db: AsyncSession) -> AuthIdentity:
    identity = AuthIdentity(
        provider=AuthProvider.PASSWORD,
        subject="t@example.com",
        email="t@example.com",
        password_hash="$argon2id$x",
    )
    db.add(User(username="tok", display_name="Tok", identities=[identity]))
    await db.flush()
    return identity


async def test_token_is_single_use(db: AsyncSession) -> None:
    identity = await _identity(db)
    issued = await issue_token(db, identity, TokenPurpose.VERIFY_EMAIL, timedelta(hours=1))
    await db.commit()

    await consume_token(db, issued.token, TokenPurpose.VERIFY_EMAIL)
    await db.commit()
    with pytest.raises(TokenError) as exc:
        await consume_token(db, issued.token, TokenPurpose.VERIFY_EMAIL)
    assert exc.value.problem is TokenProblem.USED


async def test_token_purpose_is_enforced(db: AsyncSession) -> None:
    identity = await _identity(db)
    issued = await issue_token(db, identity, TokenPurpose.RESET_PASSWORD, timedelta(hours=1))
    with pytest.raises(TokenError) as exc:
        await consume_token(db, issued.token, TokenPurpose.VERIFY_EMAIL)
    assert exc.value.problem is TokenProblem.INVALID


async def test_concurrent_redemption_has_one_winner(db: AsyncSession, session_factory: Any) -> None:
    """Both requests pass the lookup; only the conditional UPDATE decides."""
    identity = await _identity(db)
    issued = await issue_token(db, identity, TokenPurpose.VERIFY_EMAIL, timedelta(hours=1))
    await db.commit()

    async with session_factory() as other:
        await consume_token(other, issued.token, TokenPurpose.VERIFY_EMAIL)
        await other.commit()

    # `db` still holds a stale, unconsumed copy of the row in its identity map.
    with pytest.raises(TokenError) as exc:
        await consume_token(db, issued.token, TokenPurpose.VERIFY_EMAIL)
    assert exc.value.problem is TokenProblem.USED
