from __future__ import annotations

import os

# Tests never run with the developer's real configuration: with ENVIRONMENT=development from
# `.env`, starting the app (TestClient) would run background recovery against the development
# database whenever PostgreSQL happens to be up. Must happen before `app.*` is imported.
os.environ["ENVIRONMENT"] = "test"

import base64
import hashlib
import re
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey
from pydantic import SecretStr
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.core.mail import OutgoingEmail
from app.core.rate_limit import InMemoryRateLimiter, get_rate_limiter
from app.db.models import Base
from app.db.session import engine as app_engine
from app.db.session import get_db
from app.main import app
from app.modules.analysis.engine import EngineFactory
from app.modules.analysis.service import AnalysisManager, get_analysis_manager
from app.modules.auth import google as google_module
from app.modules.auth.google import GoogleOIDCClient
from app.modules.auth.password_router import get_mailer
from app.modules.auth.router import get_google_client
from app.modules.chesscom.client import ChessComClient
from app.modules.chesscom.service import ImportManager, get_import_manager
from tests.fakes.chesscom import FakeChessCom
from tests.fakes.engine import FakeEngine


@event.listens_for(app_engine.sync_engine, "do_connect")
def _forbid_application_engine(*_: Any, **__: Any) -> None:
    """The app's global engine points at the configured (development) database. Tests build
    their own engines (SQLite, or the `_test` database), so any use of this one is a bug."""
    raise RuntimeError("a test used the application's own database engine (development DB)")


CLIENT_ID = "test-client.apps.googleusercontent.com"
CLIENT_SECRET = "test-client-secret"
APP_ORIGIN = "http://localhost:3000"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "secret_key": SecretStr("t" * 48),
        "public_app_url": APP_ORIGIN,
        "google_client_id": CLIENT_ID,
        "google_client_secret": SecretStr(CLIENT_SECRET),
        "mail_backend": "outbox",
    }
    if overrides.get("environment", "test") == "test":
        # Cheap Argon2id so the suite stays fast (only allowed in the test env).
        values.update(argon2_time_cost=1, argon2_memory_kib=1024, argon2_parallelism=1)
    if overrides.get("environment") == "production":
        values["mail_backend"] = None
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    # A file (not :memory: + StaticPool) so every session gets its own
    # connection, as with PostgreSQL: background jobs (imports, analyses) run
    # their own transactions next to the request's.
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        poolclass=NullPool,
        connect_args={"timeout": 30},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _configure(dbapi_connection: Any, _: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def db(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


# --- Fake Google -------------------------------------------------------------
@dataclass
class PendingCode:
    claims: dict[str, Any]
    code_challenge: str


@dataclass
class FakeGoogle:
    """Simulates Google's token and JWKS endpoints, enforcing PKCE."""

    key: RSAKey = field(default_factory=lambda: RSAKey.generate_key(2048, parameters={"kid": "k1"}))
    codes: dict[str, PendingCode] = field(default_factory=dict)
    token_status: int = 200
    token_requests: int = 0
    # Sign ID tokens with a different key (simulates a forged token).
    sign_with: RSAKey | None = None

    def jwks(self) -> Any:
        return KeySet([self.key]).as_dict(private=False)

    def id_token(self, claims: dict[str, Any], key: RSAKey | None = None) -> str:
        signing_key = key or self.key
        header = {"alg": "RS256", "kid": signing_key.kid}
        return jwt.encode(header, claims, signing_key)

    def authorize(self, authorization_url: str, **claim_overrides: Any) -> tuple[str, str]:
        """Approve a consent screen: returns `(code, state)` for the callback."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(authorization_url).query).items()}
        assert query["code_challenge_method"] == "S256"
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": "https://accounts.google.com",
            "aud": query["client_id"],
            "azp": query["client_id"],
            "sub": "google-sub-1",
            "email": "player@example.com",
            "email_verified": True,
            "name": "Ada Player",
            "given_name": "Ada",
            "picture": "https://lh3.googleusercontent.com/a/avatar",
            "nonce": query["nonce"],
            "iat": now,
            "exp": now + 3600,
        }
        claims.update(claim_overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        code = f"code-{uuid.uuid4().hex}"
        self.codes[code] = PendingCode(claims=claims, code_challenge=query["code_challenge"])
        return code, query["state"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url == google_module.JWKS_URI:
            return httpx.Response(200, json=self.jwks())
        if request.url == google_module.TOKEN_ENDPOINT:
            self.token_requests += 1
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "server_error"})
            pending = self.codes.pop(form.get("code", ""), None)
            if pending is None or form.get("client_secret") != CLIENT_SECRET:
                return httpx.Response(400, json={"error": "invalid_grant"})
            digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if challenge != pending.code_challenge:
                return httpx.Response(400, json={"error": "invalid_grant"})
            token = self.id_token(pending.claims, key=self.sign_with)
            return httpx.Response(
                200, json={"access_token": "ya29.discarded", "id_token": token, "expires_in": 3599}
            )
        return httpx.Response(404)


@pytest.fixture
def fake_google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def google_client(settings: Settings, fake_google: FakeGoogle) -> GoogleOIDCClient:
    return GoogleOIDCClient(
        CLIENT_ID,
        CLIENT_SECRET,
        settings.google_redirect_uri,
        transport=httpx.MockTransport(fake_google.handler),
    )


# --- Fake mail ---------------------------------------------------------------
class MailLog(Protocol):
    """What tests read back from a mailer (RecordingMailer or the real outbox)."""

    def to(self, address: str, template: str | None = None) -> list[OutgoingEmail]: ...

    def token(self, address: str, template: str) -> str: ...


TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_-]+)")


@dataclass
class RecordingMailer:
    sent: list[OutgoingEmail] = field(default_factory=list)

    async def send(self, message: OutgoingEmail) -> None:
        self.sent.append(message)

    def to(self, address: str, template: str | None = None) -> list[OutgoingEmail]:
        return [
            m for m in self.sent if m.to == address and (template is None or m.template == template)
        ]

    def token(self, address: str, template: str) -> str:
        """The token in the most recent `template` email to `address`."""
        messages = self.to(address, template)
        assert messages, f"no {template} email to {address}: {self.sent}"
        match = TOKEN_RE.search(messages[-1].text)
        assert match, messages[-1].text
        return match.group(1)


@pytest.fixture
def mailer() -> RecordingMailer:
    return RecordingMailer()


@pytest.fixture
def limiter() -> InMemoryRateLimiter:
    return InMemoryRateLimiter()


# --- Fake Chess.com and Stockfish ----------------------------------------------
@pytest.fixture
def fake_chesscom() -> FakeChessCom:
    return FakeChessCom()


@pytest.fixture
def chesscom_settings() -> Settings:
    """No pacing and no sync cooldown, so tests run instantly."""
    return make_settings(chesscom_request_interval_seconds=0, chesscom_sync_cooldown_seconds=0)


@pytest.fixture
def sleeps() -> list[float]:
    """Delays the Chess.com client asked for (retries); nothing actually sleeps."""
    return []


@pytest.fixture
async def import_manager(
    session_factory: async_sessionmaker[AsyncSession],
    fake_chesscom: FakeChessCom,
    chesscom_settings: Settings,
    sleeps: list[float],
) -> AsyncIterator[ImportManager]:
    async def _sleep(seconds: float) -> None:
        sleeps.append(seconds)

    client = ChessComClient(
        chesscom_settings, transport=httpx.MockTransport(fake_chesscom.handler), sleep=_sleep
    )
    manager = ImportManager(session_factory, client, chesscom_settings)
    yield manager
    await manager.shutdown()


@pytest.fixture
def fake_engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture
async def analysis_manager(
    session_factory: async_sessionmaker[AsyncSession], fake_engine: FakeEngine, settings: Settings
) -> AsyncIterator[AnalysisManager]:
    factory: EngineFactory = fake_engine.factory
    manager = AnalysisManager(session_factory, settings, factory)
    yield manager
    await manager.shutdown()


@pytest.fixture
async def api(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    google_client: GoogleOIDCClient,
    mailer: RecordingMailer,
    limiter: InMemoryRateLimiter,
    import_manager: ImportManager,
    analysis_manager: AnalysisManager,
) -> AsyncIterator[httpx.AsyncClient]:
    """HTTP client against the app with a test database and fake external services."""

    async def _db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_google_client] = lambda: google_client
    app.dependency_overrides[get_mailer] = lambda: mailer
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_import_manager] = lambda: import_manager
    app.dependency_overrides[get_analysis_manager] = lambda: analysis_manager
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http
    app.dependency_overrides.clear()


# --- Flow helpers ------------------------------------------------------------
async def start_google(api: httpx.AsyncClient, **params: str) -> str:
    response = await api.get("/api/v1/auth/google", params=params)
    assert response.status_code == 303, response.text
    return response.headers["location"]


async def sign_in(
    api: httpx.AsyncClient, fake_google: FakeGoogle, *, next: str | None = None, **claims: Any
) -> httpx.Response:
    """Run the whole Google flow; returns the callback response."""
    params = {"next": next} if next else {}
    location = await start_google(api, **params)
    code, state = fake_google.authorize(location, **claims)
    return await api.get("/api/v1/auth/google/callback", params={"code": code, "state": state})


async def csrf_headers(api: httpx.AsyncClient) -> dict[str, str]:
    me = await api.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    return {"X-CSRF-Token": me.json()["csrf_token"], "Origin": APP_ORIGIN}


def redirect_target(response: httpx.Response) -> tuple[str, dict[str, str]]:
    parts = urlsplit(response.headers["location"])
    return parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()}


def replace_cookie(api: httpx.AsyncClient, name: str, value: str, path: str = "/") -> None:
    """Swap a cookie in the client jar, whatever domain/path it was stored under."""
    for cookie in list(api.cookies.jar):
        if cookie.name == name:
            api.cookies.jar.clear(cookie.domain, cookie.path, cookie.name)
    api.cookies.set(name, value, path=path)


def replace_flow_cookie(api: httpx.AsyncClient, value: str) -> None:
    replace_cookie(api, "cw_oauth", value, path="/api/v1/auth/google")


# --- Email + password helpers ------------------------------------------------
PASSWORD = "correct horse battery"
ORIGIN_HEADERS = {"Origin": APP_ORIGIN}


async def register(
    api: httpx.AsyncClient,
    *,
    email: str = "ada@example.com",
    username: str = "ada",
    password: str = PASSWORD,
    confirm: str | None = None,
) -> httpx.Response:
    return await api.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "password": password,
            "password_confirm": password if confirm is None else confirm,
        },
        headers=ORIGIN_HEADERS,
    )


async def login(
    api: httpx.AsyncClient, email: str = "ada@example.com", password: str = PASSWORD
) -> httpx.Response:
    return await api.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers=ORIGIN_HEADERS
    )


async def registered(
    api: httpx.AsyncClient, *, email: str = "ada@example.com", username: str = "ada"
) -> None:
    """Create an account, then sign out the session sign-up opened (tests log in themselves)."""
    response = await register(api, email=email, username=username)
    assert response.status_code == 201, response.text
    logout = await api.post("/api/v1/auth/logout", headers=await csrf_headers(api))
    assert logout.status_code == 204, logout.text
    api.cookies.clear()
