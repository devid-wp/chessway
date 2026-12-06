"""Google OAuth: flow start, callback validation, account creation and linking."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from itsdangerous import TimestampSigner, URLSafeTimedSerializer
from joserfc.jwk import RSAKey
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.main import app
from app.modules.auth.models import AuthIdentity, AuthProvider, UserSession
from app.modules.auth.router import FLOW_SALT, get_google_client
from app.modules.users.models import AccountStatus, User
from tests.conftest import (
    APP_ORIGIN,
    CLIENT_ID,
    FakeGoogle,
    csrf_headers,
    redirect_target,
    replace_flow_cookie,
    sign_in,
    start_google,
)

pytestmark = pytest.mark.anyio


async def _count(db: AsyncSession, model: type[Any]) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)) or 0)


# --- Starting the flow -------------------------------------------------------
async def test_start_redirects_to_google_with_state_nonce_and_pkce(
    api: httpx.AsyncClient, settings: Settings
) -> None:
    response = await api.get("/api/v1/auth/google")

    assert response.status_code == 303
    url = urlsplit(response.headers["location"])
    assert (
        f"{url.scheme}://{url.netloc}{url.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    )
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == f"{APP_ORIGIN}/api/v1/auth/google/callback"
    assert query["response_type"] == "code"
    assert set(query["scope"].split()) == {"openid", "email", "profile"}
    assert query["code_challenge_method"] == "S256"
    assert len(query["code_challenge"]) == 43
    assert len(query["state"]) >= 43 and len(query["nonce"]) >= 43
    # Client secret never reaches the browser.
    assert "client_secret" not in response.headers["location"]

    cookie = response.headers["set-cookie"]
    assert "cw_oauth=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api/v1/auth/google" in cookie


async def test_each_start_uses_fresh_state(api: httpx.AsyncClient) -> None:
    first = parse_qs(urlsplit(await start_google(api)).query)["state"]
    second = parse_qs(urlsplit(await start_google(api)).query)["state"]
    assert first != second


async def test_start_without_credentials_redirects_to_login_error(
    api: httpx.AsyncClient,
) -> None:
    app.dependency_overrides[get_google_client] = lambda: None

    response = await api.get("/api/v1/auth/google")

    assert redirect_target(response) == ("/login", {"error": "google_unavailable"})


async def test_link_intent_requires_session(api: httpx.AsyncClient) -> None:
    response = await api.get("/api/v1/auth/google", params={"intent": "link"})
    assert redirect_target(response) == ("/login", {"error": "session_required"})


# --- Successful sign-in ------------------------------------------------------
async def test_first_sign_in_creates_user_session_and_ratings(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    response = await sign_in(api, fake_google)

    # New accounts finish registration by confirming a username.
    assert redirect_target(response) == ("/onboarding", {})
    set_cookies = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in set_cookies if c.startswith("cw_session="))
    assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie
    assert "Path=/" in session_cookie and "Max-Age=" in session_cookie
    # The one-time flow cookie is cleared.
    assert any(c.startswith("cw_oauth=") and "Max-Age=0" in c for c in set_cookies)

    user = (await db.scalars(select(User))).one()
    assert user.username == "Ada"
    assert user.display_name == "Ada Player"
    assert user.email == "player@example.com" and user.email_verified
    assert user.avatar_url == "https://lh3.googleusercontent.com/a/avatar"
    assert user.status is AccountStatus.ACTIVE
    assert user.onboarded_at is None
    identity = (await db.scalars(select(AuthIdentity))).one()
    assert (identity.provider, identity.subject) == (AuthProvider.GOOGLE, "google-sub-1")
    assert await _count(db, UserSession) == 1

    me = await api.get("/api/v1/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["user"]["username"] == "Ada"
    assert {r["pool"] for r in body["user"]["ratings"]} == {"bullet", "blitz", "rapid", "classical"}


async def test_session_token_is_stored_hashed(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    token = api.cookies["cw_session"]
    stored = (await db.scalars(select(UserSession))).one()
    assert stored.token_hash != token
    assert len(stored.token_hash) == 64


async def test_onboarded_user_goes_to_safe_next_path(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    patch = await api.patch(
        "/api/v1/users/me", json={"username": "ada_k"}, headers=await csrf_headers(api)
    )
    assert patch.status_code == 200

    again = await sign_in(api, fake_google, next="/play?tc=5")
    assert redirect_target(again) == ("/play", {"tc": "5"})


@pytest.mark.parametrize(
    "next_value",
    ["https://evil.example/", "//evil.example/x", "/\\evil.example", "/api/v1/auth/logout"],
)
async def test_open_redirects_are_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, next_value: str
) -> None:
    await sign_in(api, fake_google)
    await api.patch("/api/v1/users/me", json={"username": "ada_k"}, headers=await csrf_headers(api))

    response = await sign_in(api, fake_google, next=next_value)

    assert response.headers["location"] == f"{APP_ORIGIN}/dashboard"


# --- Duplicate identities and account separation -----------------------------
async def test_repeated_callbacks_do_not_duplicate_accounts(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    for _ in range(3):
        response = await sign_in(api, fake_google, name="Renamed Player")
        assert response.status_code == 303

    assert await _count(db, User) == 1
    assert await _count(db, AuthIdentity) == 1


async def test_same_email_different_google_account_is_a_separate_user(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google, sub="sub-a", email="shared@example.com")
    await sign_in(api, fake_google, sub="sub-b", email="shared@example.com", email_verified=False)

    users = (await db.scalars(select(User).order_by(User.created_at))).all()
    assert len(users) == 2
    assert users[0].username != users[1].username
    assert {u.email for u in users} == {"shared@example.com"}


async def test_identity_uniqueness_is_enforced_by_the_database(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    user = (await db.scalars(select(User))).one()
    db.add(AuthIdentity(user_id=user.id, provider=AuthProvider.GOOGLE, subject="google-sub-1"))
    with pytest.raises(IntegrityError):
        await db.commit()


async def test_login_replaces_existing_session(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    first_token = api.cookies["cw_session"]
    await sign_in(api, fake_google)

    assert api.cookies["cw_session"] != first_token
    sessions = (await db.scalars(select(UserSession).order_by(UserSession.created_at))).all()
    assert len(sessions) == 2
    assert sessions[0].revoked_at is not None and sessions[1].revoked_at is None


async def test_suspended_account_cannot_sign_in(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)
    await api.post("/api/v1/auth/logout", headers=await csrf_headers(api))
    user = (await db.scalars(select(User))).one()
    user.status = AccountStatus.SUSPENDED
    await db.commit()

    response = await sign_in(api, fake_google)

    assert redirect_target(response) == ("/login", {"error": "account_disabled"})
    assert "cw_session" not in api.cookies


# --- Invalid callbacks -------------------------------------------------------
async def _callback(api: httpx.AsyncClient, **params: str) -> httpx.Response:
    return await api.get("/api/v1/auth/google/callback", params=params)


async def test_callback_without_flow_cookie_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    location = await start_google(api)
    code, state = fake_google.authorize(location)
    api.cookies.clear()

    response = await _callback(api, code=code, state=state)

    assert redirect_target(response) == ("/login", {"error": "invalid_state"})
    assert fake_google.token_requests == 0


async def test_callback_with_wrong_state_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    location = await start_google(api)
    code, _ = fake_google.authorize(location)

    response = await _callback(api, code=code, state="attacker-state")

    assert redirect_target(response) == ("/login", {"error": "invalid_state"})
    assert fake_google.token_requests == 0
    assert await _count(db, User) == 0


async def test_callback_without_state_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    location = await start_google(api)
    code, _ = fake_google.authorize(location)
    response = await _callback(api, code=code)
    assert redirect_target(response) == ("/login", {"error": "invalid_state"})


async def test_tampered_flow_cookie_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, settings: Settings
) -> None:
    location = await start_google(api)
    code, state = fake_google.authorize(location)
    forged = URLSafeTimedSerializer("not-the-server-key", salt=FLOW_SALT).dumps(
        {"state": state, "nonce": "n", "verifier": "v" * 64, "next": "/", "intent": "login"}
    )
    replace_flow_cookie(api, forged)

    response = await _callback(api, code=code, state=state)

    assert redirect_target(response) == ("/login", {"error": "invalid_state"})


async def test_expired_flow_cookie_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, settings: Settings
) -> None:
    class PastSigner(TimestampSigner):
        def get_timestamp(self) -> int:
            return int(time.time()) - 3600

    location = await start_google(api)
    code, state = fake_google.authorize(location)
    old = URLSafeTimedSerializer(settings.signing_key, salt=FLOW_SALT, signer=PastSigner).dumps(
        {"state": state, "nonce": "n", "verifier": "v" * 64, "next": "/", "intent": "login"}
    )
    replace_flow_cookie(api, old)

    response = await _callback(api, code=code, state=state)

    assert redirect_target(response) == ("/login", {"error": "flow_expired"})


async def test_provider_error_is_reported(api: httpx.AsyncClient) -> None:
    location = await start_google(api)
    state = parse_qs(urlsplit(location).query)["state"][0]

    response = await _callback(api, error="access_denied", state=state)

    assert redirect_target(response) == ("/login", {"error": "access_denied"})


async def test_missing_code_is_rejected(api: httpx.AsyncClient) -> None:
    location = await start_google(api)
    state = parse_qs(urlsplit(location).query)["state"][0]
    response = await _callback(api, state=state)
    assert redirect_target(response) == ("/login", {"error": "invalid_request"})


async def test_flow_cookie_cannot_be_replayed(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    location = await start_google(api)
    flow_cookie = api.cookies["cw_oauth"]
    code, state = fake_google.authorize(location)
    assert (await _callback(api, code=code, state=state)).status_code == 303

    # Same flow again: the code is single-use at Google.
    replace_flow_cookie(api, flow_cookie)
    response = await _callback(api, code=code, state=state)
    assert redirect_target(response) == ("/login", {"error": "token_exchange_failed"})


async def test_wrong_pkce_verifier_fails_token_exchange(
    api: httpx.AsyncClient, fake_google: FakeGoogle, settings: Settings
) -> None:
    location = await start_google(api)
    code, state = fake_google.authorize(location)
    serializer = URLSafeTimedSerializer(settings.signing_key, salt=FLOW_SALT)
    flow = serializer.loads(api.cookies["cw_oauth"])
    flow["verifier"] = "x" * 64
    replace_flow_cookie(api, serializer.dumps(flow))

    response = await _callback(api, code=code, state=state)

    assert redirect_target(response) == ("/login", {"error": "token_exchange_failed"})


async def test_token_endpoint_failure(api: httpx.AsyncClient, fake_google: FakeGoogle) -> None:
    fake_google.token_status = 500
    response = await sign_in(api, fake_google)
    assert redirect_target(response) == ("/login", {"error": "token_exchange_failed"})


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone-else.apps.googleusercontent.com"},
        {"azp": "someone-else.apps.googleusercontent.com"},
        {"iss": "https://evil.example"},
        {"nonce": "replayed-nonce"},
        {"exp": int(time.time()) - 3600},
        {"sub": None},
    ],
    ids=["audience", "authorized-party", "issuer", "nonce", "expired", "no-subject"],
)
async def test_invalid_id_tokens_are_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession, claims: dict[str, Any]
) -> None:
    response = await sign_in(api, fake_google, **claims)

    assert redirect_target(response) == ("/login", {"error": "invalid_id_token"})
    assert await _count(db, User) == 0
    assert "cw_session" not in api.cookies


async def test_forged_id_token_signature_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    fake_google.sign_with = RSAKey.generate_key(2048, parameters={"kid": "k1"})
    response = await sign_in(api, fake_google)
    assert redirect_target(response) == ("/login", {"error": "invalid_id_token"})
    assert await _count(db, User) == 0


async def test_unsafe_picture_url_is_ignored(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google, picture="http://tracker.example/pixel.gif")
    user = (await db.scalars(select(User))).one()
    assert user.avatar_url is None


# --- Linking -----------------------------------------------------------------
async def _link(api: httpx.AsyncClient, fake_google: FakeGoogle, **claims: Any) -> httpx.Response:
    location = await start_google(api, intent="link")
    code, state = fake_google.authorize(location, **claims)
    return await _callback(api, code=code, state=state)


async def test_link_second_google_account(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google)

    response = await _link(api, fake_google, sub="google-sub-2", email="work@example.com")

    assert redirect_target(response) == ("/settings", {"linked": "google"})
    user = (await db.scalars(select(User))).one()
    subjects = set((await db.scalars(select(AuthIdentity.subject))).all())
    assert subjects == {"google-sub-1", "google-sub-2"}
    assert await _count(db, User) == 1
    # Signing in with the linked account reaches the same user.
    await sign_in(api, fake_google, sub="google-sub-2")
    me = await api.get("/api/v1/auth/me")
    assert me.json()["user"]["id"] == str(user.id)


async def test_cannot_link_identity_owned_by_another_user(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    await sign_in(api, fake_google, sub="owner-sub")
    api.cookies.clear()
    await sign_in(api, fake_google, sub="other-sub")

    response = await _link(api, fake_google, sub="owner-sub")

    assert redirect_target(response) == ("/settings", {"error": "identity_in_use"})
    owner_identity = (
        await db.scalars(select(AuthIdentity).where(AuthIdentity.subject == "owner-sub"))
    ).one()
    other_user = (
        await db.scalars(select(User).join(AuthIdentity).where(AuthIdentity.subject == "other-sub"))
    ).one()
    assert owner_identity.user_id != other_user.id


async def test_link_callback_with_different_session_is_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    await sign_in(api, fake_google, sub="first")
    location = await start_google(api, intent="link")
    code, state = fake_google.authorize(location, sub="to-link")
    flow_cookie = api.cookies["cw_oauth"]
    # The browser's session changes to another account before the callback.
    api.cookies.clear()
    await sign_in(api, fake_google, sub="second")
    replace_flow_cookie(api, flow_cookie)

    response = await _callback(api, code=code, state=state)

    assert redirect_target(response) == ("/settings", {"error": "session_mismatch"})
