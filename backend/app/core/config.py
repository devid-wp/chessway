"""Centralized application settings, loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # Reserved for the AI coach. All AI calls go through the backend.
    openrouter_api_key: SecretStr | None = None

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL using the psycopg 3 driver (works sync and async)."""
        return (
            f"postgresql+psycopg://{self.postgres_user}:"
            f"{self.postgres_password.get_secret_value()}@"
            f"{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
