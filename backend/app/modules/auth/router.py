"""Authentication endpoints: Google sign-in, current session, logout.

Email + password endpoints live in `password_router.py`; both issue the same
sessions (`sessions.py`).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import Settings
from app.core.security import new_token, safe_next_path, tokens_equal
from app.modules.auth.dependencies import (
    AppSettings,
    DbSession,
    OptionalSession,
    verify_csrf,
)
from app.modules.auth.google import GoogleOIDCClient, OAuthError
from app.modules.auth.schemas import ProvidersInfo, SessionInfo
from app.modules.auth.service import (
    AccountDisabledError,
    EmailInUseError,
    IdentityInUseError,
    link_google_identity,
    sign_in_with_google,
)
from app.modules.auth.sessions import (
    clear_session_cookie,
    create_session,
    revoke_all_sessions,
    revoke_session,
    session_cookie_name,
    set_session_cookie,
)
from app.modules.users.schemas import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

FLOW_MAX_AGE_SECONDS = 600
FLOW_SALT = "chessway.auth.google-flow"
LOGIN_PATH = "/login"
ONBOARDING_PATH = "/onboarding"
ACCOUNT_SETTINGS_PATH = "/settings"


@lru_cache(maxsize=4)
def _cached_google_client(
    client_id: str, client_secret: str, redirect_uri: str
) -> GoogleOIDCClient:
    return GoogleOIDCClient(client_id, client_secret, redirect_uri)


def get_google_client(settings: AppSettings) -> GoogleOIDCClient | None:
    """The configured Google client, or None when credentials are missing."""
    if not settings.google_client_id or not settings.google_client_secret:
        return None
    return _cached_google_client(
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        settings.google_redirect_uri,
    )


GoogleClient = Annotated[GoogleOIDCClient | None, Depends(get_google_client)]


# --- OAuth flow cookie -------------------------------------------------------
@dataclass(frozen=True, slots=True)
class OAuthFlow:
    state: str
    nonce: str
    verifier: str
    next: str
    intent: Literal["login", "link"]
    user_id: str | None = None


def _flow_cookie_name(settings: Settings) -> str:
    return "__Secure-cw_oauth" if settings.secure_cookies else "cw_oauth"


def _flow_cookie_path(settings: Settings) -> str:
    return f"{settings.api_v1_prefix}/auth/google"


def _serializer(settings: Settings) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.signing_key, salt=FLOW_SALT)


def _load_flow(raw: str | None, settings: Settings) -> OAuthFlow | Literal["expired"] | None:
    if not raw or len(raw) > 4096:
        return None
    try:
        data: Any = _serializer(settings).loads(raw, max_age=FLOW_MAX_AGE_SECONDS)
        return OAuthFlow(**data)
    except SignatureExpired:
        return "expired"
    except (BadSignature, TypeError, ValueError):
        return None


def _app_url(settings: Settings, path: str, **params: str) -> str:
    query = f"?{urlencode(params)}" if params else ""
    return f"{settings.public_app_origin}{path}{query}"


def _redirect(url: str, settings: Settings) -> RedirectResponse:
    response = RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(
        _flow_cookie_name(settings),
        path=_flow_cookie_path(settings),
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


# --- Endpoints ---------------------------------------------------------------
@router.get("/providers", response_model=ProvidersInfo)
async def providers(google: GoogleClient, settings: AppSettings) -> ProvidersInfo:
    """Which sign-in methods are configured on this server."""
    return ProvidersInfo(
        google=google is not None,
        email_delivery=settings.mail_backend != "disabled",
        password_min_length=settings.password_min_length,
    )


@router.get("/google", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
async def google_start(
    settings: AppSettings,
    google: GoogleClient,
    session: OptionalSession,
    next: Annotated[str | None, Query(max_length=512)] = None,
    intent: Literal["login", "link"] = "login",
) -> RedirectResponse:
    """Begin Google sign-in (or, with `intent=link`, linking to the current account)."""
    error_path = ACCOUNT_SETTINGS_PATH if intent == "link" else LOGIN_PATH
    if google is None:
        return _redirect(_app_url(settings, error_path, error="google_unavailable"), settings)
    if intent == "link" and session is None:
        return _redirect(_app_url(settings, LOGIN_PATH, error="session_required"), settings)

    flow = OAuthFlow(
        state=new_token(),
        nonce=new_token(),
        verifier=new_token(48),  # 64 chars, within PKCE's 43-128 range
        next=safe_next_path(next),
        intent=intent,
        user_id=str(session.user_id) if intent == "link" and session else None,
    )
    response = RedirectResponse(
        google.authorization_url(state=flow.state, nonce=flow.nonce, code_verifier=flow.verifier),
        status_code=status.HTTP_303_SEE_OTHER,
    )
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        _flow_cookie_name(settings),
        _serializer(settings).dumps(asdict(flow)),
        max_age=FLOW_MAX_AGE_SECONDS,
        path=_flow_cookie_path(settings),
        secure=settings.secure_cookies,
        httponly=True,
        # Lax: sent on the top-level GET navigation back from Google.
        samesite="lax",
    )
    return response


@router.get(
    "/google/callback", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse
)
async def google_callback(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    google: GoogleClient,
    session: OptionalSession,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=256)] = None,
) -> RedirectResponse:
    """Google redirects here. Every failure ends on a UI page with an error code."""
    flow = _load_flow(request.cookies.get(_flow_cookie_name(settings)), settings)
    is_link = isinstance(flow, OAuthFlow) and flow.intent == "link"

    def fail(reason: str) -> RedirectResponse:
        path = ACCOUNT_SETTINGS_PATH if is_link else LOGIN_PATH
        return _redirect(_app_url(settings, path, error=reason), settings)

    if google is None:
        return fail("google_unavailable")
    if flow == "expired":
        return fail("flow_expired")
    if flow is None:
        return fail("invalid_state")
    # Bind the callback to this browser's flow before looking at anything else.
    if not state or not tokens_equal(state, flow.state):
        return fail("invalid_state")
    if error is not None:
        return fail("access_denied" if error == "access_denied" else "provider_error")
    if not code:
        return fail("invalid_request")

    try:
        profile = await google.authenticate(
            code=code, code_verifier=flow.verifier, nonce=flow.nonce
        )
    except OAuthError as exc:
        return fail(exc.code)

    if flow.intent == "link":
        if session is None or str(session.user_id) != flow.user_id:
            return fail("session_mismatch")
        try:
            await link_google_identity(db, session.user, profile)
        except IdentityInUseError:
            return fail("identity_in_use")
        return _redirect(_app_url(settings, ACCOUNT_SETTINGS_PATH, linked="google"), settings)

    try:
        user, _created = await sign_in_with_google(db, profile)
    except AccountDisabledError:
        return fail("account_disabled")
    except EmailInUseError:
        return fail("email_in_use")

    # Never reuse a pre-existing session across a login (session fixation).
    if session is not None:
        await revoke_session(db, session)
    new_session, token = await create_session(
        db,
        user,
        settings,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()

    destination = flow.next if user.onboarded_at is not None else ONBOARDING_PATH
    response = _redirect(_app_url(settings, destination), settings)
    set_session_cookie(response, token, new_session.absolute_expires_at, settings)
    return response


@router.get(
    "/me",
    response_model=SessionInfo,
    responses={status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"}},
)
async def me(
    request: Request, settings: AppSettings, session: OptionalSession
) -> SessionInfo | JSONResponse:
    """The signed-in user and their CSRF token, or 401 for anonymous visitors."""
    if session is None:
        response = JSONResponse(
            {"detail": "Not authenticated"}, status_code=status.HTTP_401_UNAUTHORIZED
        )
        if session_cookie_name(settings) in request.cookies:
            clear_session_cookie(response, settings)
        response.headers["Cache-Control"] = "no-store"
        return response
    return SessionInfo(
        user=UserRead.from_user(session.user),
        csrf_token=session.csrf_token,
        expires_at=session.expires_at,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_403_FORBIDDEN: {"description": "CSRF check failed"}},
)
async def logout(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    session: OptionalSession,
    everywhere: bool = False,
) -> Response:
    """End this session (or, with `everywhere=true`, all of the user's sessions)."""
    if session is not None:
        verify_csrf(request, session, settings)
        if everywhere:
            await revoke_all_sessions(db, session.user_id)
        else:
            await revoke_session(db, session)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, settings)
    return response
