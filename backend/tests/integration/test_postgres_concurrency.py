"""Races that only a real server with real connections can exercise.

PostgreSQL runs READ COMMITTED. A second writer on the same unique key, or on
a row being updated, blocks until the first transaction commits. After that the
unique insert fails and the conditional UPDATE re-checks its WHERE clause. SQLite
serializes whole transactions instead, so these behaviours need PostgreSQL.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import app
from app.modules.auth.models import AuthIdentity, AuthProvider, TokenPurpose
from app.modules.auth.tokens import TokenError, consume_token, issue_token
from app.modules.users.models import User
from tests.conftest import ORIGIN_HEADERS, FakeGoogle, register, sign_in
from tests.integration.conftest import OutboxReader

pytestmark = pytest.mark.anyio


async def test_concurrent_registrations(api: httpx.AsyncClient, db: AsyncSession) -> None:
    same_email = await asyncio.gather(
        *(register(api, email="race@example.com", username=f"racer{i}") for i in range(6))
    )
    same_username = await asyncio.gather(
        *(register(api, email=f"u{i}@example.com", username="Solo") for i in range(3))
    )

    assert sorted(r.status_code for r in same_email) == [201, 409, 409, 409, 409, 409]
    emails = await db.scalar(
        select(func.count())
        .select_from(AuthIdentity)
        .where(AuthIdentity.subject == "race@example.com")
    )
    assert emails == 1
    assert sorted(r.status_code for r in same_username) == [201, 409, 409]
    solos = await db.scalar(
        select(func.count()).select_from(User).where(func.lower(User.username) == "solo")
    )
    assert solos == 1


async def test_concurrent_token_redemption_has_one_winner(
    session_factory: async_sessionmaker[AsyncSession], db: AsyncSession
) -> None:
    identity = AuthIdentity(
        provider=AuthProvider.PASSWORD,
        subject="t@example.com",
        email="t@example.com",
        password_hash="$argon2id$placeholder",
    )
    db.add(User(username="tok", display_name="Tok", identities=[identity]))
    await db.flush()
    issued = await issue_token(db, identity, TokenPurpose.RESET_PASSWORD, timedelta(hours=1))
    await db.commit()

    async def redeem() -> bool:
        async with session_factory() as session:
            try:
                await consume_token(session, issued.token, TokenPurpose.RESET_PASSWORD)
                await asyncio.sleep(0.2)  # hold the row lock while the other one waits
                await session.commit()
            except TokenError:
                await session.rollback()
                return False
            return True

    results = await asyncio.gather(redeem(), redeem(), redeem())
    assert sorted(results) == [False, False, True]


async def test_concurrent_password_resets_with_one_token(
    api: httpx.AsyncClient, mailer: OutboxReader
) -> None:
    await register(api)
    await api.post(
        "/api/v1/auth/password/forgot", json={"email": "ada@example.com"}, headers=ORIGIN_HEADERS
    )
    token = mailer.token("ada@example.com", "reset_password")

    async def reset(password: str) -> httpx.Response:
        return await api.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "password": password, "password_confirm": password},
            headers=ORIGIN_HEADERS,
        )

    responses = await asyncio.gather(*(reset(f"new passphrase number {i}") for i in range(3)))
    assert sorted(r.status_code for r in responses) == [200, 400, 400]


async def test_concurrent_first_google_sign_in_creates_one_user(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle
) -> None:
    clients = [
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        for _ in range(3)
    ]
    try:
        responses = await asyncio.gather(*(sign_in(c, fake_google) for c in clients))
    finally:
        for client in clients:
            await client.aclose()
    assert all(r.status_code == 303 for r in responses)
    assert await db.scalar(select(func.count()).select_from(User)) == 1
