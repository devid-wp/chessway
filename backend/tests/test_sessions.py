"""Session authentication, expiry, CSRF and logout."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from fastapi import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.types import utcnow
from app.modules.auth.models import UserSession
from app.modules.auth.sessions import TOUCH_INTERVAL, create_session, set_session_cookie
from app.modules.users.models import AccountStatus, User
from tests.conftest import (
    APP_ORIGIN,
    FakeGoogle,
    csrf_headers,
    make_settings,
    replace_cookie,
    sign_in,
)

pytestmark = pytest.mark.anyio


async def _only_session(db: AsyncSession) -> UserSession:
    db.expire_all()
    return (await db.scalars(select(UserSession))).one()


async def test_me_is_401_for_anonymous_visitors(api: httpx.AsyncClient) -> None:
    response = await api.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


async def test_unknown_session_cookie_is_rejected_and_cleared(api: httpx.AsyncClient) -> None:
    replace_cookie(api, "cw_session", "forged-token")
    response = await api.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert 'cw_session=""' in response.headers["set-cookie"]


async def test_me_returns_user_and_csrf_token(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    response = await api.get("/api/v1/auth/me")
    body = response.json()
    assert response.status_code == 200
    assert body["csrf_token"] == (await _only_session(db)).csrf_token
    assert body["user"]["onboarded"] is False


@pytest.mark.parametrize(
    "path", ["/api/v1/users/me", "/api/v1/users/username-availability?username=x"]
)
async def test_protected_endpoints_require_a_session(api: httpx.AsyncClient, path: str) -> None:
    response = await api.get(path)
    assert response.status_code == 401


async def test_idle_expired_session_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    session = await _only_session(db)
    session.expires_at = utcnow() - timedelta(seconds=1)
    await db.commit()

    assert (await api.get("/api/v1/auth/me")).status_code == 401
    assert (await api.get("/api/v1/users/me")).status_code == 401


async def test_absolute_lifetime_is_enforced(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    session = await _only_session(db)
    session.absolute_expires_at = utcnow() - timedelta(seconds=1)
    await db.commit()
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_revoked_session_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    session = await _only_session(db)
    session.revoked_at = utcnow()
    await db.commit()
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_sessions_of_suspended_users_stop_working(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    user = (await db.scalars(select(User))).one()
    user.status = AccountStatus.SUSPENDED
    await db.commit()
    assert (await api.get("/api/v1/users/me")).status_code == 401


async def test_activity_slides_idle_expiry_within_absolute_cap(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession, settings: Settings
) -> None:
    await sign_in(api, fake_google)
    session = await _only_session(db)
    now = utcnow()
    session.last_seen_at = now - TOUCH_INTERVAL - timedelta(minutes=1)
    session.expires_at = now + timedelta(hours=1)
    session.absolute_expires_at = now + timedelta(days=2)
    await db.commit()

    assert (await api.get("/api/v1/auth/me")).status_code == 200

    session = await _only_session(db)
    assert session.last_seen_at > now - timedelta(seconds=5)
    # Extended past the old idle deadline, but never beyond the absolute cap.
    assert session.expires_at == session.absolute_expires_at


async def test_session_cookie_flags_in_production(db: AsyncSession) -> None:
    settings = make_settings(environment="production", public_app_url="https://chessway.example")
    user = User(username="prod", display_name="Prod")
    db.add(user)
    await db.flush()
    session, token = await create_session(db, user, settings)

    response = Response()
    set_session_cookie(response, token, session.absolute_expires_at, settings)

    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-cw_session=")
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Path=/" in cookie and "Domain" not in cookie


def test_production_requires_a_strong_secret_key() -> None:
    with pytest.raises(ValueError, match="SECRET_KEY"):
        make_settings(environment="production", secret_key=None, public_app_url="https://x.example")
    with pytest.raises(ValueError, match="https"):
        make_settings(environment="production", public_app_url="http://x.example")


# --- CSRF --------------------------------------------------------------------
async def test_state_change_without_csrf_token_is_forbidden(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google)
    response = await api.patch("/api/v1/users/me", json={"display_name": "Mallory"})
    assert response.status_code == 403
    assert response.json()["detail"] == "Invalid CSRF token"


async def test_state_change_with_wrong_csrf_token_is_forbidden(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google)
    response = await api.patch(
        "/api/v1/users/me", json={"display_name": "Mallory"}, headers={"X-CSRF-Token": "guess"}
    )
    assert response.status_code == 403


async def test_state_change_from_untrusted_origin_is_forbidden(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google)
    headers = await csrf_headers(api)
    headers["Origin"] = "https://evil.example"
    response = await api.patch("/api/v1/users/me", json={"display_name": "X"}, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"] == "Untrusted origin"


async def test_csrf_token_is_bound_to_its_session(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google, sub="victim")
    victim_token = (await csrf_headers(api))["X-CSRF-Token"]
    api.cookies.clear()
    await sign_in(api, fake_google, sub="attacker")
    response = await api.patch(
        "/api/v1/users/me",
        json={"display_name": "X"},
        headers={"X-CSRF-Token": victim_token, "Origin": APP_ORIGIN},
    )
    assert response.status_code == 403


# --- Logout ------------------------------------------------------------------
async def test_logout_requires_csrf(api: httpx.AsyncClient, fake_google: FakeGoogle) -> None:
    await sign_in(api, fake_google)
    response = await api.post("/api/v1/auth/logout")
    assert response.status_code == 403
    assert (await api.get("/api/v1/auth/me")).status_code == 200


async def test_logout_revokes_session_and_clears_cookie(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    token = api.cookies["cw_session"]

    response = await api.post("/api/v1/auth/logout", headers=await csrf_headers(api))

    assert response.status_code == 204
    assert 'cw_session=""' in response.headers["set-cookie"]
    assert (await _only_session(db)).revoked_at is not None
    # Even a copy of the old cookie no longer works.
    replace_cookie(api, "cw_session", token)
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_logout_everywhere_revokes_all_sessions(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    other_device = api.cookies["cw_session"]
    api.cookies.clear()
    await sign_in(api, fake_google)

    response = await api.post(
        "/api/v1/auth/logout", params={"everywhere": "true"}, headers=await csrf_headers(api)
    )

    assert response.status_code == 204
    db.expire_all()
    sessions = (await db.scalars(select(UserSession))).all()
    assert len(sessions) == 2 and all(s.revoked_at is not None for s in sessions)
    replace_cookie(api, "cw_session", other_device)
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_logout_without_session_is_a_no_op(api: httpx.AsyncClient) -> None:
    response = await api.post("/api/v1/auth/logout")
    assert response.status_code == 204
