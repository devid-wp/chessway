"""Email + password accounts: sign-up, login, recovery, Google interplay."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.core.security import hash_token
from app.db.models import Base
from app.db.session import get_db
from app.db.types import utcnow
from app.main import app
from app.modules.auth import password_service
from app.modules.auth.maintenance import purge
from app.modules.auth.models import AuthIdentity, AuthProvider, AuthToken, TokenPurpose, UserSession
from app.modules.ratings.models import RatingPool
from app.modules.users.models import AccountStatus, User
from tests.conftest import (
    APP_ORIGIN,
    ORIGIN_HEADERS,
    PASSWORD,
    FakeGoogle,
    RecordingMailer,
    csrf_headers,
    login,
    make_settings,
    redirect_target,
    register,
    registered,
    sign_in,
    start_google,
)

pytestmark = pytest.mark.anyio

NEW_PASSWORD = "a brand new passphrase"


async def _count(db: AsyncSession, model: type[Any]) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)) or 0)


async def _identity(db: AsyncSession, email: str = "ada@example.com") -> AuthIdentity:
    identity = await db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.provider == AuthProvider.PASSWORD, AuthIdentity.subject == email
        )
    )
    assert identity is not None
    await db.refresh(identity)
    return identity


def _errors(response: httpx.Response) -> dict[str, list[str]]:
    """422 body → {field: [messages]}."""
    assert response.status_code == 422, response.text
    result: dict[str, list[str]] = {}
    for error in response.json()["detail"]:
        result.setdefault(str(error["loc"][-1]), []).append(error["msg"])
    return result


async def _forgot(api: httpx.AsyncClient, email: str) -> httpx.Response:
    return await api.post(
        "/api/v1/auth/password/forgot", json={"email": email}, headers=ORIGIN_HEADERS
    )


async def _reset(
    api: httpx.AsyncClient, token: str, password: str = NEW_PASSWORD
) -> httpx.Response:
    return await api.post(
        "/api/v1/auth/password/reset",
        json={"token": token, "password": password, "password_confirm": password},
        headers=ORIGIN_HEADERS,
    )


# =============================================================================
# Registration
# =============================================================================
async def test_register_creates_account_and_signs_in(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    response = await register(api, email="  Ada@Example.COM ", username="Ada_L")

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["username"] == "Ada_L"
    assert body["user"]["onboarded"] is True  # straight to the dashboard
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("cw_session=") and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "password_hash" not in response.text

    # The session works immediately, including CSRF-protected requests.
    me = await api.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["csrf_token"] == body["csrf_token"]
    logout = await api.post("/api/v1/auth/logout", headers=await csrf_headers(api))
    assert logout.status_code == 204

    user = await db.scalar(select(User))
    assert user is not None
    assert user.username == "Ada_L" and user.display_name == "Ada_L"
    assert user.email == "ada@example.com"
    assert user.onboarded_at is not None  # username chosen at sign-up
    assert {r.pool for r in user.ratings} == set(RatingPool)

    identity = await _identity(db)
    assert identity.user_id == user.id
    assert identity.last_login_at is not None
    assert identity.password_hash is not None
    assert identity.password_hash.startswith("$argon2id$")
    assert PASSWORD not in identity.password_hash

    # No email is involved in sign-up.
    assert mailer.sent == []
    assert await _count(db, AuthToken) == 0


async def test_register_replaces_an_existing_session(
    api: httpx.AsyncClient, db: AsyncSession
) -> None:
    await registered(api)
    first = (await login(api)).json()["csrf_token"]

    second = await register(api, email="grace@example.com", username="grace")

    assert second.status_code == 201
    assert second.json()["csrf_token"] != first
    active = await db.scalars(select(UserSession).where(UserSession.revoked_at.is_(None)))
    assert [row.csrf_token for row in active] == [second.json()["csrf_token"]]
    old = await db.scalar(select(UserSession).where(UserSession.csrf_token == first))
    assert old is not None and old.revoked_at is not None
    assert (await api.get("/api/v1/auth/me")).json()["user"]["username"] == "grace"


async def test_verification_endpoints_no_longer_exist(api: httpx.AsyncClient) -> None:
    for path in ("/api/v1/auth/email/verify", "/api/v1/auth/email/resend"):
        response = await api.post(
            path, json={"token": "x", "email": "a@b.co"}, headers=ORIGIN_HEADERS
        )
        assert response.status_code == 404, path


@pytest.mark.parametrize(
    "email", ["not-an-email", "a@b", "ada@@example.com", "a b@example.com", ""]
)
async def test_register_rejects_invalid_email(api: httpx.AsyncClient, email: str) -> None:
    assert "email" in _errors(await register(api, email=email))


async def test_duplicate_email_is_rejected_case_insensitively(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    assert (await register(api)).status_code == 201
    api.cookies.clear()
    second = await register(api, email="ADA@example.com", username="someone_else")

    assert second.status_code == 409
    assert second.json()["code"] == "email_taken"
    assert "set-cookie" not in second.headers
    assert await _count(db, User) == 1
    assert mailer.sent == []


async def test_duplicate_username_is_rejected_case_insensitively(
    api: httpx.AsyncClient, db: AsyncSession
) -> None:
    await register(api, username="Magnus")
    response = await register(api, email="other@example.com", username="magnus")

    assert response.status_code == 409
    assert response.json()["code"] == "username_taken"
    assert await _count(db, User) == 1


@pytest.mark.parametrize(
    ("password", "fragment"),
    [
        ("short1!", "at least 10"),
        ("1234567890", "common"),
        ("aaaaaaaaaaaa", "common"),
        ("my-ada-password-123", "username"),
        ("x" * 129, "at most 128"),
    ],
)
async def test_register_rejects_weak_passwords(
    api: httpx.AsyncClient, db: AsyncSession, password: str, fragment: str
) -> None:
    errors = _errors(
        await register(api, email="zed@example.com", username="ada", password=password)
    )
    assert any(fragment in message for message in errors["password"]), errors
    assert await _count(db, User) == 0


async def test_register_rejects_password_containing_email_name(api: httpx.AsyncClient) -> None:
    errors = _errors(
        await register(api, email="lovelace@example.com", password="lovelace-rocks-2026")
    )
    assert any("email" in message for message in errors["password"])


async def test_register_rejects_mismatched_confirmation(api: httpx.AsyncClient) -> None:
    errors = _errors(await register(api, confirm="something else entirely"))
    assert errors == {"password_confirm": ["Value error, Passwords don't match"]}


@pytest.mark.parametrize(("username", "fragment"), [("ab", "3-20"), ("admin", "reserved")])
async def test_register_rejects_bad_usernames(
    api: httpx.AsyncClient, username: str, fragment: str
) -> None:
    errors = _errors(await register(api, username=username))
    assert fragment in errors["username"][0]


async def test_register_rejects_unknown_fields(api: httpx.AsyncClient) -> None:
    response = await api.post(
        "/api/v1/auth/register",
        json={
            "email": "ada@example.com",
            "username": "ada",
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "email_verified": True,
        },
        headers=ORIGIN_HEADERS,
    )
    assert response.status_code == 422


async def test_register_race_on_same_email_creates_one_account(
    api: httpx.AsyncClient,
    db: AsyncSession,
    mailer: RecordingMailer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pre-check misses a row a concurrent request just committed; the
    unique constraint catches it and the loser gets a conflict."""
    await register(api)
    real_find = password_service.find_password_identity
    calls = 0

    async def stale_first_lookup(session: AsyncSession, email: str) -> AuthIdentity | None:
        nonlocal calls
        calls += 1
        return None if calls == 1 else await real_find(session, email)

    monkeypatch.setattr(password_service, "find_password_identity", stale_first_lookup)
    response = await register(api, username="racer")

    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"
    assert calls == 2
    assert await _count(db, User) == 1


async def test_concurrent_duplicate_registrations(
    tmp_path: Path, settings: Settings, mailer: RecordingMailer, api: httpx.AsyncClient
) -> None:
    """Real concurrency: separate connections to one database file."""
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'race.db'}", connect_args={"timeout": 30}
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fk(dbapi_connection: Any, _: Any) -> None:
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _db() -> Any:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    try:
        same_email = await asyncio.gather(
            *(register(api, email="race@example.com", username=f"racer{i}") for i in range(4))
        )
        same_username = await asyncio.gather(
            *(register(api, email=f"user{i}@example.com", username="Solo") for i in range(4))
        )
        async with factory() as session:
            emails = await session.scalar(
                select(func.count())
                .select_from(AuthIdentity)
                .where(AuthIdentity.subject == "race@example.com")
            )
            solos = await session.scalar(
                select(func.count()).select_from(User).where(func.lower(User.username) == "solo")
            )
    finally:
        await engine.dispose()

    assert sorted(r.status_code for r in same_email) == [201, 409, 409, 409]
    assert emails == 1
    assert sorted(r.status_code for r in same_username) == [201, 409, 409, 409]
    assert solos == 1


async def test_register_with_email_of_google_account_does_not_create_duplicate(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google, email="player@example.com")
    api.cookies.clear()

    response = await register(api, email="Player@example.com", username="newbie")

    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"
    assert "set-cookie" not in response.headers
    assert await _count(db, User) == 1


async def test_register_is_rate_limited_per_ip(api: httpx.AsyncClient) -> None:
    for i in range(10):
        response = await register(api, email=f"u{i}@example.com", username=f"user{i}")
        assert response.status_code == 201
    response = await register(api, email="late@example.com", username="late")
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert int(response.headers["retry-after"]) > 0


async def test_register_does_not_need_email_delivery(
    api: httpx.AsyncClient, settings: Settings, db: AsyncSession
) -> None:
    settings.mail_backend = "disabled"
    response = await register(api)
    assert response.status_code == 201
    assert await _count(db, User) == 1
    providers = (await api.get("/api/v1/auth/providers")).json()
    assert providers["email_delivery"] is False


# --- Origin / CSRF for anonymous endpoints -----------------------------------
@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Referer": "https://evil.example/page"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
async def test_anonymous_posts_reject_untrusted_origins(
    api: httpx.AsyncClient, db: AsyncSession, headers: dict[str, str]
) -> None:
    body = {"email": "ada@example.com", "password": PASSWORD}
    response = await api.post("/api/v1/auth/login", json=body, headers=headers)
    assert response.status_code == 403
    response = await api.post(
        "/api/v1/auth/register",
        json={**body, "username": "ada", "password_confirm": PASSWORD},
        headers=headers,
    )
    assert response.status_code == 403
    assert await _count(db, User) == 0


async def test_form_encoded_cross_site_posts_are_not_parsed(api: httpx.AsyncClient) -> None:
    """A plain HTML form can't produce a JSON body the API accepts."""
    response = await api.post(
        "/api/v1/auth/login",
        content='{"email": "ada@example.com", "password": "x"}',
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 422


# =============================================================================
# Login
# =============================================================================
async def test_login_with_correct_credentials_creates_a_session(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api)

    response = await login(api, email="ADA@example.com ")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["username"] == "ada"
    assert body["user"]["identities"][0]["provider"] == "password"
    assert "password_hash" not in response.text
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("cw_session=") and "HttpOnly" in cookie and "SameSite=lax" in cookie

    me = await api.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["csrf_token"] == body["csrf_token"]
    session = await db.scalar(select(UserSession).where(UserSession.revoked_at.is_(None)))
    assert session is not None and session.csrf_token == body["csrf_token"]
    identity = await _identity(db)
    assert identity.last_login_at is not None


async def test_password_session_works_with_csrf_protected_endpoints_and_logout(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    await login(api)
    headers = await csrf_headers(api)

    updated = await api.patch("/api/v1/users/me", json={"display_name": "Ada L"}, headers=headers)
    assert updated.status_code == 200
    assert (await api.patch("/api/v1/users/me", json={"display_name": "X"})).status_code == 403

    assert (await api.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_wrong_password_and_unknown_email_are_indistinguishable(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)

    wrong = await login(api, password="not the password!")
    unknown = await login(api, email="nobody@example.com")
    malformed = await login(api, email="not an email")

    for response in (wrong, unknown, malformed):
        assert response.status_code == 401
        assert response.json() == {
            "detail": "Invalid email or password.",
            "code": "invalid_credentials",
        }
        assert "set-cookie" not in response.headers


async def test_suspended_account_cannot_log_in_and_loses_sessions(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api)
    assert (await login(api)).status_code == 200

    await db.execute(update(User).values(status=AccountStatus.SUSPENDED))
    await db.commit()

    assert (await api.get("/api/v1/auth/me")).status_code == 401
    response = await login(api)
    assert response.status_code == 403
    assert response.json()["code"] == "account_disabled"
    # Wrong password on a suspended account reveals nothing.
    assert (await login(api, password="wrong wrong wrong")).status_code == 401


async def test_login_replaces_an_existing_session(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api)
    await login(api)
    first = (await api.get("/api/v1/auth/me")).json()["csrf_token"]
    await login(api)

    sessions = (await db.scalars(select(UserSession).order_by(UserSession.created_at))).all()
    # Sign-up's own session (signed out by `registered`), then the two logins.
    assert len(sessions) == 3
    assert sessions[1].csrf_token == first and sessions[1].revoked_at is not None
    assert sessions[2].revoked_at is None


async def test_login_failures_are_rate_limited_per_address(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    for _ in range(8):
        assert (await login(api, password="wrong wrong wrong")).status_code == 401

    blocked = await login(api)  # even the right password waits
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    # Other addresses are unaffected...
    assert (await login(api, email="other@example.com")).status_code == 401
    # ...and unknown addresses are limited the same way (no enumeration).
    for _ in range(8):
        await login(api, email="ghost@example.com")
    assert (await login(api, email="ghost@example.com")).status_code == 429


async def test_successful_login_resets_failure_count(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    for _ in range(7):
        await login(api, password="wrong wrong wrong")
    assert (await login(api)).status_code == 200
    for _ in range(7):
        assert (await login(api, password="wrong wrong wrong")).status_code == 401


async def test_login_is_rate_limited_per_ip(api: httpx.AsyncClient) -> None:
    for i in range(30):
        await login(api, email=f"user{i}@example.com")
    assert (await login(api, email="fresh@example.com")).status_code == 429


async def test_login_upgrades_outdated_hash(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer, settings: Settings
) -> None:
    await registered(api)
    old_hash = (await _identity(db)).password_hash
    settings.argon2_time_cost = 2

    assert (await login(api)).status_code == 200
    new_hash = (await _identity(db)).password_hash
    assert new_hash != old_hash and new_hash is not None and ",t=2," in new_hash
    assert (await login(api)).status_code == 200


async def test_secrets_never_reach_logs(
    api: httpx.AsyncClient, mailer: RecordingMailer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await registered(api)
    await login(api)
    await _forgot(api, "ada@example.com")
    token = mailer.token("ada@example.com", "reset_password")
    await _reset(api, token)

    logged = caplog.text
    for secret in (PASSWORD, NEW_PASSWORD, token):
        assert secret not in logged


# =============================================================================
# Password recovery
# =============================================================================
async def test_password_reset_flow_revokes_sessions(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api)
    await login(api)
    assert (await api.get("/api/v1/auth/me")).status_code == 200

    other_device = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    )
    async with other_device:
        assert (await login(other_device)).status_code == 200

        assert (await _forgot(api, "ada@example.com")).status_code == 202
        token = mailer.token("ada@example.com", "reset_password")
        assert "/reset-password#token=" in mailer.to("ada@example.com", "reset_password")[0].text

        check = await api.post(
            "/api/v1/auth/password/reset/check", json={"token": token}, headers=ORIGIN_HEADERS
        )
        assert check.status_code == 200

        response = await _reset(api, token)
        assert response.status_code == 200, response.text

        # Every session, on every device, is gone.
        assert (await api.get("/api/v1/auth/me")).status_code == 401
        assert (await other_device.get("/api/v1/auth/me")).status_code == 401
    sessions = (await db.scalars(select(UserSession))).all()
    assert sessions and all(s.revoked_at is not None for s in sessions)

    assert (await login(api)).status_code == 401
    assert (await login(api, password=NEW_PASSWORD)).status_code == 200


async def test_reset_token_cannot_be_reused(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    await _forgot(api, "ada@example.com")
    token = mailer.token("ada@example.com", "reset_password")
    assert (await _reset(api, token)).status_code == 200

    again = await _reset(api, token, password="yet another passphrase")
    assert again.status_code == 400
    assert again.json()["code"] == "token_used"
    assert (await login(api, password=NEW_PASSWORD)).status_code == 200


async def test_expired_reset_token_is_rejected(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api)
    await _forgot(api, "ada@example.com")
    await db.execute(
        update(AuthToken)
        .where(AuthToken.purpose == TokenPurpose.RESET_PASSWORD)
        .values(expires_at=utcnow() - timedelta(seconds=1))
    )
    await db.commit()

    response = await _reset(api, mailer.token("ada@example.com", "reset_password"))
    assert response.status_code == 400
    assert response.json()["code"] == "token_expired"
    assert (await login(api)).status_code == 200  # old password still works


async def test_rejected_new_password_does_not_burn_the_link(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    await _forgot(api, "ada@example.com")
    token = mailer.token("ada@example.com", "reset_password")

    assert "password" in _errors(await _reset(api, token, password="short"))
    assert (await _reset(api, token)).status_code == 200


async def test_newer_reset_request_supersedes_older_link(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    await _forgot(api, "ada@example.com")
    first = mailer.token("ada@example.com", "reset_password")
    await _forgot(api, "ada@example.com")
    second = mailer.token("ada@example.com", "reset_password")

    assert (await _reset(api, first)).json()["code"] == "token_used"
    assert (await _reset(api, second)).status_code == 200


async def test_forgot_password_is_generic_for_unknown_addresses(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    await registered(api)
    sent_before = len(mailer.sent)

    known = await _forgot(api, "ada@example.com")
    unknown = await _forgot(api, "nobody@example.com")

    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(mailer.sent) == sent_before + 1
    assert not mailer.to("nobody@example.com")


async def test_forgot_password_for_google_account_explains_google_sign_in(
    api: httpx.AsyncClient, fake_google: FakeGoogle, mailer: RecordingMailer
) -> None:
    await sign_in(api, fake_google, email="player@example.com")
    response = await _forgot(api, "player@example.com")
    assert response.status_code == 202
    assert mailer.to("player@example.com", "google_account_exists")


async def test_reset_by_mailbox_owner_defeats_pre_registered_account(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    """Someone signs up with another person's address (never verified). The real
    owner resets the password: the squatter's password is gone and the address
    is verified."""
    await register(api, email="victim@example.com", username="squatter")
    await _forgot(api, "victim@example.com")
    assert (
        await _reset(api, mailer.token("victim@example.com", "reset_password"))
    ).status_code == 200

    identity = await _identity(db, "victim@example.com")
    assert identity.email_verified is True
    assert (await login(api, email="victim@example.com")).status_code == 401
    assert (await login(api, email="victim@example.com", password=NEW_PASSWORD)).status_code == 200


async def test_suspended_account_cannot_reset(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api)
    await _forgot(api, "ada@example.com")
    token = mailer.token("ada@example.com", "reset_password")
    await db.execute(update(User).values(status=AccountStatus.SUSPENDED))
    await db.commit()

    assert (await _reset(api, token)).json()["code"] == "token_invalid"
    sent_before = len(mailer.sent)
    assert (await _forgot(api, "ada@example.com")).status_code == 202
    assert len(mailer.sent) == sent_before


# =============================================================================
# Google compatibility and account linking
# =============================================================================
async def test_google_and_password_sessions_are_the_same_shape(
    api: httpx.AsyncClient, fake_google: FakeGoogle, mailer: RecordingMailer
) -> None:
    await sign_in(api, fake_google, email="player@example.com")
    google_me = (await api.get("/api/v1/auth/me")).json()
    api.cookies.clear()

    await registered(api, username="pwuser")
    await login(api)
    password_me = (await api.get("/api/v1/auth/me")).json()

    assert google_me.keys() == password_me.keys()
    assert google_me["user"].keys() == password_me["user"].keys()
    assert google_me["user"]["identities"][0]["provider"] == "google"
    assert password_me["user"]["identities"][0]["provider"] == "password"


async def test_providers_lists_both_methods(api: httpx.AsyncClient) -> None:
    assert (await api.get("/api/v1/auth/providers")).json() == {
        "google": True,
        "password": True,
        "email_delivery": True,
        "password_min_length": 10,
    }


async def test_new_google_sign_in_does_not_take_over_a_verified_password_account(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle, mailer: RecordingMailer
) -> None:
    await registered(api, email="player@example.com")
    # Only a password reset proves the mailbox, which is what makes the address "owned".
    await _forgot(api, "player@example.com")
    await _reset(api, mailer.token("player@example.com", "reset_password"))

    response = await sign_in(api, fake_google, email="Player@Example.com", sub="google-new")

    assert redirect_target(response) == ("/login", {"error": "email_in_use"})
    assert "cw_session=" not in response.headers.get("set-cookie", "")
    assert await _count(db, User) == 1
    assert await _count(db, AuthIdentity) == 1


async def test_unverified_password_account_does_not_block_google(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle
) -> None:
    """An unconfirmed (possibly squatted) sign-up must not lock the real owner out
    of Google sign-in, and is never merged into the Google account."""
    await register(api, email="player@example.com", username="squatter")

    response = await sign_in(api, fake_google, email="player@example.com")

    assert redirect_target(response)[0] == "/onboarding"
    assert await _count(db, User) == 2
    identities = (await db.scalars(select(AuthIdentity))).all()
    assert len({i.user_id for i in identities}) == 2


async def test_unverified_google_email_is_not_treated_as_collision(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle, mailer: RecordingMailer
) -> None:
    await registered(api, email="player@example.com")
    response = await sign_in(api, fake_google, email="player@example.com", email_verified=False)
    assert redirect_target(response)[0] == "/onboarding"
    assert await _count(db, User) == 2


async def test_existing_google_account_keeps_working(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle, mailer: RecordingMailer
) -> None:
    await sign_in(api, fake_google, email="player@example.com")
    user_id = (await api.get("/api/v1/auth/me")).json()["user"]["id"]
    api.cookies.clear()

    # A password sign-up for the same address is refused (by email)...
    await register(api, email="player@example.com", username="copycat")
    # ...and the Google account signs in exactly as before.
    response = await sign_in(api, fake_google, email="player@example.com")
    assert response.status_code == 303
    assert (await api.get("/api/v1/auth/me")).json()["user"]["id"] == user_id
    assert await _count(db, User) == 1


async def test_password_account_links_google_only_while_signed_in(
    api: httpx.AsyncClient, db: AsyncSession, fake_google: FakeGoogle, mailer: RecordingMailer
) -> None:
    await registered(api, email="player@example.com")
    await login(api, email="player@example.com")
    user_id = (await api.get("/api/v1/auth/me")).json()["user"]["id"]

    location = await start_google(api, intent="link")
    code, state = fake_google.authorize(location, email="player@example.com")
    linked = await api.get("/api/v1/auth/google/callback", params={"code": code, "state": state})
    assert redirect_target(linked) == ("/settings", {"linked": "google"})

    providers = {
        i["provider"] for i in (await api.get("/api/v1/auth/me")).json()["user"]["identities"]
    }
    assert providers == {"password", "google"}

    # Signing in with the linked Google account lands in the same account.
    api.cookies.clear()
    await sign_in(api, fake_google, email="player@example.com")
    assert (await api.get("/api/v1/auth/me")).json()["user"]["id"] == user_id
    assert await _count(db, User) == 1


async def test_public_username_availability(api: httpx.AsyncClient) -> None:
    await register(api, username="Taken")

    async def check(name: str) -> dict[str, Any]:
        response = await api.get("/api/v1/auth/username-availability", params={"username": name})
        assert response.status_code == 200
        return dict(response.json())

    assert (await check("taken"))["reason"] == "taken"
    assert (await check("admin"))["reason"] == "reserved"
    assert (await check("x"))["reason"] == "invalid"
    assert (await check("Fresh"))["available"] is True


# =============================================================================
# Maintenance
# =============================================================================
async def test_purge_removes_old_tokens_and_never_accounts(
    api: httpx.AsyncClient, db: AsyncSession, mailer: RecordingMailer
) -> None:
    await registered(api, email="old@example.com", username="old")
    await registered(api, email="new@example.com", username="new")
    await _forgot(api, "old@example.com")
    await _forgot(api, "new@example.com")
    stale = mailer.token("old@example.com", "reset_password")
    await db.execute(
        update(AuthToken)
        .where(AuthToken.token_hash == hash_token(stale))
        .values(expires_at=utcnow() - timedelta(days=2))
    )
    # Accounts that never verified their address are as old as they like.
    await db.execute(update(User).values(created_at=utcnow() - timedelta(days=365)))
    await db.commit()

    assert await purge(db) == 1

    assert await _count(db, AuthToken) == 1
    assert await _count(db, User) == 2
    assert (await login(api, email="old@example.com")).status_code == 200


async def test_settings_reject_unsafe_mail_configuration() -> None:
    with pytest.raises(ValueError, match="outbox"):
        make_settings(
            environment="production", public_app_url="https://x.example", mail_backend="outbox"
        )
    with pytest.raises(ValueError, match="SMTP_HOST"):
        make_settings(mail_backend="smtp")
    production = make_settings(environment="production", public_app_url="https://x.example")
    assert production.mail_backend == "disabled"
    with pytest.raises(ValueError, match="OWASP"):
        make_settings(environment="development", argon2_memory_kib=1024)
    assert APP_ORIGIN in make_settings().trusted_origins


# =============================================================================
# No second factor
# =============================================================================
async def test_password_login_needs_no_second_factor(
    api: httpx.AsyncClient, mailer: RecordingMailer
) -> None:
    """One request with email + password is a complete sign-in: a usable session,
    no challenge payload, no email or code sent, no intermediate step."""
    await registered(api)  # signed out afterwards
    assert (await api.get("/api/v1/auth/me")).status_code == 401

    response = await login(api)

    assert response.status_code == 200
    assert set(response.json()) == {"user", "csrf_token", "expires_at"}
    assert response.json()["user"]["onboarded"] is True
    assert (await api.get("/api/v1/auth/me")).status_code == 200
    assert mailer.sent == []
    for path in ("mfa", "2fa", "otp", "totp", "verify"):
        assert (await api.post(f"/api/v1/auth/{path}", headers=ORIGIN_HEADERS)).status_code in (
            404,
            405,
        )
