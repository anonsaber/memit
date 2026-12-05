"""Tests for stateless signed email tokens (src/wiki/email_tokens.py)."""

from __future__ import annotations

import pytest

from wiki.email_tokens import (
    TOKEN_PURPOSE_RESET,
    TOKEN_PURPOSE_VERIFY,
    issue_email_token,
    password_hash_marker,
    verify_email_token,
)

_SECRET = "test-email-token-secret-at-least-32-bytes-long"
_OTHER_SECRET = "a-different-test-secret-also-32-bytes-long"
_EMAIL = "user@example.com"
_HASH = "pbkdf2_sha256$50000$c2FsdA$ZGlnZXN0"


def test_password_hash_marker_is_stable_and_changes_with_hash() -> None:
    """Same hash gives the same marker; a different hash (or none) gives another."""
    assert password_hash_marker(_HASH) == password_hash_marker(_HASH)
    assert password_hash_marker(_HASH) != password_hash_marker("pbkdf2_sha256$50000$other$hash")
    assert password_hash_marker(None) == password_hash_marker("")
    assert password_hash_marker(None) != password_hash_marker(_HASH)


def test_issue_and_verify_round_trip_for_both_purposes() -> None:
    """Issued tokens verify with the right purpose and carry email + marker."""
    reset = issue_email_token(_SECRET, _EMAIL, TOKEN_PURPOSE_RESET, _HASH)
    payload = verify_email_token(_SECRET, reset, TOKEN_PURPOSE_RESET)
    assert payload["email"] == _EMAIL
    assert payload["purpose"] == TOKEN_PURPOSE_RESET
    assert payload["pwd"] == password_hash_marker(_HASH)

    verify = issue_email_token(_SECRET, _EMAIL, TOKEN_PURPOSE_VERIFY, _HASH)
    payload = verify_email_token(_SECRET, verify, TOKEN_PURPOSE_VERIFY)
    assert payload["purpose"] == TOKEN_PURPOSE_VERIFY


def test_token_with_wrong_purpose_is_rejected() -> None:
    """A verification token cannot be used as a reset token (or vice versa)."""
    token = issue_email_token(_SECRET, _EMAIL, TOKEN_PURPOSE_VERIFY, _HASH)
    with pytest.raises(ValueError, match="invalid"):
        verify_email_token(_SECRET, token, TOKEN_PURPOSE_RESET)


def test_expired_token_is_rejected() -> None:
    """A token whose exp is already past is rejected as expired."""
    token = issue_email_token(_SECRET, _EMAIL, TOKEN_PURPOSE_RESET, _HASH, ttl_hours=-1)
    with pytest.raises(ValueError, match="expired"):
        verify_email_token(_SECRET, token, TOKEN_PURPOSE_RESET)


def test_tampered_token_is_rejected() -> None:
    """Flipping one payload character breaks the signature."""
    token = issue_email_token(_SECRET, _EMAIL, TOKEN_PURPOSE_RESET, _HASH)
    head, payload, signature = token.split(".")
    tampered_payload = ("A" if payload[0] != "A" else "B") + payload[1:]
    with pytest.raises(ValueError, match="invalid"):
        verify_email_token(_SECRET, f"{head}.{tampered_payload}.{signature}", TOKEN_PURPOSE_RESET)


def test_token_from_another_secret_is_rejected() -> None:
    """Tokens signed with a different secret do not verify."""
    token = issue_email_token(_OTHER_SECRET, _EMAIL, TOKEN_PURPOSE_RESET, _HASH)
    with pytest.raises(ValueError, match="invalid"):
        verify_email_token(_SECRET, token, TOKEN_PURPOSE_RESET)


def test_empty_secret_is_refused_on_issue_and_verify() -> None:
    """No secret means no tokens: issuing and verifying both fail loudly."""
    with pytest.raises(ValueError, match="secret is required"):
        issue_email_token("", _EMAIL, TOKEN_PURPOSE_RESET, _HASH)
    with pytest.raises(ValueError, match="secret is required"):
        verify_email_token("", "any.token.here", TOKEN_PURPOSE_RESET)


def test_empty_token_is_rejected() -> None:
    """An empty token string is invalid, not an exception."""
    with pytest.raises(ValueError, match="invalid"):
        verify_email_token(_SECRET, "", TOKEN_PURPOSE_RESET)
