"""Email + password endpoints: sign-up, login and recovery.

Every endpoint here is anonymous, so each one:
- passes the Origin check (`require_trusted_origin`),
- accepts JSON bodies only,
- is rate limited per client IP, plus per email address where one is given,
- answers login failures identically whether or not the address has an account
  (login says more only after a correct password). Sign-up can't hide that an
  address is taken, since it signs the user in on success.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ApiError
from app.core.mail import (
    InvalidEmailError,
    Mailer,
    OutgoingEmail,
    deliver,
    make_mailer,
    normalize_email,
)
from app.core.passwords import password_problems
from app.core.rate_limit import (
    EMAIL_SEND_PER_ADDRESS,
    EMAIL_SEND_PER_IP,
    LOGIN_FAILURES_PER_EMAIL,
    LOGIN_PER_IP,
    REGISTER_PER_IP,
    TOKEN_SUBMIT_PER_IP,
    USERNAME_CHECK_PER_IP,
    Limit,
    RateLimiter,
    client_ip,
    get_rate_limiter,
)
from app.modules.auth.dependencies import (
    AppSettings,
    DbSession,
    OptionalSession,
    require_trusted_origin,
)
from app.modules.auth.models import UserSession
from app.modules.auth.password_service import (
    EmailTakenError,
    InvalidCredentialsError,
    authenticate,
    register,
    request_password_reset,
    reset_password,
    reset_target,
)
from app.modules.auth.schemas import (
    EmailRequest,
    LoginRequest,
    Message,
    RegisterRequest,
    ResetPasswordRequest,
    SessionInfo,
    TokenRequest,
)
from app.modules.auth.service import AccountDisabledError
from app.modules.auth.sessions import create_session, revoke_session, set_session_cookie
from app.modules.auth.tokens import TokenError, TokenProblem
from app.modules.users.models import User
from app.modules.users.schemas import UsernameAvailability, UserRead
from app.modules.users.service import UsernameTakenError, check_username

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    dependencies=[Depends(require_trusted_origin)],
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "Untrusted origin"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Rate limited"},
    },
)

Limiter = Annotated[RateLimiter, Depends(get_rate_limiter)]

FORGOT_ACCEPTED = "If that address has a Chessway account, we've sent instructions to it."
TOKEN_MESSAGES = {
    TokenProblem.INVALID: "This link is invalid. Request a new one.",
    TokenProblem.EXPIRED: "This link has expired. Request a new one.",
    TokenProblem.USED: "This link has already been used.",
}


def get_mailer(settings: AppSettings) -> Mailer:
    return make_mailer(settings)


MailerDep = Annotated[Mailer, Depends(get_mailer)]


# --- Helpers -----------------------------------------------------------------
def _enforce(limiter: RateLimiter, limit: Limit, key: str) -> None:
    retry = limiter.retry_after(limit, key)
    if retry is not None:
        raise ApiError(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate_limited",
            "Too many attempts. Please wait and try again.",
            headers={"Retry-After": str(retry)},
        )


def _consume(limiter: RateLimiter, limit: Limit, key: str) -> None:
    _enforce(limiter, limit, key)
    limiter.hit(limit, key)


def _require_email_delivery(settings: Settings) -> None:
    if settings.mail_backend == "disabled":
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "email_unavailable",
            "Email delivery isn't configured on this server.",
        )


def _queue(
    background: BackgroundTasks,
    mailer: Mailer,
    limiter: RateLimiter,
    messages: list[OutgoingEmail],
) -> None:
    """Send after the response. Over-limit addresses are skipped silently, so
    the limit itself doesn't reveal anything about the address."""
    for message in messages:
        if limiter.retry_after(EMAIL_SEND_PER_ADDRESS, message.to) is not None:
            continue
        limiter.hit(EMAIL_SEND_PER_ADDRESS, message.to)
        background.add_task(deliver, mailer, message)


def _field_error(field: str, messages: list[str]) -> RequestValidationError:
    """A 422 shaped exactly like FastAPI's own validation errors."""
    return RequestValidationError(
        [
            {"type": "value_error", "loc": ("body", field), "msg": message, "input": None}
            for message in messages
        ]
    )


def _token_error(exc: TokenError) -> ApiError:
    return ApiError(status.HTTP_400_BAD_REQUEST, exc.problem.value, TOKEN_MESSAGES[exc.problem])


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# --- Sign-up -----------------------------------------------------------------
async def _open_session(
    request: Request,
    response: Response,
    db: AsyncSession,
    settings: Settings,
    user: User,
    current: UserSession | None,
) -> SessionInfo:
    """Start a session for `user`, replacing any existing one (session fixation)."""
    if current is not None:
        await revoke_session(db, current)
    new_session, token = await create_session(
        db,
        user,
        settings,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    set_session_cookie(response, token, new_session.absolute_expires_at, settings)
    return SessionInfo(
        user=UserRead.from_user(user),
        csrf_token=new_session.csrf_token,
        expires_at=new_session.expires_at,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=SessionInfo,
    responses={
        status.HTTP_409_CONFLICT: {"description": "Username or email already in use"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid field"},
    },
)
async def register_account(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: Limiter,
    session: OptionalSession,
) -> SessionInfo:
    """Create an account and sign it in (same session cookie as login)."""
    _no_store(response)
    _consume(limiter, REGISTER_PER_IP, client_ip(request, settings))

    problems = password_problems(
        payload.password,
        min_length=settings.password_min_length,
        email=payload.email,
        username=payload.username,
    )
    if problems:
        raise _field_error("password", problems)

    try:
        user = await register(
            db,
            settings,
            email=payload.email,
            username=payload.username,
            password=payload.password,
        )
    except UsernameTakenError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "username_taken", "This username is already taken."
        ) from None
    except EmailTakenError:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "email_taken",
            "An account with this email already exists. Try signing in.",
        ) from None
    return await _open_session(request, response, db, settings, user, session)


@router.get("/username-availability", response_model=UsernameAvailability)
async def public_username_availability(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    limiter: Limiter,
    username: Annotated[str, Query(min_length=1, max_length=64)],
) -> UsernameAvailability:
    """Availability check for the sign-up form (usernames are public anyway)."""
    _consume(limiter, USERNAME_CHECK_PER_IP, client_ip(request, settings))
    candidate = username.strip()
    problem = await check_username(db, candidate)
    return UsernameAvailability(username=candidate, available=problem is None, reason=problem)


# --- Login -------------------------------------------------------------------
@router.post(
    "/login",
    response_model=SessionInfo,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Invalid email or password"},
        status.HTTP_403_FORBIDDEN: {"description": "Disabled account"},
    },
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: Limiter,
    session: OptionalSession,
) -> SessionInfo:
    """Sign in with email and password; sets the same session cookie as Google."""
    _no_store(response)
    _consume(limiter, LOGIN_PER_IP, client_ip(request, settings))

    try:
        email: str | None = normalize_email(payload.email)
    except InvalidEmailError:
        email = None
    # Failures are counted per address whether or not it exists.
    email_key = email or payload.email.strip().lower()[:320]
    _enforce(limiter, LOGIN_FAILURES_PER_EMAIL, email_key)

    try:
        user = await authenticate(db, settings, email=email, password=payload.password)
    except InvalidCredentialsError:
        limiter.hit(LOGIN_FAILURES_PER_EMAIL, email_key)
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, "invalid_credentials", "Invalid email or password."
        ) from None
    except AccountDisabledError:
        raise ApiError(
            status.HTTP_403_FORBIDDEN, "account_disabled", "This account is not active."
        ) from None
    limiter.reset(LOGIN_FAILURES_PER_EMAIL, email_key)

    return await _open_session(request, response, db, settings, user, session)


# --- Password recovery -------------------------------------------------------
@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED, response_model=Message)
async def forgot_password(
    payload: EmailRequest,
    request: Request,
    background: BackgroundTasks,
    db: DbSession,
    settings: AppSettings,
    limiter: Limiter,
    mailer: MailerDep,
) -> Message:
    _require_email_delivery(settings)
    _consume(limiter, EMAIL_SEND_PER_IP, client_ip(request, settings))
    messages = await request_password_reset(db, settings, email=payload.email)
    _queue(background, mailer, limiter, messages)
    return Message(detail=FORGOT_ACCEPTED)


@router.post(
    "/password/reset/check",
    response_model=Message,
    responses={status.HTTP_400_BAD_REQUEST: {"description": "Invalid, expired or used link"}},
)
async def check_reset_token(
    payload: TokenRequest, request: Request, db: DbSession, settings: AppSettings, limiter: Limiter
) -> Message:
    """Whether a reset link is still usable (does not use it up)."""
    _consume(limiter, TOKEN_SUBMIT_PER_IP, client_ip(request, settings))
    try:
        await reset_target(db, payload.token)
    except TokenError as exc:
        raise _token_error(exc) from None
    return Message(detail="This link is valid.")


@router.post(
    "/password/reset",
    response_model=Message,
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Invalid, expired or used link"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Password rejected"},
    },
)
async def complete_password_reset(
    payload: ResetPasswordRequest,
    request: Request,
    db: DbSession,
    settings: AppSettings,
    limiter: Limiter,
) -> Message:
    """Set a new password. Signs the account out everywhere; the user then logs in."""
    _consume(limiter, TOKEN_SUBMIT_PER_IP, client_ip(request, settings))
    try:
        identity, user = await reset_target(db, payload.token)
    except TokenError as exc:
        raise _token_error(exc) from None
    # Checked before the token is used, so a rejected password doesn't burn the link.
    problems = password_problems(
        payload.password,
        min_length=settings.password_min_length,
        email=identity.email,
        username=user.username,
    )
    if problems:
        raise _field_error("password", problems)
    try:
        await reset_password(db, settings, token=payload.token, password=payload.password)
    except TokenError as exc:
        await db.rollback()
        raise _token_error(exc) from None
    return Message(detail="Your password has been changed. Sign in with your new password.")
