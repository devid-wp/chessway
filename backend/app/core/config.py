"""Centralized application settings, loaded from environment variables."""

import secrets
from functools import cached_property, lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_KEY_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Chessway API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Browser origins allowed to call the API directly (the frontend normally
    # goes through the Next.js proxy, so this matters mostly for tooling).
    cors_origins: list[str] = ["http://localhost:3000"]

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "chessway"
    postgres_user: str = "chessway"
    postgres_password: SecretStr = SecretStr("chessway")
    # Development "play mode": a local SQLite file instead of PostgreSQL
    # (`make play`). Not a PostgreSQL substitute for testing; refused in production.
    sqlite_path: str | None = None

    # --- Authentication -----------------------------------------------------
    # Public origin of the web app (the Next.js server). The OAuth callback and
    # post-login redirects are built from it, and it is an allowed CSRF origin.
    public_app_url: str = "http://localhost:3000"
    # Signs short-lived OAuth flow cookies. Required in production; in
    # development a random per-process key is used when it is unset.
    secret_key: SecretStr | None = None
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Session lifetime: expires after `idle` days without use, and never lives
    # longer than `absolute` days after sign-in.
    session_idle_days: int = 14
    session_absolute_days: int = 30
    # None = derive from environment (Secure cookies everywhere except dev/test).
    cookie_secure: bool | None = None
    # Peers whose X-Forwarded-For header is trusted to carry the client IP (used
    # for per-IP rate limits only). Empty by default: the Next.js /api rewrite
    # forwards a client-supplied X-Forwarded-For unchanged and adds none itself,
    # so trusting it would let clients pick their own IP. Set it to the Next.js
    # server's address (e.g. ["127.0.0.1","::1"]) ONLY when an edge proxy in
    # front (nginx, Caddy, ...) appends the real client address to the header.
    trusted_proxies: list[str] = []
    # SQLAlchemy connection pool per backend process (keep small on a laptop).
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # --- Email & password accounts ------------------------------------------
    # Argon2id cost (RFC 9106 "second recommended" profile by default:
    # t=3, m=64 MiB, p=4). Existing hashes are upgraded on the next login.
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536
    argon2_parallelism: int = 4
    password_min_length: int = 10
    password_reset_ttl_minutes: int = 30

    # --- Outgoing email -----------------------------------------------------
    # smtp:    deliver through SMTP_* (required in production).
    # outbox:  development only; write each message as a .eml file into
    #          MAIL_OUTBOX_DIR (mode 0600) instead of sending it.
    # disabled: no email; sign-up, resend and recovery answer 503.
    # Unset = outbox in development/test, disabled in production.
    mail_backend: Literal["smtp", "outbox", "disabled"] | None = None
    mail_from: str = "Chessway <no-reply@localhost>"
    mail_outbox_dir: str = ".mail-outbox"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # starttls (port 587), ssl (implicit TLS, port 465) or none (local relay only).
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_timeout_seconds: float = 10.0

    # --- AI coach (OpenRouter). All AI calls go through the backend; the key never
    # leaves it. Unset key = the coach answers 503 and says so, nothing is faked.
    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    # Any OpenRouter model id. Choose a strong reasoning model: the coach explains
    # chess, so a weak model will paraphrase the engine badly.
    openrouter_model: str = "anthropic/claude-sonnet-4.5"
    openrouter_timeout_seconds: float = 60.0
    openrouter_max_tokens: int = 1200
    # Model requests in flight at once, across all users of this process.
    coach_max_concurrent: int = 2
    # Earlier messages of a conversation sent along with a question.
    coach_history_messages: int = 12
    coach_max_message_chars: int = 1500
    coach_max_messages_per_session: int = 200

    # --- Chess.com Published-Data API (read-only, public data) ---------------
    chesscom_api_base: str = "https://api.chess.com/pub"
    # Chess.com asks API clients to identify themselves. Add a contact address
    # for your deployment (e.g. "Chessway/0.1 (+https://example.org; ops@example.org)").
    chesscom_user_agent: str = (
        "Chessway/0.1 (independent chess analysis app; not affiliated with Chess.com)"
    )
    # Requests are strictly serial; this is the minimum gap between two of them.
    chesscom_request_interval_seconds: float = 0.3
    chesscom_timeout_seconds: float = 20.0
    chesscom_max_retries: int = 4
    # Minimum time between two manual synchronizations of one account.
    chesscom_sync_cooldown_seconds: int = 60
    # A running import that hasn't reported progress for this long is treated
    # as interrupted (process crash/restart) and may be resumed.
    chesscom_stale_import_seconds: int = 180
    # Resume interrupted imports when the backend starts.
    chesscom_resume_on_startup: bool = True

    # --- Stockfish (server-side engine analysis) -----------------------------
    # Path to the UCI binary. Unset = look up `stockfish` on PATH.
    stockfish_path: str | None = None
    analysis_default_depth: int = 16
    analysis_min_depth: int = 8
    analysis_max_depth: int = 24
    analysis_threads: int = 1
    analysis_hash_mb: int = 64
    # Games analysed at the same time (each one runs its own engine process).
    analysis_max_concurrent: int = 1
    # Depth of the objective evaluation of every move in a game played in Chessway.
    play_analysis_depth: int = 12

    @model_validator(mode="after")
    def _check_production_secrets(self) -> Self:
        if self.mail_backend is None:
            self.mail_backend = "disabled" if self.environment == "production" else "outbox"
        if self.environment == "production":
            key = self.secret_key.get_secret_value() if self.secret_key else ""
            if len(key) < MIN_SECRET_KEY_LENGTH:
                raise ValueError(
                    f"SECRET_KEY must be set to at least {MIN_SECRET_KEY_LENGTH} characters "
                    "in production"
                )
            if not self.public_app_url.startswith("https://"):
                raise ValueError("PUBLIC_APP_URL must use https:// in production")
            if self.sqlite_path:
                raise ValueError("SQLITE_PATH is for local development only")
            if self.mail_backend == "outbox":
                raise ValueError("MAIL_BACKEND=outbox is for development only; use smtp")
            if self.mail_backend == "smtp" and self.smtp_security == "none":
                raise ValueError("SMTP_SECURITY=none is not allowed in production")
        if self.mail_backend == "smtp" and not self.smtp_host:
            raise ValueError("MAIL_BACKEND=smtp requires SMTP_HOST")
        if self.password_min_length < 8:
            raise ValueError("PASSWORD_MIN_LENGTH must be at least 8")
        # OWASP minimum for Argon2id is m=19 MiB (tests use cheaper parameters).
        if self.environment != "test" and (
            self.argon2_memory_kib < 19456 or self.argon2_time_cost < 1
        ):
            raise ValueError("Argon2 parameters are below the OWASP minimum")
        if self.session_idle_days < 1 or self.session_absolute_days < self.session_idle_days:
            raise ValueError("Require 1 <= SESSION_IDLE_DAYS <= SESSION_ABSOLUTE_DAYS")
        if not (
            1 <= self.analysis_min_depth <= self.analysis_default_depth <= self.analysis_max_depth
        ):
            raise ValueError(
                "Require 1 <= ANALYSIS_MIN_DEPTH <= ANALYSIS_DEFAULT_DEPTH <= ANALYSIS_MAX_DEPTH"
            )
        if self.chesscom_request_interval_seconds < 0:
            raise ValueError("CHESSCOM_REQUEST_INTERVAL_SECONDS must not be negative")
        return self

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL using the psycopg 3 driver (works sync and async)."""
        if self.sqlite_path:
            return f"sqlite+aiosqlite:///{self.sqlite_path}"
        return (
            f"postgresql+psycopg://{self.postgres_user}:"
            f"{self.postgres_password.get_secret_value()}@"
            f"{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def google_oauth_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment == "production"

    @property
    def public_app_origin(self) -> str:
        return self.public_app_url.rstrip("/")

    @property
    def google_redirect_uri(self) -> str:
        """Callback URL registered in Google Cloud. Served through the web app's
        /api proxy so cookies are first-party to the frontend origin."""
        return f"{self.public_app_origin}{self.api_v1_prefix}/auth/google/callback"

    @property
    def trusted_origins(self) -> frozenset[str]:
        """Origins allowed to make state-changing, cookie-authenticated requests."""
        return frozenset({self.public_app_origin, *(o.rstrip("/") for o in self.cors_origins)})

    @cached_property
    def signing_key(self) -> str:
        if self.secret_key is not None:
            return self.secret_key.get_secret_value()
        # Development/test only (production is rejected by the validator above).
        return secrets.token_urlsafe(48)


@lru_cache
def get_settings() -> Settings:
    return Settings()
