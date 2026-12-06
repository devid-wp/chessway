"""Authentication flows end to end on PostgreSQL, with the real file outbox.

Each scenario goes through the HTTP API exactly as the browser does through the
Next.js proxy (Origin header, cookies, CSRF header), and checks the rows
PostgreSQL ends up with.
"""

from __future__ import annotations

import stat

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.modules.auth.models import AuthIdentity, AuthProvider, UserSession
from app.modules.users.models import User
from tests.conftest import (
    ORIGIN_HEADERS,
    PASSWORD,
    FakeGoogle,
    csrf_headers,
    login,
    redirect_target,
    register,
    registered,
    sign_in,
    start_google,
)
from tests.integration.conftest import OutboxReader

pytestmark = pytest.mark.anyio

NEW_PASSWORD = "a brand new passphrase"


def _second_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def _count(db: AsyncSession, model: type[object]) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)) or 0)


# --- Email registration ------------------------------------------------------
async def test_email_registration_to_dashboard_access(
    api: httpx.AsyncClient, db: AsyncSession, mailer: OutboxReader
) -> None:
    response = await register(api, email="Ada@Example.com", username="Ada_L")
    assert response.status_code == 201, response.text
    assert mailer.files() == []  # sign-up sends no email

    # Signed in straight away.
    me = (await api.get("/api/v1/auth/me")).json()
    # Username was chosen at sign-up: onboarding is complete, AuthGuard lets
    # the user into /dashboard.
    assert me["user"]["onboarded"] is True
    assert me["user"]["username"] == "Ada_L"
    assert sorted(r["pool"] for r in me["user"]["ratings"]) == [
        "blitz",
        "bullet",
        "classical",
        "rapid",
    ]
    assert (await api.get("/api/v1/users/me")).status_code == 200

    # Mail that is sent (here a password reset) lands as a private .eml file.
    await api.post(
        "/api/v1/auth/password/forgot", json={"email": "ada@example.com"}, headers=ORIGIN_HEADERS
    )
    files = mailer.files()
    assert len(files) == 1
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    assert stat.S_IMODE(mailer.directory.stat().st_mode) == 0o700
    assert "/reset-password#token=" in mailer.to("ada@example.com", "reset_password")[0].text

    user = await db.scalar(select(User))
    assert user is not None and user.email == "ada@example.com"
    assert user.created_at.tzinfo is not None
    identity = await db.scalar(select(AuthIdentity))
    assert identity is not None and identity.provider is AuthProvider.PASSWORD
    assert identity.password_hash is not None and identity.password_hash.startswith("$argon2id$")


async def test_oversized_inputs_are_rejected_before_postgres(
    api: httpx.AsyncClient, mailer: OutboxReader
) -> None:
    """SQLite ignores VARCHAR lengths; PostgreSQL raises. Validation must stop
    oversized values first (422, never a 500 from the database)."""
    long_email = f"{'a' * 300}@example.com"
    assert (await register(api, email=long_email)).status_code == 422
    assert (await register(api, username="a" * 64)).status_code == 422
    assert (await login(api, email=long_email)).status_code == 401

    await registered(api)
    await login(api)
    headers = await csrf_headers(api)
    response = await api.patch("/api/v1/users/me", json={"display_name": "x" * 51}, headers=headers)
    assert response.status_code == 422


# --- Email login and logout --------------------------------------------------
async def test_login_cookie_logout_and_revocation(
    api: httpx.AsyncClient, db: AsyncSession, mailer: OutboxReader
) -> None:
    await registered(api)

    wrong = await login(api, password="not the password!")
    unknown = await login(api, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()

    response = await login(api)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("cw_session=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie

    headers = await csrf_headers(api)
    assert (await api.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    assert (await api.get("/api/v1/auth/me")).status_code == 401

    session = await db.scalar(select(UserSession))
    assert session is not None and session.revoked_at is not None
    assert session.revoked_at.tzinfo is not None


# --- Password recovery -------------------------------------------------------
async def test_password_recovery_revokes_every_session(
    api: httpx.AsyncClient, db: AsyncSession, mailer: OutboxReader
) -> None:
    await registered(api)
    await login(api)
    async with _second_client() as laptop:
        assert (await login(laptop)).status_code == 200

        forgot = await api.post(
            "/api/v1/auth/password/forgot",
            json={"email": "ada@example.com"},
            headers=ORIGIN_HEADERS,
        )
        assert forgot.status_code == 202
        token = mailer.token("ada@example.com", "reset_password")

        reset = await api.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "password": NEW_PASSWORD, "password_confirm": NEW_PASSWORD},
            headers=ORIGIN_HEADERS,
        )
        assert reset.status_code == 200, reset.text
        assert (await api.get("/api/v1/auth/me")).status_code == 401
        assert (await laptop.get("/api/v1/auth/me")).status_code == 401

    live = await db.scalar(
        select(func.count()).select_from(UserSession).where(UserSession.revoked_at.is_(None))
    )
    assert live == 0
    assert (await login(api, password=PASSWORD)).status_code == 401
    assert (await login(api, password=NEW_PASSWORD)).status_code == 200

    again = await api.post(
        "/api/v1/auth/password/reset",
        json={
            "token": token,
            "password": "yet another phrase",
            "password_confirm": "yet another phrase",
        },
        headers=ORIGIN_HEADERS,
    )
    assert again.json()["code"] == "token_used"


# --- Profile -----------------------------------------------------------------
async def test_profile_changes_persist_across_logout(
    api: httpx.AsyncClient, mailer: OutboxReader
) -> None:
    await registered(api, email="taken@example.com", username="Taken")
    await registered(api)
    await login(api)
    headers = await csrf_headers(api)

    clash = await api.patch("/api/v1/users/me", json={"username": "TAKEN"}, headers=headers)
    assert clash.status_code == 409

    updated = await api.patch(
        "/api/v1/users/me",
        json={"username": "Lovelace", "display_name": "Ada Lovelace"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    await api.post("/api/v1/auth/logout", headers=headers)

    await login(api)
    me = (await api.get("/api/v1/auth/me")).json()["user"]
    assert (me["username"], me["display_name"]) == ("Lovelace", "Ada Lovelace")

    availability = await api.get(
        "/api/v1/auth/username-availability", params={"username": "lovelace"}
    )
    assert availability.json()["reason"] == "taken"


# --- Google ------------------------------------------------------------------
async def test_google_sign_up_and_onboarding(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle
) -> None:
    location = await start_google(api)
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")

    response = await sign_in(api, fake_google)
    assert redirect_target(response)[0] == "/onboarding"
    me = (await api.get("/api/v1/auth/me")).json()["user"]
    assert me["onboarded"] is False and len(me["ratings"]) == 4

    headers = await csrf_headers(api)
    done = await api.patch("/api/v1/users/me", json={"username": "AdaG"}, headers=headers)
    assert done.json()["onboarded"] is True

    # Returning user goes straight to the app.
    api.cookies.clear()
    again = await sign_in(api, fake_google)
    assert redirect_target(again)[0] == "/dashboard"
    assert await _count(db, User) == 1


async def test_unverified_password_account_does_not_block_google(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle
) -> None:
    await registered(api, email="player@example.com")
    api.cookies.clear()

    response = await sign_in(api, fake_google, email="player@example.com", sub="owner")

    assert redirect_target(response)[0] == "/onboarding"
    assert await _count(db, User) == 2


async def test_google_link_to_password_account_and_no_silent_merge(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle, mailer: OutboxReader
) -> None:
    await registered(api, email="player@example.com")
    # Sign-up doesn't verify the address; a completed password reset proves the
    # mailbox, and only then does the account own its email against Google.
    await api.post(
        "/api/v1/auth/password/forgot", json={"email": "player@example.com"}, headers=ORIGIN_HEADERS
    )
    reset = await api.post(
        "/api/v1/auth/password/reset",
        json={
            "token": mailer.token("player@example.com", "reset_password"),
            "password": NEW_PASSWORD,
            "password_confirm": NEW_PASSWORD,
        },
        headers=ORIGIN_HEADERS,
    )
    assert reset.status_code == 200, reset.text

    # A different Google account with the same (verified) email is refused.
    refused = await sign_in(api, fake_google, email="player@example.com", sub="stranger")
    assert redirect_target(refused) == ("/login", {"error": "email_in_use"})
    assert await _count(db, User) == 1

    # Linking only works while signed in.
    await login(api, email="player@example.com", password=NEW_PASSWORD)
    user_id = (await api.get("/api/v1/auth/me")).json()["user"]["id"]
    location = await start_google(api, intent="link")
    code, state = fake_google.authorize(location, email="player@example.com")
    linked = await api.get("/api/v1/auth/google/callback", params={"code": code, "state": state})
    assert redirect_target(linked) == ("/settings", {"linked": "google"})

    api.cookies.clear()
    await sign_in(api, fake_google, email="player@example.com")
    assert (await api.get("/api/v1/auth/me")).json()["user"]["id"] == user_id
    rows = (
        await db.execute(text("SELECT provider, count(*) FROM auth_identities GROUP BY provider"))
    ).all()
    assert sorted(tuple(r) for r in rows) == [("google", 1), ("password", 1)]
