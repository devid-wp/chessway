"""Google OpenID Connect: authorization URL, code exchange and ID-token checks.

Built on Authlib's OAuth 2.0 helpers (grant URI, PKCE) and joserfc (Authlib's
JOSE library) for JWT verification. Only the verified identity claims leave
this module; Google access/refresh tokens are discarded immediately.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from authlib.oauth2.rfc6749.parameters import prepare_grant_uri
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from joserfc.jws import extract_compact

AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
SCOPES = "openid email profile"
JWKS_TTL_SECONDS = 3600
CLOCK_LEEWAY_SECONDS = 60
HTTP_TIMEOUT_SECONDS = 10.0


class OAuthError(Exception):
    """A failed sign-in. `code` is a stable, non-sensitive reason for the UI."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True, slots=True)
class GoogleProfile:
    subject: str
    email: str | None
    email_verified: bool
    name: str | None
    given_name: str | None
    picture: str | None


def is_safe_avatar_url(url: str | None) -> bool:
    """Accept only HTTPS images served by Google's user-content CDN."""
    if not url or len(url) > 2048:
        return False
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (
        host == "googleusercontent.com" or host.endswith(".googleusercontent.com")
    )


class GoogleOIDCClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.client_id = client_id
        self._client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._transport = transport
        self._clock = clock
        self._keys: KeySet | None = None
        self._keys_fetched_at = 0.0

    def authorization_url(self, *, state: str, nonce: str, code_verifier: str) -> str:
        url: str = prepare_grant_uri(
            AUTHORIZATION_ENDPOINT,
            self.client_id,
            "code",
            redirect_uri=self.redirect_uri,
            scope=SCOPES,
            state=state,
            nonce=nonce,
            code_challenge=create_s256_code_challenge(code_verifier),
            code_challenge_method="S256",
            prompt="select_account",
        )
        return url

    async def authenticate(self, *, code: str, code_verifier: str, nonce: str) -> GoogleProfile:
        id_token = await self._exchange_code(code, code_verifier)
        return await self._verify_id_token(id_token, nonce)

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self._transport, timeout=HTTP_TIMEOUT_SECONDS)

    async def _exchange_code(self, code: str, code_verifier: str) -> str:
        try:
            async with self._http() as http:
                response = await http.post(
                    TOKEN_ENDPOINT,
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": self.redirect_uri,
                        "client_id": self.client_id,
                        "client_secret": self._client_secret,
                        "code_verifier": code_verifier,
                    },
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise OAuthError("provider_unreachable", type(exc).__name__) from exc
        if response.status_code != httpx.codes.OK:
            raise OAuthError("token_exchange_failed", f"HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise OAuthError("token_exchange_failed", "non-JSON response") from exc
        id_token = payload.get("id_token") if isinstance(payload, dict) else None
        if not isinstance(id_token, str) or not id_token:
            raise OAuthError("token_exchange_failed", "no id_token")
        # The access token is intentionally dropped: Chessway never calls
        # Google APIs on the user's behalf.
        return id_token

    async def _key_set(self, *, refresh: bool = False) -> KeySet:
        stale = self._clock() - self._keys_fetched_at > JWKS_TTL_SECONDS
        if self._keys is None or stale or refresh:
            try:
                async with self._http() as http:
                    response = await http.get(JWKS_URI)
                response.raise_for_status()
                self._keys = KeySet.import_key_set(response.json())
            except (httpx.HTTPError, ValueError, JoseError) as exc:
                raise OAuthError("provider_unreachable", "JWKS fetch failed") from exc
            self._keys_fetched_at = self._clock()
        return self._keys

    async def _verify_id_token(self, id_token: str, nonce: str) -> GoogleProfile:
        try:
            header = extract_compact(id_token.encode()).headers()
        except (JoseError, ValueError) as exc:
            raise OAuthError("invalid_id_token", "malformed") from exc
        kid = header.get("kid")
        keys = await self._key_set()
        if kid is not None and not any(k.kid == kid for k in keys.keys):
            # Google rotated its keys since our last fetch.
            keys = await self._key_set(refresh=True)

        try:
            token = jwt.decode(id_token, keys, algorithms=["RS256"])
            registry = jwt.JWTClaimsRegistry(
                now=int(self._clock()),
                leeway=CLOCK_LEEWAY_SECONDS,
                iss={"essential": True, "values": list(ISSUERS)},
                aud={"essential": True, "value": self.client_id},
                sub={"essential": True},
                exp={"essential": True},
                iat={"essential": True},
                nonce={"essential": True, "value": nonce},
            )
            registry.validate(token.claims)
        except (JoseError, ValueError) as exc:
            raise OAuthError("invalid_id_token", type(exc).__name__) from exc

        claims = token.claims
        azp = claims.get("azp")
        if azp is not None and azp != self.client_id:
            raise OAuthError("invalid_id_token", "azp mismatch")
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise OAuthError("invalid_id_token", "bad sub")

        email = claims.get("email")
        verified = claims.get("email_verified")
        picture = claims.get("picture")
        return GoogleProfile(
            subject=subject,
            email=email if isinstance(email, str) and len(email) <= 320 else None,
            email_verified=verified is True or verified == "true",
            name=_short_str(claims.get("name")),
            given_name=_short_str(claims.get("given_name")),
            picture=picture if isinstance(picture, str) and is_safe_avatar_url(picture) else None,
        )


def _short_str(value: object, limit: int = 100) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:limit] or None
