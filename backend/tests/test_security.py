import pytest

from app.core.security import hash_token, new_token, safe_next_path


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "/dashboard"),
        ("", "/dashboard"),
        ("/play", "/play"),
        ("/settings?tab=profile#account", "/settings?tab=profile#account"),
        ("dashboard", "/dashboard"),
        ("https://evil.example", "/dashboard"),
        ("//evil.example", "/dashboard"),
        ("/\\evil.example", "/dashboard"),
        ("/\tevil", "/dashboard"),
        ("/api/v1/auth/logout", "/dashboard"),
        ("/api", "/dashboard"),
        ("/" + "a" * 600, "/dashboard"),
    ],
)
def test_safe_next_path(value: str | None, expected: str) -> None:
    assert safe_next_path(value) == expected


def test_tokens_are_random_and_hash_deterministically() -> None:
    a, b = new_token(), new_token()
    assert a != b and len(a) >= 43
    assert hash_token(a) == hash_token(a) != hash_token(b)
