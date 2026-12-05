"""Stateless signed email tokens for password reset and email verification.

Tokens are HS256 JWTs signed with the MEMIT_EMAIL_TOKEN_SECRET Worker
secret. The payload is flat: recipient email, purpose, expiry, and a
SHA-256 commitment to the account's current password hash. The commitment
makes a password-reset token die automatically when the password changes
(setting a new password changes the stored hash, so the marker no longer
matches). Verification tokens carry the same marker so a token issued
before a password change cannot be replayed after one.

No token state is stored in D1: verification is signature + expiry +
purpose + (for resets) the live password-hash marker.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt

EmailTokenPurpose = Literal["password-reset", "email-verification"]

TOKEN_PURPOSE_RESET: EmailTokenPurpose = "password-reset"
TOKEN_PURPOSE_VERIFY: EmailTokenPurpose = "email-verification"
RESET_TOKEN_TTL_HOURS = 1
VERIFY_TOKEN_TTL_HOURS = 24


def password_hash_marker(password_hash: str | None) -> str:
    """SHA-256 commitment to the current password hash (empty for passwordless accounts)."""
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()


def issue_email_token(
    secret: str,
    email: str,
    purpose: EmailTokenPurpose,
    password_hash: str | None = None,
    ttl_hours: int | None = None,
) -> str:
    """Sign a stateless email token (HS256) for the given email and purpose."""
    if not secret:
        raise ValueError("An email token secret is required to issue email tokens.")
    if not email or "@" not in email:
        raise ValueError("A valid recipient email is required to issue email tokens.")
    if ttl_hours is None:
        ttl_hours = RESET_TOKEN_TTL_HOURS if purpose == TOKEN_PURPOSE_RESET else VERIFY_TOKEN_TTL_HOURS
    now = datetime.now(UTC)
    payload = {
        "email": email,
        "purpose": purpose,
        "pwd": password_hash_marker(password_hash),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=ttl_hours)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def verify_email_token(
    secret: str, token: str, expected_purpose: EmailTokenPurpose
) -> dict[str, Any]:
    """Verify signature, expiry, and purpose; returns the payload or raises ValueError."""
    if not secret:
        raise ValueError("An email token secret is required to verify email tokens.")
    if not token:
        raise ValueError("This link is invalid.")
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "email", "purpose"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("This link has expired. Request a new one.") from exc
    except jwt.InvalidTokenError as exc:
        raise ValueError("This link is invalid.") from exc
    if payload.get("purpose") != expected_purpose:
        raise ValueError("This link is invalid.")
    email = payload.get("email")
    if not isinstance(email, str) or "@" not in email:
        raise ValueError("This link is invalid.")
    return dict(payload)
