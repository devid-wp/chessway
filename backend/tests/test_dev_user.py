"""Local test-account provisioning (`python -m app.devtools.dev_user`)."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.devtools import dev_user
from app.devtools.dev_user import (
    TEST_EMAIL,
    DevUserError,
    create_test_user,
    reset_test_user_password,
)
from app.modules.auth.models import AuthIdentity, UserSession
from app.modules.users.models import User
from tests.conftest import ORIGIN_HEADERS, make_settings

pytestmark = pytest.mark.anyio


@pytest.fixture
def settings() -> Settings:
    return make_settings(environment="development")


async def _hash(db: AsyncSession) -> str:
    identity = await db.scalar(select(AuthIdentity).where(AuthIdentity.subject == TEST_EMAIL))
    assert identity is not None and identity.password_hash is not None
    await db.refresh(identity)
    return identity.password_hash


async def _sign_in(api: httpx.AsyncClient, password: str) -> httpx.Response:
    return await api.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": password},
        headers=ORIGIN_HEADERS,
    )


async def test_creates_a_usable_normal_user(
    api: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    password = await create_test_user(db, settings)

    assert password is not None and len(password) >= 20
    stored = await _hash(db)
    assert stored.startswith("$argon2id$") and password not in stored
    user = await db.scalar(select(User))
    assert user is not None and user.onboarded_at is not None and user.is_active

    # No verification or second step: one request opens a working session.
    response = await _sign_in(api, password)
    assert response.status_code == 200, response.text
    assert response.json()["user"]["onboarded"] is True  # lands on /dashboard
    assert (await api.get("/api/v1/auth/me")).status_code == 200


async def test_is_repeatable_and_never_overwrites_the_password(
    api: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    password = await create_test_user(db, settings)
    assert password is not None
    before = await _hash(db)

    assert await create_test_user(db, settings) is None
    assert await create_test_user(db, settings) is None

    assert await _hash(db) == before
    assert await db.scalar(select(func.count()).select_from(User)) == 1
    assert (await _sign_in(api, password)).status_code == 200


async def test_reset_is_explicit_replaces_password_and_revokes_sessions(
    api: httpx.AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    old = await create_test_user(db, settings)
    assert old is not None
    assert (await _sign_in(api, old)).status_code == 200

    new = await reset_test_user_password(db, settings)

    assert new != old
    assert (await api.get("/api/v1/auth/me")).status_code == 401  # session revoked
    assert (
        await db.scalar(
            select(func.count()).select_from(UserSession).where(UserSession.revoked_at.is_(None))
        )
        == 0
    )
    assert (await _sign_in(api, old)).status_code == 401
    assert (await _sign_in(api, new)).status_code == 200


async def test_reset_requires_an_existing_account(db: AsyncSession, settings: Settings) -> None:
    with pytest.raises(DevUserError, match="does not exist"):
        await reset_test_user_password(db, settings)


@pytest.mark.parametrize("environment", ["production", "test"])
async def test_blocked_outside_local_development(db: AsyncSession, environment: str) -> None:
    blocked = _settings_for(environment)
    with pytest.raises(DevUserError, match="local development only"):
        await create_test_user(db, blocked)
    with pytest.raises(DevUserError, match="local development only"):
        await reset_test_user_password(db, blocked)
    assert await db.scalar(select(func.count()).select_from(User)) == 0


async def test_blocked_for_a_remote_database(db: AsyncSession) -> None:
    remote = make_settings(environment="development", postgres_host="db.internal.example.com")
    with pytest.raises(DevUserError, match="non-local database"):
        await create_test_user(db, remote)


def _settings_for(environment: str) -> Settings:
    extra = {"public_app_url": "https://chessway.example"} if environment == "production" else {}
    return make_settings(environment=environment, **extra)


def test_cli_exits_non_zero_when_refused(monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(dev_user, "get_settings", lambda: _settings_for("production"))
    assert dev_user.main(["create"]) == 1
    assert "local development only" in capsys.readouterr().err
