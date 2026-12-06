"""Local password/token authentication and OIDC email-binding identity adapters.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import uuid
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime, timedelta

from wiki.auth.identity import (
    AsyncIdentityAdapter,
    IdentityAdapter,
    Principal,
    RequestAuthContext,
    parse_bearer_token,
)
from wiki.storage.user_store import (
    DuplicateEmailError,
    TokenKind,
    UserRecord,
    UserStore,
)

logger = logging.getLogger("memit.auth.users")

# Cloudflare Workers Free Tier caps HTTP CPU time at 10 ms (limiting pure-Python
# fallback PBKDF2 to 50,000 iterations), and Workers native WebCrypto
# deriveBits(PBKDF2) enforces a hard ceiling of 100,000 iterations
# (requesting 600,000 throws NotSupportedError at runtime; see docs/default-en/LIMITED.md).
PBKDF2_ITERATIONS = 50_000
WEBCRYPTO_PBKDF2_ITERATIONS = 100_000
TOKEN_LAST_USED_THROTTLE_SECONDS = 900
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(raw_email: str) -> str:
    """Validate and normalize an email address to lowercase."""
    cleaned = raw_email.strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise ValueError(f"Invalid email address: {raw_email!r}.")
    return cleaned


# Password policy: the minimum length is configurable through the PASSWORD_MIN_LENGTH
# Worker variable and must stay within 12-128; unset or out-of-range values fall back
# to the default. The 256 maximum is fixed.
DEFAULT_MIN_PASSWORD_LENGTH = 12
MIN_PASSWORD_LENGTH_FLOOR = 12
MIN_PASSWORD_LENGTH_CEILING = 128
MAX_PASSWORD_LENGTH = 256


def resolve_min_password_length(raw: object) -> int:
    """Resolve a configured minimum password length, accepting only 12-128."""
    try:
        value = int(str(raw).strip()) if raw is not None else DEFAULT_MIN_PASSWORD_LENGTH
    except (TypeError, ValueError):
        return DEFAULT_MIN_PASSWORD_LENGTH
    if MIN_PASSWORD_LENGTH_FLOOR <= value <= MIN_PASSWORD_LENGTH_CEILING:
        return value
    return DEFAULT_MIN_PASSWORD_LENGTH


def validate_password_strength(
    password: str, min_length: int = DEFAULT_MIN_PASSWORD_LENGTH
) -> None:
    """Enforce baseline password length without imposing brittle character-class rules."""
    resolved = resolve_min_password_length(min_length)
    if not isinstance(password, str) or len(password) < resolved or len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be between {resolved} and {MAX_PASSWORD_LENGTH} characters.")


def hash_password(password: str, min_length: int = DEFAULT_MIN_PASSWORD_LENGTH) -> str:
    """Hash a plaintext password using stdlib PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    validate_password_strength(password, min_length)
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_b64 = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_b64}${digest_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 hash in constant time."""
    if not stored_hash or not password:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        if iterations < 1 or iterations > 1_000_000:
            return False
        salt = base64.urlsafe_b64decode(parts[2].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[3].encode("ascii"))
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


async def _webcrypto_pbkdf2_sha256(password: str, salt: bytes, iterations: int) -> bytes | None:
    """Derive 32-byte PBKDF2-HMAC-SHA256 via native Workers WebCrypto when available."""
    try:
        import js
        from pyodide.ffi import to_js
    except ImportError:
        return None
    crypto_obj = getattr(js, "crypto", None)
    subtle = getattr(crypto_obj, "subtle", None) if crypto_obj is not None else None
    if subtle is None:
        return None
    key_material = await subtle.importKey(
        "raw",
        to_js(password.encode("utf-8")),
        to_js({"name": "PBKDF2"}, dict_converter=js.Object.fromEntries),
        False,
        to_js(["deriveBits"]),
    )
    bits = await subtle.deriveBits(
        to_js(
            {
                "name": "PBKDF2",
                "salt": to_js(salt),
                "iterations": iterations,
                "hash": "SHA-256",
            },
            dict_converter=js.Object.fromEntries,
        ),
        key_material,
        256,
    )
    return bytes(js.Uint8Array.new(bits).to_py())


async def hash_password_async(
    password: str, min_length: int = DEFAULT_MIN_PASSWORD_LENGTH
) -> str:
    """Hash a password using native WebCrypto PBKDF2 in Workers, else stdlib PBKDF2."""
    validate_password_strength(password, min_length)
    salt = os.urandom(16)
    digest = await _webcrypto_pbkdf2_sha256(password, salt, WEBCRYPTO_PBKDF2_ITERATIONS)
    iterations = WEBCRYPTO_PBKDF2_ITERATIONS
    if digest is None:
        iterations = PBKDF2_ITERATIONS
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_b64 = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${iterations}${salt_b64}${digest_b64}"


async def verify_password_async(password: str, stored_hash: str | None) -> bool:
    """Verify a password using native WebCrypto PBKDF2 in Workers, else stdlib PBKDF2."""
    if not stored_hash or not password:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        if iterations < 1 or iterations > 1_000_000:
            return False
        salt = base64.urlsafe_b64decode(parts[2].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[3].encode("ascii"))
    except (ValueError, TypeError):
        return False
    actual = await _webcrypto_pbkdf2_sha256(password, salt, iterations)
    if actual is None:
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a Bearer token for safe database lookup."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_bearer_token(kind: TokenKind) -> tuple[str, str, str]:
    """Generate (raw_token, token_prefix, token_hash) for an MCP or session token."""
    prefix_tag = "memit_mcp_" if kind == "mcp" else "memit_sess_"
    raw_token = f"{prefix_tag}{secrets.token_urlsafe(32)}"
    return raw_token, raw_token[:16], hash_token(raw_token)


def utc_now_iso() -> str:
    """Return current UTC ISO-8601 timestamp."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_future_iso(hours: int) -> str:
    """Return a future UTC ISO-8601 timestamp."""
    return (datetime.now(UTC) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_admin_principal(principal: Principal) -> bool:
    """Return True when the authenticated principal holds the platform 'admin' role."""
    return principal.authenticated and "admin" in principal.roles


def is_email_verified_principal(principal: Principal) -> bool:
    """Return True unless the principal explicitly carries email_verified=False.

    Static Bearer tokens and legacy synthetic principals omit email_verified in
    claims and continue to be treated as verified; database-backed user
    principals carry the exact boolean from users.email_verified.
    """
    return principal.claims.get("email_verified") is not False


def unverified_email_message(principal: Principal, action: str) -> str:
    """Return an actionable message prompting the user to verify their email."""
    raw_email = principal.claims.get("email")
    target = f" ({raw_email})" if isinstance(raw_email, str) and raw_email else ""
    return (
        f"Email verification is required before {action}. "
        f"Please verify your email address{target} by opening the verification link sent to your inbox "
        "(or request a new verification email via /api/v1/auth/register)."
    )


def principal_from_user(
    user: UserRecord,
    provider: str,
    extra_claims: dict[str, object] | None = None,
) -> Principal:
    """Build a Principal from a unified UserRecord."""
    claims: dict[str, object] = {
        **(extra_claims or {}),
        "email": user.email,
        "display_name": user.display_name,
        "is_admin": "admin" in user.roles,
        "email_verified": user.email_verified,
    }
    return Principal(
        actor_id=user.user_id,
        authenticated=True,
        roles=user.roles,
        provider=provider,
        claims=claims,
    )


def _should_touch_last_used(last_used_at: str | None, now: datetime) -> bool:
    """Throttle last_used_at writes to at most once per TOKEN_LAST_USED_THROTTLE_SECONDS."""
    if not last_used_at:
        return True
    try:
        raw = last_used_at[:-1] + "+00:00" if last_used_at.endswith("Z") else last_used_at
        prev = datetime.fromisoformat(raw)
    except ValueError:
        return True
    return (now - prev).total_seconds() >= TOKEN_LAST_USED_THROTTLE_SECONDS


class LocalTokenIdentityAdapter:
    """Authenticate user-issued MCP and session Bearer tokens against UserStore.

    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    def __init__(self, user_store: UserStore) -> None:
        self._user_store = user_store

    async def authenticate_async(self, context: RequestAuthContext) -> Principal | None:
        """Verify a local memit_mcp_ / memit_sess_ Bearer token against D1/SQLite."""
        token = parse_bearer_token(context.authorization_header)
        if token is None:
            return None
        # Skip JWTs (3 dot-separated segments) so OIDC adapters handle them directly.
        if token.count(".") == 2 and not token.startswith(("memit_mcp_", "memit_sess_")):
            return None

        resolved = await self._user_store.get_token_and_user_by_hash(hash_token(token))
        if resolved is None:
            return None
        tok_rec, user_rec = resolved
        if tok_rec.revoked_at is not None or user_rec.status != "active":
            return None
        now_dt = datetime.now(UTC)
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        if tok_rec.expires_at is not None and tok_rec.expires_at <= now_iso:
            return None

        if _should_touch_last_used(tok_rec.last_used_at, now_dt):
            try:
                await self._user_store.touch_token_last_used(tok_rec.token_id, now_iso)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to update token last_used_at: %s", exc)

        provider = "local-token" if tok_rec.token_kind == "mcp" else "local-session"
        return principal_from_user(
            user_rec,
            provider=provider,
            extra_claims={"token_id": tok_rec.token_id, "token_kind": tok_rec.token_kind},
        )


class OidcEmailBindingIdentityAdapter:
    """Bind verified OIDC identities to unified UserStore accounts by unique email.

    - If a local account with the same email already exists, resolves to that exact user_id & roles.
    - If the email is unknown, automatically provisions a standard user ('user' role, or 'admin'
      if in bootstrap_admin_emails), unless allow_self_registration is False, in which case
      unknown emails are rejected and only existing accounts can bind.
    - Rejects OIDC tokens where email_verified is explicitly False.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    def __init__(
        self,
        oidc_adapter: IdentityAdapter | AsyncIdentityAdapter,
        user_store: UserStore,
        bootstrap_admin_emails: Iterable[str] = (),
        on_admin_provisioned: Callable[[str], Awaitable[None]] | None = None,
        allow_self_registration: bool = True,
    ) -> None:
        self._oidc_adapter = oidc_adapter
        self._user_store = user_store
        self._bootstrap_admins = frozenset(e.strip().lower() for e in bootstrap_admin_emails if e.strip())
        self._on_admin_provisioned = on_admin_provisioned
        self._allow_self_registration = allow_self_registration

    async def authenticate_async(self, context: RequestAuthContext) -> Principal | None:
        """Authenticate OIDC JWT via inner adapter and bind/provision unified user by email."""
        if hasattr(self._oidc_adapter, "authenticate_async"):
            inner = await self._oidc_adapter.authenticate_async(context)
        else:
            inner = self._oidc_adapter.authenticate(context)
        if inner is None or not inner.authenticated:
            return None

        if inner.claims.get("email_verified") is not True:
            logger.warning(
                "Rejecting OIDC login without verified email (email_verified=%r) for %r",
                inner.claims.get("email_verified"),
                inner.actor_id,
            )
            return None

        raw_email = inner.claims.get("email") or (
            inner.actor_id if inner.actor_id and "@" in inner.actor_id else None
        )
        if not isinstance(raw_email, str):
            return None
        try:
            email = normalize_email(raw_email)
        except ValueError:
            return None

        user = await self._user_store.get_user_by_email(email)
        if user is None:
            if not self._allow_self_registration:
                logger.warning(
                    "Rejecting OIDC auto-provision for %r: self-service registration is disabled.",
                    email,
                )
                return None
            now_iso = utc_now_iso()
            display_name = str(inner.claims.get("name") or email.split("@", 1)[0]).strip()
            roles = (
                frozenset({"admin", "user"})
                if email in self._bootstrap_admins
                else frozenset({"user"})
            )
            candidate = UserRecord(
                user_id=f"user-{uuid.uuid4().hex[:16]}",
                email=email,
                display_name=display_name or email,
                password_hash=None,
                roles=roles,
                status="active",
                # The identity provider already verified this email address.
                email_verified=True,
                created_at=now_iso,
                updated_at=now_iso,
            )
            try:
                user = await self._user_store.create_user(candidate)
            except DuplicateEmailError:
                user = await self._user_store.get_user_by_email(email)
                if user is None:
                    return None

        if "admin" in user.roles and self._on_admin_provisioned is not None:
            await self._on_admin_provisioned(utc_now_iso())

        if user.status != "active":
            return None

        return principal_from_user(
            user,
            provider=f"oidc-bound:{inner.provider}",
            extra_claims=dict(inner.claims),
        )
