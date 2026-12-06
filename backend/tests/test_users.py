"""Profile reads/updates and username rules."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import User
from app.modules.users.service import suggest_username, username_format_problem
from tests.conftest import FakeGoogle, csrf_headers, sign_in

pytestmark = pytest.mark.anyio


async def _signed_in(
    api: httpx.AsyncClient, fake_google: FakeGoogle, **claims: Any
) -> dict[str, str]:
    await sign_in(api, fake_google, **claims)
    return await csrf_headers(api)


async def test_read_own_profile(api: httpx.AsyncClient, fake_google: FakeGoogle) -> None:
    await sign_in(api, fake_google)
    response = await api.get("/api/v1/users/me")
    body = response.json()
    assert response.status_code == 200
    assert body["username"] == "Ada"
    assert body["identities"] == [
        {
            "provider": "google",
            "email": "player@example.com",
            "email_verified": True,
            "created_at": body["identities"][0]["created_at"],
            "last_login_at": body["identities"][0]["last_login_at"],
        }
    ]
    assert [r["pool"] for r in body["ratings"]] == ["bullet", "blitz", "rapid", "classical"]


async def test_update_display_name_and_username(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    headers = await _signed_in(api, fake_google)

    response = await api.patch(
        "/api/v1/users/me",
        json={"username": "Ada_Lovelace", "display_name": "  Ada   Lovelace "},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "Ada_Lovelace"
    assert body["display_name"] == "Ada Lovelace"
    assert body["onboarded"] is True
    db.expire_all()
    stored = (await db.scalars(select(User))).one()
    assert (stored.username, stored.display_name) == ("Ada_Lovelace", "Ada Lovelace")
    assert stored.onboarded_at is not None


async def test_display_name_only_update_does_not_complete_onboarding(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    headers = await _signed_in(api, fake_google)
    response = await api.patch("/api/v1/users/me", json={"display_name": "Ada"}, headers=headers)
    assert response.json()["onboarded"] is False


async def test_usernames_are_unique_case_insensitively(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    headers = await _signed_in(api, fake_google, sub="one")
    assert (
        await api.patch("/api/v1/users/me", json={"username": "Magnus"}, headers=headers)
    ).status_code == 200
    api.cookies.clear()
    headers = await _signed_in(api, fake_google, sub="two", given_name="Bob", name="Bob")

    response = await api.patch("/api/v1/users/me", json={"username": "MAGNUS"}, headers=headers)

    assert response.status_code == 409
    availability = await api.get(
        "/api/v1/users/username-availability", params={"username": "magnus"}
    )
    assert availability.json() == {"username": "magnus", "available": False, "reason": "taken"}


async def test_keeping_own_username_with_new_casing_is_allowed(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    headers = await _signed_in(api, fake_google)
    response = await api.patch("/api/v1/users/me", json={"username": "ADA"}, headers=headers)
    assert response.status_code == 200
    availability = await api.get("/api/v1/users/username-availability", params={"username": "ada"})
    assert availability.json()["available"] is True


@pytest.mark.parametrize(
    ("username", "reason"),
    [("ab", "invalid"), ("1abc", "invalid"), ("has space", "invalid"), ("a" * 21, "invalid"),
     ("ädam", "invalid"), ("admin", "reserved"), ("Chessway", "reserved")],
)  # fmt: skip
async def test_invalid_usernames(
    api: httpx.AsyncClient, fake_google: FakeGoogle, username: str, reason: str
) -> None:
    headers = await _signed_in(api, fake_google)
    patch = await api.patch("/api/v1/users/me", json={"username": username}, headers=headers)
    assert patch.status_code == 422
    availability = await api.get(
        "/api/v1/users/username-availability", params={"username": username}
    )
    assert availability.json()["reason"] == reason


@pytest.mark.parametrize("display_name", ["", "   ", "x" * 51, "bad\u0000name", "rtl‮override"])
async def test_invalid_display_names(
    api: httpx.AsyncClient, fake_google: FakeGoogle, display_name: str
) -> None:
    headers = await _signed_in(api, fake_google)
    response = await api.patch(
        "/api/v1/users/me", json={"display_name": display_name}, headers=headers
    )
    assert response.status_code == 422


async def test_arbitrary_avatar_urls_and_unknown_fields_are_rejected(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    headers = await _signed_in(api, fake_google)
    for payload in (
        {"avatar_url": "https://evil.example/a.png"},
        {"avatar": "https://evil.example/a.png"},
        {"status": "active"},
        {"email": "new@example.com"},
    ):
        response = await api.patch("/api/v1/users/me", json=payload, headers=headers)
        assert response.status_code == 422, payload


async def test_avatar_can_be_removed_and_restored(
    api: httpx.AsyncClient, fake_google: FakeGoogle
) -> None:
    headers = await _signed_in(api, fake_google)
    removed = await api.patch("/api/v1/users/me", json={"avatar": "none"}, headers=headers)
    assert removed.json()["avatar_url"] is None
    restored = await api.patch("/api/v1/users/me", json={"avatar": "provider"}, headers=headers)
    assert restored.json()["avatar_url"] == "https://lh3.googleusercontent.com/a/avatar"


async def test_generated_usernames_avoid_collisions(
    api: httpx.AsyncClient, fake_google: FakeGoogle, db: AsyncSession
) -> None:
    # Same name and email stem for both: the second needs a numeric suffix.
    await sign_in(api, fake_google, sub="a", given_name="Ada", name="Ada", email="ada@x.example")
    await sign_in(api, fake_google, sub="b", given_name="Ada", name="Ada", email="ada@y.example")
    names = sorted((await db.scalars(select(User.username))).all())
    assert names[0] == "Ada"
    assert names[1].startswith("Ada") and len(names[1]) == 7
    assert username_format_problem(names[1]) is None


async def test_suggest_username_falls_back_for_unusable_names(db: AsyncSession) -> None:
    name = await suggest_username(db, "李", None, "12")
    assert name.startswith("player")
    assert username_format_problem(name) is None
