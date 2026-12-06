"""FastAPI dependencies for authentication and CSRF protection.

Usage in routers:
    user: CurrentUser                 # any authenticated request
    session: CsrfProtectedSession     # state-changing request (POST/PATCH/...)
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import tokens_equal
from app.db.session import get_db
from app.modules.auth.models import UserSession
from app.modules.auth.sessions import resolve_session, session_cookie_name
from app.modules.users.models import User

CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

DbSession = Annotated[AsyncSession, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


async def get_optional_session(
    request: Request, db: DbSession, settings: AppSettings
) -> UserSession | None:
    token = request.cookies.get(session_cookie_name(settings))
    return await resolve_session(db, token, settings)


OptionalSession = Annotated[UserSession | None, Depends(get_optional_session)]


async def require_session(session: OptionalSession) -> UserSession:
    if session is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Cookie"},
        )
    return session


AuthenticatedSession = Annotated[UserSession, Depends(require_session)]


async def get_current_user(session: AuthenticatedSession) -> User:
    return session.user


CurrentUser = Annotated[User, Depends(get_current_user)]


def _request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin and origin != "null":
        return origin.rstrip("/")
    referer = request.headers.get("referer")
    if referer:
        parts = urlsplit(referer)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return None


def verify_origin(request: Request, settings: Settings) -> None:
    """Reject requests a browser marks as coming from another site.

    `Origin` (or `Referer`) must be trusted when present. `Sec-Fetch-Site:
    cross-site` is refused outright. Non-browser clients send neither header.
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Untrusted origin")
    origin = _request_origin(request)
    if origin is not None and origin not in settings.trusted_origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Untrusted origin")


async def require_trusted_origin(request: Request, settings: AppSettings) -> None:
    """Origin protection for anonymous state-changing endpoints (login, sign-up).

    There is no session yet, so there is no synchronizer token to check. The
    Origin checks above, plus the JSON-only request bodies (a cross-site HTML
    form can't send `application/json` without a CORS preflight), stop
    login CSRF.
    """
    verify_origin(request, settings)


def verify_csrf(request: Request, session: UserSession, settings: Settings) -> None:
    """Reject cross-site state changes.

    Two independent checks: the browser-supplied Origin (or Referer) must be a
    trusted origin when present, and the request must echo the session's
    synchronizer token in the X-CSRF-Token header.
    """
    if request.method in SAFE_METHODS:
        return
    verify_origin(request, settings)
    supplied = request.headers.get(CSRF_HEADER, "")
    if not supplied or not tokens_equal(supplied, session.csrf_token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")


async def require_csrf_session(
    request: Request, session: AuthenticatedSession, settings: AppSettings
) -> UserSession:
    verify_csrf(request, session, settings)
    return session


CsrfProtectedSession = Annotated[UserSession, Depends(require_csrf_session)]
