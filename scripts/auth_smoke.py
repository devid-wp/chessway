"""End-to-end smoke test of authentication against the RUNNING local stack.

Goes through the Next.js server (default http://localhost:3000), so it covers
what the in-process tests can't: the /api proxy, real cookies, the Origin
header, the backend's real outbox directory and PostgreSQL behind all of it.

Prerequisites: PostgreSQL running, `make backend` and `make frontend` started,
MAIL_BACKEND=outbox (the development default).

    backend/.venv/bin/python scripts/auth_smoke.py            # or: make smoke

It creates one throwaway account (smoke<hex>@example.com) in your development
database and prints the SQL to delete it afterwards. Nothing secret is printed:
tokens are read from the outbox and used, never shown.
"""

from __future__ import annotations

import argparse
import email
import email.policy
import re
import secrets
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
TOKEN_RE = re.compile(r"#token=([A-Za-z0-9_-]+)")
PASSWORD = "smoke test passphrase 1"
NEW_PASSWORD = "smoke test passphrase 2"


class SmokeFailure(Exception):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def wait_for_mail(outbox: Path, to: str, template: str, after: float) -> str:
    """Token from the newest `template` message to `to` written after `after`."""
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        for path in sorted(outbox.glob("*.eml"), reverse=True):
            if path.stat().st_mtime < after:
                break
            message: Any = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
            if message["To"] == to and message["X-Chessway-Template"] == template:
                mode = path.stat().st_mode & 0o777
                check(mode == 0o600, f"outbox file {path.name} has mode {oct(mode)}, want 0o600")
                match = TOKEN_RE.search(message.get_content())
                check(match is not None, f"no token link in {path.name}")
                assert match is not None
                return match.group(1)
        time.sleep(0.5)  # mail is written by a background task just after the response
    raise SmokeFailure(f"no {template} email to {to} appeared in {outbox} within 15 s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://localhost:3000", help="web app origin")
    parser.add_argument(
        "--outbox", default=str(ROOT / "backend" / ".mail-outbox"), help="MAIL_OUTBOX_DIR"
    )
    args = parser.parse_args()
    base = args.base.rstrip("/")
    api = f"{base}/api/v1"
    outbox = Path(args.outbox)
    origin = {"Origin": base}

    tag = secrets.token_hex(4)
    address = f"smoke{tag}@example.com"
    username = f"smoke{tag}"
    browser = httpx.Client(timeout=30, follow_redirects=False)
    other_device = httpx.Client(timeout=30, follow_redirects=False)

    def csrf(client: httpx.Client) -> dict[str, str]:
        me = client.get(f"{api}/auth/me")
        check(me.status_code == 200, f"/auth/me returned {me.status_code}")
        return {**origin, "X-CSRF-Token": me.json()["csrf_token"]}

    def login(client: httpx.Client, password: str) -> httpx.Response:
        return client.post(
            f"{api}/auth/login", json={"email": address, "password": password}, headers=origin
        )

    def step_providers() -> None:
        response = browser.get(f"{api}/auth/providers")
        check(response.status_code == 200, f"providers: HTTP {response.status_code} (backend up?)")
        info = response.json()
        check(info["email_delivery"], "MAIL_BACKEND is disabled; set MAIL_BACKEND=outbox")
        print(f"      google sign-in configured: {info['google']}")

    def step_protected_redirect() -> None:
        response = browser.get(f"{base}/dashboard")
        status = response.status_code
        check(status in (302, 307), f"/dashboard without cookie: HTTP {status}")
        check("/login" in response.headers.get("location", ""), "not redirected to /login")

    def step_register() -> None:
        response = browser.post(
            f"{api}/auth/register",
            json={
                "email": address,
                "username": username,
                "password": PASSWORD,
                "password_confirm": PASSWORD,
            },
            headers=origin,
        )
        check(response.status_code == 201, f"register: HTTP {response.status_code} {response.text}")
        check("cw_session=" in response.headers.get("set-cookie", ""), "register set no session")
        check(browser.get(f"{api}/auth/me").status_code == 200, "no access right after sign-up")
        page = browser.get(f"{base}/dashboard")
        check(page.status_code == 200, f"/dashboard after sign-up: HTTP {page.status_code}")
        state["registered"] = "1"
        logout = browser.post(f"{api}/auth/logout", headers=csrf(browser))
        check(logout.status_code == 204, f"logout: HTTP {logout.status_code}")

    def step_wrong_password() -> None:
        response = login(browser, "definitely not it")
        check(response.status_code == 401, f"wrong password: HTTP {response.status_code}")

    def step_login() -> None:
        response = login(browser, PASSWORD)
        check(response.status_code == 200, f"login: {response.status_code} {response.text}")
        cookie = response.headers.get("set-cookie", "")
        check("cw_session=" in cookie or "__Host-cw_session=" in cookie, "no session cookie")
        check("HttpOnly" in cookie and "SameSite=lax" in cookie, f"cookie flags: {cookie}")
        page = browser.get(f"{base}/dashboard")
        check(page.status_code == 200, f"/dashboard with session: HTTP {page.status_code}")

    def step_profile() -> None:
        response = browser.patch(
            f"{api}/users/me", json={"display_name": "Smoke Tester"}, headers=csrf(browser)
        )
        check(response.status_code == 200, f"profile update: {response.status_code}")
        no_csrf = browser.patch(f"{api}/users/me", json={"display_name": "X"}, headers=origin)
        check(no_csrf.status_code == 403, "profile update without CSRF token was accepted")

    def step_logout() -> None:
        response = browser.post(f"{api}/auth/logout", headers=csrf(browser))
        check(response.status_code == 204, f"logout: HTTP {response.status_code}")
        check(browser.get(f"{api}/auth/me").status_code == 401, "session still valid after logout")

    def step_persistence() -> None:
        check(login(browser, PASSWORD).status_code == 200, "login after logout failed")
        user = browser.get(f"{api}/auth/me").json()["user"]
        check(user["display_name"] == "Smoke Tester", "display name did not persist")
        check(len(user["ratings"]) == 4, "rating pools missing")

    def step_reset() -> None:
        check(login(other_device, PASSWORD).status_code == 200, "second device login failed")
        started = time.time() - 1
        response = browser.post(
            f"{api}/auth/password/forgot", json={"email": address}, headers=origin
        )
        check(response.status_code == 202, f"forgot: HTTP {response.status_code}")
        token = wait_for_mail(outbox, address, "reset_password", started)
        response = browser.post(
            f"{api}/auth/password/reset",
            json={"token": token, "password": NEW_PASSWORD, "password_confirm": NEW_PASSWORD},
            headers=origin,
        )
        check(response.status_code == 200, f"reset: {response.status_code} {response.text}")
        check(browser.get(f"{api}/auth/me").status_code == 401, "session survived reset")
        check(other_device.get(f"{api}/auth/me").status_code == 401, "2nd device survived reset")
        check(login(browser, PASSWORD).status_code == 401, "old password still works")
        check(login(browser, NEW_PASSWORD).status_code == 200, "new password rejected")

    def step_cross_origin() -> None:
        response = browser.post(
            f"{api}/auth/login",
            json={"email": address, "password": NEW_PASSWORD},
            headers={"Origin": "https://evil.example"},
        )
        check(response.status_code == 403, f"cross-origin login: HTTP {response.status_code}")

    state: dict[str, str] = {}
    steps: list[tuple[str, Callable[[], None]]] = [
        ("API reachable through the Next.js proxy", step_providers),
        ("Protected page redirects anonymous visitors", step_protected_redirect),
        ("Register signs in and /dashboard loads", step_register),
        ("Wrong password rejected", step_wrong_password),
        ("Login sets session cookie; /dashboard loads", step_login),
        ("Profile update needs CSRF token", step_profile),
        ("Logout revokes the session", step_logout),
        ("Profile persists across logout/login", step_persistence),
        ("Password reset revokes all sessions", step_reset),
        ("Cross-origin login refused", step_cross_origin),
    ]
    print(f"Chessway auth smoke test against {base} (account {address})")
    failed = False
    for name, step in steps:
        try:
            step()
        except (SmokeFailure, httpx.HTTPError, KeyError, ValueError) as exc:
            print(f"FAIL  {name}: {exc}")
            failed = True
            break
        print(f"PASS  {name}")

    if "registered" in state:  # an account was created
        cleanup = f"DELETE FROM users WHERE username = '{username}';"
        print(f'\nCleanup (optional):\n  psql -h localhost -U chessway chessway -c "{cleanup}"')
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
