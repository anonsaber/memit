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

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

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
    # HS256 JWT signed with stdlib HMAC: importing PyJWT pulls cryptography
    # (~21MB RSS) into every isolate, far too heavy for one HMAC.
    header = {"alg": "HS256", "typ": "JWT"}
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        for part in (header, payload)
    )
    signature = hmac.new(
        secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{signing_input}.{_b64url(signature)}"


def verify_email_token(
    secret: str, token: str, expected_purpose: EmailTokenPurpose
) -> dict[str, Any]:
    """Verify signature, expiry, and purpose; returns the payload or raises ValueError."""
    if not secret:
        raise ValueError("An email token secret is required to verify email tokens.")
    if not token:
        raise ValueError("This link is invalid.")
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("This link is invalid.")
    signing_input = f"{parts[0]}.{parts[1]}"
    expected_signature = hmac.new(
        secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        actual_signature = _b64url_decode(parts[2])
        header = json.loads(_b64url_decode(parts[0]))
        payload = json.loads(_b64url_decode(parts[1]))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("This link is invalid.") from exc
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise ValueError("This link is invalid.")
    if not hmac.compare_digest(actual_signature, expected_signature):
        raise ValueError("This link is invalid.")
    if not isinstance(payload, dict) or not all(
        key in payload for key in ("exp", "email", "purpose")
    ):
        raise ValueError("This link is invalid.")
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        raise ValueError("This link is invalid.")
    if datetime.now(UTC).timestamp() >= float(exp):
        raise ValueError("This link has expired. Request a new one.")
    if payload.get("purpose") != expected_purpose:
        raise ValueError("This link is invalid.")
    email = payload.get("email")
    if not isinstance(email, str) or "@" not in email:
        raise ValueError("This link is invalid.")
    return dict(payload)


def _b64url(data: bytes) -> str:
    """Base64url-encode without padding (JWT segment encoding)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    """Decode an unpadded base64url JWT segment, rejecting invalid input."""
    if not segment or any(ch not in _B64URL_ALPHABET for ch in segment):
        raise ValueError("invalid base64url segment")
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


_B64URL_ALPHABET = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
)
