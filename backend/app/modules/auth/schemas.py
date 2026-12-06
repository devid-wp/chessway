"""Pydantic request/response schemas for the auth module."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.core.mail import EMAIL_MAX_LENGTH, normalize_email
from app.core.passwords import PASSWORD_MAX_LENGTH
from app.modules.users.schemas import UserRead, validated_username

# Generous input caps (the policy itself is checked against settings).
PASSWORD_INPUT_MAX = PASSWORD_MAX_LENGTH * 4
TOKEN_INPUT_MAX = 256


class SessionInfo(BaseModel):
    user: UserRead
    # Echo this in the X-CSRF-Token header on every state-changing request.
    csrf_token: str
    expires_at: datetime


class ProvidersInfo(BaseModel):
    google: bool
    # Email + password sign-in is always available.
    password: bool = True
    # Whether the server can send email (password recovery).
    email_delivery: bool
    password_min_length: int


class Message(BaseModel):
    detail: str


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=PASSWORD_INPUT_MAX)


class RegisterRequest(_Strict):
    email: str = Field(max_length=EMAIL_MAX_LENGTH + 64)
    username: str = Field(max_length=64)
    password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)
    password_confirm: str = Field(max_length=PASSWORD_INPUT_MAX)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("username")
    @classmethod
    def _username(cls, value: str) -> str:
        return validated_username(value)

    @field_validator("password_confirm")
    @classmethod
    def _passwords_match(cls, value: str, info: ValidationInfo) -> str:
        # Reported on `password_confirm` so the form can show it inline.
        if "password" in info.data and value != info.data["password"]:
            raise ValueError("Passwords don't match")
        return value


class LoginRequest(_Strict):
    # Not validated as an address: malformed input gets the same generic
    # "invalid email or password" answer as an unknown address.
    email: str = Field(max_length=EMAIL_MAX_LENGTH + 64)
    password: str = Field(max_length=PASSWORD_INPUT_MAX)


class EmailRequest(_Strict):
    email: str = Field(max_length=EMAIL_MAX_LENGTH + 64)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)


class TokenRequest(_Strict):
    token: str = Field(min_length=1, max_length=TOKEN_INPUT_MAX)


class ResetPasswordRequest(_Strict):
    token: str = Field(min_length=1, max_length=TOKEN_INPUT_MAX)
    password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)
    password_confirm: str = Field(max_length=PASSWORD_INPUT_MAX)

    @field_validator("password_confirm")
    @classmethod
    def _passwords_match(cls, value: str, info: ValidationInfo) -> str:
        # Reported on `password_confirm` so the form can show it inline.
        if "password" in info.data and value != info.data["password"]:
            raise ValueError("Passwords don't match")
        return value
