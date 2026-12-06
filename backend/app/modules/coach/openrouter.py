"""OpenRouter chat-completions client (backend only).

The API key is read from settings here and nowhere else; it is never logged,
echoed or included in an error. Upstream failures are mapped to `ApiError`s
with generic messages (upstream bodies are not forwarded to the browser).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

import httpx
from fastapi import Depends

from app.core.config import Settings, get_settings
from app.core.errors import ApiError

logger = logging.getLogger(__name__)

ChatMessage = dict[str, str]


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    model: str


class CoachModel(Protocol):
    @property
    def configured(self) -> bool: ...

    async def complete(self, messages: list[ChatMessage]) -> Completion:
        """Run one chat completion. Raises `ApiError` on any failure."""


def _unavailable() -> ApiError:
    return ApiError(
        503,
        "coach_unavailable",
        "The AI coach isn't available right now. Your game and Stockfish analysis are "
        "unaffected; try again later.",
    )


class OpenRouterClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport

    @property
    def configured(self) -> bool:
        key = self._settings.openrouter_api_key
        return key is not None and bool(key.get_secret_value().strip())

    async def complete(self, messages: list[ChatMessage]) -> Completion:
        settings = self._settings
        if not self.configured or settings.openrouter_api_key is None:
            raise ApiError(
                503,
                "coach_not_configured",
                "The AI coach isn't set up on this server (no OpenRouter API key).",
            )
        payload: dict[str, Any] = {
            "model": settings.openrouter_model,
            "messages": messages,
            "max_tokens": settings.openrouter_max_tokens,
            "temperature": 0.3,
        }
        headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "X-Title": "Chessway",
        }
        try:
            async with httpx.AsyncClient(
                base_url=settings.openrouter_base_url.rstrip("/"),
                timeout=settings.openrouter_timeout_seconds,
                transport=self._transport,
            ) as http:
                response = await http.post("/chat/completions", json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            logger.warning("OpenRouter request timed out (%s)", type(exc).__name__)
            raise ApiError(
                504, "coach_timeout", "The coach took too long to answer. Please try again."
            ) from None
        except httpx.HTTPError as exc:
            logger.warning("OpenRouter request failed (%s)", type(exc).__name__)
            raise ApiError(
                502, "coach_upstream_error", "The coach couldn't be reached. Please try again."
            ) from None
        return self._parse(response)

    def _parse(self, response: httpx.Response) -> Completion:
        status = response.status_code
        if status == 429:
            raise ApiError(
                429,
                "coach_rate_limited",
                "The coach provider is receiving too many requests. Try again in a minute.",
                headers={"Retry-After": "30"},
            )
        if status in (401, 402, 403):
            # Bad key, no credit, blocked: a server configuration problem, not the user's.
            logger.error("OpenRouter rejected the request with HTTP %s", status)
            raise _unavailable()
        if status >= 400:
            logger.warning("OpenRouter answered HTTP %s", status)
            raise ApiError(
                502, "coach_upstream_error", "The coach couldn't answer. Please try again."
            )
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or "error" in body:
            # OpenRouter can report a provider failure inside a 200 response.
            logger.warning("OpenRouter returned an error or malformed body")
            raise ApiError(
                502, "coach_upstream_error", "The coach couldn't answer. Please try again."
            )
        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if not isinstance(text, str) or not text.strip():
            logger.warning("OpenRouter returned an empty completion")
            raise ApiError(
                502, "coach_empty_response", "The coach returned an empty answer. Try again."
            )
        model = body.get("model")
        return Completion(text.strip(), model if isinstance(model, str) else "unknown")


def get_coach_model(settings: Annotated[Settings, Depends(get_settings)]) -> CoachModel:
    return OpenRouterClient(settings)
