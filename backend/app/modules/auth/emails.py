"""Transactional email content for email/password accounts.

Links put the token in the URL *fragment* (`#token=...`). Browsers never send
fragments to servers, so tokens stay out of proxy and access logs and out of
`Referer` headers. The page reads the fragment and POSTs it to the API.
"""

from __future__ import annotations

from datetime import timedelta

from app.core.config import Settings
from app.core.mail import OutgoingEmail

SIGNATURE = (
    "\n\n— Chessway\n\nYou received this email because this address was entered on Chessway.\n"
)


def _link(settings: Settings, path: str, token: str | None = None) -> str:
    base = f"{settings.public_app_origin}{path}"
    return f"{base}#token={token}" if token else base


def _duration(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes % (60 * 24) == 0:
        days = minutes // (60 * 24)
        return f"{days} day{'s' if days != 1 else ''}"
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} hour{'s' if hours != 1 else ''}"
    return f"{minutes} minutes"


def password_reset_email(
    settings: Settings, *, to: str, username: str, token: str, ttl: timedelta
) -> OutgoingEmail:
    return OutgoingEmail(
        to=to,
        subject="Reset your Chessway password",
        template="reset_password",
        text=(
            f"Hi {username},\n\n"
            "Someone (hopefully you) asked to reset the password for your Chessway account. "
            "Choose a new password here:\n\n"
            f"{_link(settings, '/reset-password', token)}\n\n"
            f"This link works once and expires in {_duration(ttl)}. Resetting signs you out "
            "on every device. If you didn't ask for this, ignore this email; your password "
            "stays the same." + SIGNATURE
        ),
    )


def google_account_exists_email(settings: Settings, *, to: str) -> OutgoingEmail:
    """The address belongs to a Google sign-in; accounts are never merged by email."""
    return OutgoingEmail(
        to=to,
        subject="Your Chessway account uses Google sign-in",
        template="google_account_exists",
        text=(
            "Someone tried to use this email address with a password on Chessway, but this "
            "address already belongs to an account that signs in with Google.\n\n"
            f"Sign in with Google: {_link(settings, '/login')}\n\n"
            "If this wasn't you, you can ignore this email. Nothing about your account "
            "has changed." + SIGNATURE
        ),
    )
