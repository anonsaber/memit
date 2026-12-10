"""User registration, local login, OIDC-compatible profile, and MCP token management.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from wiki.auth import (
    DEFAULT_MIN_PASSWORD_LENGTH,
    AccessRule,
    Action,
    Principal,
    generate_bearer_token,
    hash_password_async,
    is_admin_principal,
    normalize_email,
    utc_future_iso,
    utc_now_iso,
    validate_password_strength,
    verify_password_async,
)
from wiki.email_tokens import (
    TOKEN_PURPOSE_RESET,
    TOKEN_PURPOSE_VERIFY,
    issue_email_token,
    password_hash_marker,
    verify_email_token,
)
from wiki.jmap_mail import JmapMailError, JmapMailSender
from wiki.password_breach import PasswordBreachChecker, check_password_not_breached
from wiki.storage import (
    DuplicateEmailError,
    UserRecord,
    UserStatus,
    UserStore,
    UserTokenRecord,
    WikiStorage,
)
from wiki.submission import OperationResult

logger = logging.getLogger("memit.user_service")

# Valid PBKDF2-SHA256 digest used for constant-time verification when an account does not exist.
_DUMMY_PBKDF2_HASH = (
    "pbkdf2_sha256$100000$AAAAAAAAAAAAAAAAAAAAAA==$"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
)


def _serialize_user(user: UserRecord) -> dict[str, Any]:
    return {
        "user_id": user.user_id,
        "email": user.email,
        "display_name": user.display_name,
        "roles": sorted(user.roles),
        "is_admin": "admin" in user.roles,
        "status": user.status,
        "email_verified": user.email_verified,
        "has_password": user.password_hash is not None,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


def _serialize_token(token: UserTokenRecord) -> dict[str, Any]:
    return {
        "token_id": token.token_id,
        "user_id": token.user_id,
        "name": token.name,
        "token_kind": token.token_kind,
        "token_prefix": token.token_prefix,
        "expires_at": token.expires_at,
        "last_used_at": token.last_used_at,
        "revoked_at": token.revoked_at,
        "created_at": token.created_at,
    }


async def ensure_bootstrap_admin_rule(storage: WikiStorage, now_iso: str) -> None:
    """Seed an admin-role AccessRule once when the first admin is bootstrapped."""
    existing = await storage.list_access_rules()
    has_perm_admin = any(
        r.effect == "allow" and Action.MANAGE_PERMISSIONS in r.actions for r in existing
    )
    if has_perm_admin:
        return
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="bootstrap-role-admin-all",
            effect="allow",
            actions=frozenset(Action),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset(),
            roles=frozenset({"admin"}),
            cidrs=(),
            require_authenticated=True,
        ),
        now_iso,
    )


async def _send_mail_best_effort(
    mailer: JmapMailSender | None, to: str, subject: str, text_body: str
) -> None:
    """Send one account email; a mail failure is logged, never fatal to the account operation."""
    if mailer is None:
        return
    try:
        await mailer.send_mail(to, subject, text_body)
    except (JmapMailError, ValueError) as exc:
        logger.warning("Failed to send email to %r: %s", to, exc)


def _verification_email_body(base_url: str, token: str) -> tuple[str, str]:
    """Subject + text body for the registration verification email."""
    link = f"{base_url}/api/v1/auth/verify-email?token={token}"
    subject = "Verify your Memit email address"
    body = (
        "Thanks for registering on Memit.\n\n"
        f"Please verify your email address by opening this link:\n{link}\n\n"
        "The link is valid for 24 hours. If you did not register, ignore this email.\n"
    )
    return subject, body


def _password_reset_email_body(base_url: str, token: str) -> tuple[str, str]:
    """Subject + text body for the password-reset email."""
    link = f"{base_url}/api/v1/auth/password-reset/form?token={token}"
    subject = "Reset your Memit password"
    body = (
        "Someone requested a password reset for your Memit account.\n\n"
        f"Open this link to set a new password:\n{link}\n\n"
        "The link is valid for 1 hour. If you did not request this, ignore this email.\n"
    )
    return subject, body


def _already_registered_email_body(base_url: str, token: str | None) -> tuple[str, str]:
    """Subject + text body telling an existing user about a new registration attempt."""
    subject = "You already have a Memit account"
    lines = [
        "Someone tried to register with this email address, but it already has a Memit account.",
        "",
        "If it was you, log in with your existing password.",
    ]
    if token is not None:
        link = f"{base_url}/api/v1/auth/password-reset/form?token={token}"
        lines += [
            "",
            "If you forgot your password, reset it here:",
            link,
            "",
            "The link is valid for 1 hour.",
        ]
    lines += [
        "",
        "If it was not you, ignore this email.",
        "",
    ]
    return subject, "\n".join(lines)


def _generic_registration_response() -> OperationResult:
    """Generic registration success that reveals nothing about whether the email exists."""
    return OperationResult(
        ok=True,
        status="registered",
        http_status=200,
        message="If the email address is correct, you will receive a verification email.",
        data={},
    )


async def _send_already_registered_email(
    user: UserRecord,
    mailer: JmapMailSender | None,
    base_url: str,
    token_secret: str,
) -> None:
    """Tell an already-registered address about the new registration attempt."""
    if mailer is None or not base_url or not token_secret:
        logger.info(
            "Skipping already-registered notice for %r: outbound email is not configured.",
            user.email,
        )
        return
    if not user.email_verified:
        token = issue_email_token(
            token_secret, user.email, TOKEN_PURPOSE_VERIFY, user.password_hash
        )
        subject, body = _verification_email_body(base_url, token)
    else:
        token = issue_email_token(token_secret, user.email, TOKEN_PURPOSE_RESET, user.password_hash)
        subject, body = _already_registered_email_body(base_url, token)
    await _send_mail_best_effort(mailer, user.email, subject, body)


async def register_local_user(
    storage: WikiStorage,
    user_store: UserStore,
    email: str,
    password: str,
    display_name: str,
    bootstrap_admin_emails: Iterable[str],
    allow_self_registration: bool = True,
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
    mailer: JmapMailSender | None = None,
    base_url: str = "",
    token_secret: str = "",
) -> OperationResult:
    """Register a local email+password user (first user when no bootstrap list is set, or bootstrap email, becomes admin).

    An already-registered email returns a generic success (no 409 leak) and
    the owner gets an account reminder email instead. Outbound email now
    exists (JMAP), so the old intentional-409 reason no longer applies.
    A new registration returns the identical generic success (same body,
    same status, no user data), so the response never reveals whether the
    email was already registered.
    """
    if not allow_self_registration:
        return OperationResult(
            False, "forbidden", 403, "Self-service registration is disabled.", {}
        )
    try:
        clean_email = normalize_email(email)
        validate_password_strength(password, min_password_length)
        await check_password_not_breached(password, breach_checker)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    existing = await user_store.get_user_by_email(clean_email)
    if existing is not None:
        await _send_already_registered_email(existing, mailer, base_url, token_secret)
        return _generic_registration_response()

    pw_hash = await hash_password_async(password, min_password_length)

    clean_name = display_name.strip() or clean_email.split("@", 1)[0]
    admin_set = frozenset(e.strip().lower() for e in bootstrap_admin_emails if e.strip())
    # When BOOTSTRAP_ADMIN_EMAILS is configured, only those emails may bootstrap admin;
    # otherwise fall back to the first registered user when the users table is empty.
    is_first_user = (not admin_set) and (await user_store.count_users()) == 0
    roles = (
        frozenset({"admin", "user"})
        if (is_first_user or clean_email in admin_set)
        else frozenset({"user"})
    )
    now_iso = utc_now_iso()
    record = UserRecord(
        user_id=f"user-{uuid.uuid4().hex[:16]}",
        email=clean_email,
        display_name=clean_name,
        password_hash=pw_hash,
        roles=roles,
        status="active",
        email_verified=False,
        created_at=now_iso,
        updated_at=now_iso,
    )
    try:
        saved = await user_store.create_user(record)
    except DuplicateEmailError:
        # Lost a race with a concurrent registration of the same email:
        # answer exactly like the pre-check above (generic success + reminder).
        raced = await user_store.get_user_by_email(clean_email)
        if raced is not None:
            await _send_already_registered_email(raced, mailer, base_url, token_secret)
        return _generic_registration_response()

    if "admin" in saved.roles:
        await ensure_bootstrap_admin_rule(storage, now_iso)

    if mailer is not None and base_url and token_secret:
        token = issue_email_token(token_secret, saved.email, TOKEN_PURPOSE_VERIFY, saved.password_hash)
        subject, body = _verification_email_body(base_url, token)
        await _send_mail_best_effort(mailer, saved.email, subject, body)

    return _generic_registration_response()


async def setup_initial_admin(
    storage: WikiStorage,
    user_store: UserStore,
    email: str,
    password: str,
    display_name: str,
    min_password_length: int,
    breach_checker: PasswordBreachChecker | None,
    bootstrap_admin_emails: Iterable[str] = (),
) -> OperationResult:
    """Create the initial verified administrator when the instance has zero users."""
    if (await user_store.count_users()) > 0:
        return OperationResult(
            False,
            "forbidden",
            403,
            "Setup is locked because an account already exists. Sign in as admin.",
            {},
        )
    try:
        clean_email = normalize_email(email)
        validate_password_strength(password, min_password_length)
        await check_password_not_breached(password, breach_checker)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    admin_set = frozenset(e.strip().lower() for e in bootstrap_admin_emails if e.strip())
    if admin_set and clean_email not in admin_set:
        return OperationResult(
            False,
            "forbidden",
            403,
            "Only emails listed in BOOTSTRAP_ADMIN_EMAILS may initialize this instance.",
            {},
        )

    pw_hash = await hash_password_async(password, min_password_length)
    clean_name = display_name.strip() or clean_email.split("@", 1)[0]
    now_iso = utc_now_iso()
    record = UserRecord(
        user_id=f"user-{uuid.uuid4().hex[:16]}",
        email=clean_email,
        display_name=clean_name,
        password_hash=pw_hash,
        roles=frozenset({"admin", "user"}),
        status="active",
        email_verified=True,
        created_at=now_iso,
        updated_at=now_iso,
    )
    created = await user_store.create_initial_admin_user(record)
    if created is None:
        return OperationResult(
            False,
            "forbidden",
            403,
            "Setup is locked because an account already exists.",
            {},
        )
    await ensure_bootstrap_admin_rule(storage, now_iso)
    return await login_local_user(user_store, clean_email, password)


async def request_password_reset(
    user_store: UserStore,
    email: str,
    mailer: JmapMailSender | None = None,
    base_url: str = "",
    token_secret: str = "",
) -> OperationResult:
    """Send a password-reset link when the email is registered; always a generic success.

    The response never reveals whether the email exists: unknown emails,
    unconfigured mail, and a missing token secret all return the same message.
    """
    try:
        clean_email = normalize_email(email)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    user = await user_store.get_user_by_email(clean_email)
    if user is not None and user.email_verified:
        if mailer is not None and base_url and token_secret:
            token = issue_email_token(token_secret, user.email, TOKEN_PURPOSE_RESET, user.password_hash)
            subject, body = _password_reset_email_body(base_url, token)
            await _send_mail_best_effort(mailer, user.email, subject, body)
        else:
            logger.warning(
                "Password-reset requested for %r but outbound email is not configured.",
                clean_email,
            )
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message="If the email address is correct, you will receive a password reset email.",
        data={},
    )


async def confirm_password_reset(
    user_store: UserStore,
    token: str,
    new_password: str,
    token_secret: str,
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
) -> OperationResult:
    """Apply a password reset from a signed token; the token dies on any password change."""
    if not token_secret:
        return OperationResult(False, "unauthenticated", 401, "This link is invalid.", {})
    try:
        payload = verify_email_token(token_secret, token, TOKEN_PURPOSE_RESET)
    except ValueError as exc:
        return OperationResult(False, "unauthenticated", 401, str(exc), {})
    email = str(payload["email"])
    user = await user_store.get_user_by_email(email)
    if user is None:
        return OperationResult(False, "unauthenticated", 401, "This link is invalid.", {})
    if user.status != "active":
        return OperationResult(False, "forbidden", 403, "User account is disabled.", {})
    if not user.email_verified:
        return OperationResult(
            False,
            "forbidden",
            403,
            "Email verification is required before resetting your password.",
            {},
        )
    if payload.get("pwd") != password_hash_marker(user.password_hash):
        return OperationResult(False, "unauthenticated", 401, "This link is invalid.", {})
    try:
        validate_password_strength(new_password, min_password_length)
        await check_password_not_breached(new_password, breach_checker)
        pw_hash = await hash_password_async(new_password, min_password_length)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    now_iso = utc_now_iso()
    updated = await user_store.update_user(
        user_id=user.user_id,
        display_name=user.display_name,
        roles=user.roles,
        status=user.status,
        password_hash=pw_hash,
        updated_at=now_iso,
    )
    assert updated is not None
    await user_store.revoke_tokens_for_user(user.user_id, "session", now_iso)
    return OperationResult(
        ok=True,
        status="password_updated",
        http_status=200,
        message="Local password updated.",
        data=_serialize_user(updated),
    )


async def verify_email_address(
    user_store: UserStore,
    token: str,
    token_secret: str,
) -> OperationResult:
    """Mark an email verified from a signed verification link."""
    if not token_secret:
        return OperationResult(False, "unauthenticated", 401, "This link is invalid.", {})
    try:
        payload = verify_email_token(token_secret, token, TOKEN_PURPOSE_VERIFY)
    except ValueError as exc:
        return OperationResult(False, "unauthenticated", 401, str(exc), {})
    email = str(payload["email"])
    user = await user_store.get_user_by_email(email)
    if user is None:
        return OperationResult(False, "unauthenticated", 401, "This link is invalid.", {})
    if payload.get("pwd") != password_hash_marker(user.password_hash):
        return OperationResult(False, "unauthenticated", 401, "This link is invalid.", {})
    if user.email_verified:
        return OperationResult(
            ok=True,
            status="already_verified",
            http_status=200,
            message="Email address is already verified.",
            data=_serialize_user(user),
        )
    marked = await user_store.mark_email_verified(user.user_id)
    if not marked:
        return OperationResult(
            False,
            "email_verification_unavailable",
            503,
            "Email verification is not available on this deployment yet (apply migration 0007).",
            {},
        )
    updated = await user_store.get_user_by_id(user.user_id)
    assert updated is not None
    return OperationResult(
        ok=True,
        status="verified",
        http_status=200,
        message="Email address verified.",
        data=_serialize_user(updated),
    )


async def login_local_user(
    user_store: UserStore,
    email: str,
    password: str,
) -> OperationResult:
    """Authenticate email+password and issue a 24h Bearer session token.

    Cross-isolate brute-force rate limiting belongs at Cloudflare Edge WAF /
    Turnstile: Workers isolates are stateless across POPs, and writing failed
    login counters to D1 would amplify Free Tier row-write quotas under abuse.
    """
    try:
        clean_email = normalize_email(email)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    user = await user_store.get_user_by_email(clean_email)
    candidate_hash = (
        user.password_hash
        if user is not None and user.password_hash is not None
        else _DUMMY_PBKDF2_HASH
    )
    pw_ok = await verify_password_async(password, candidate_hash)
    if user is None or user.password_hash is None or not pw_ok:
        return OperationResult(
            False,
            "unauthenticated",
            401,
            "Invalid email or password.",
            {},
        )
    if user.status != "active":
        return OperationResult(False, "forbidden", 403, "User account is disabled.", {})

    raw_token, prefix, token_hash = generate_bearer_token("session")
    now_iso = utc_now_iso()
    expires_at = utc_future_iso(24)
    tok = UserTokenRecord(
        token_id=f"tok-{uuid.uuid4().hex[:16]}",
        user_id=user.user_id,
        name="api-session",
        token_kind="session",
        token_prefix=prefix,
        token_hash=token_hash,
        expires_at=expires_at,
        last_used_at=None,
        revoked_at=None,
        created_at=now_iso,
    )
    await user_store.create_token(tok)
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Authenticated as {user.email!r}.",
        data={
            "access_token": raw_token,
            "token_type": "Bearer",
            "token_id": tok.token_id,
            "expires_at": expires_at,
            **_serialize_user(user),
        },
    )


def _require_authenticated(principal: Principal) -> OperationResult | None:
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication required.", {})
    return None


async def get_my_profile(user_store: UserStore, principal: Principal) -> OperationResult:
    """Return the authenticated caller's unified profile (local or OIDC-bound)."""
    unauth = _require_authenticated(principal)
    if unauth is not None:
        return unauth
    assert principal.actor_id is not None
    user = await user_store.get_user_by_id(principal.actor_id)
    if user is None:
        return OperationResult(
            ok=True,
            status="ok",
            http_status=200,
            message="Authenticated via external/static principal.",
            data={
                "user_id": principal.actor_id,
                "email": principal.claims.get("email"),
                "display_name": principal.claims.get("display_name") or principal.actor_id,
                "roles": sorted(principal.roles),
                "is_admin": is_admin_principal(principal),
                "status": "active",
                "has_password": False,
                "provider": principal.provider,
            },
        )
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Loaded profile for {user.email!r}.",
        data={"provider": principal.provider, **_serialize_user(user)},
    )


async def set_my_password(
    user_store: UserStore,
    principal: Principal,
    new_password: str,
    current_password: str | None,
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
) -> OperationResult:
    """Allow an authenticated local or OIDC-bound user to set or change their local password."""
    unauth = _require_authenticated(principal)
    if unauth is not None:
        return unauth
    assert principal.actor_id is not None
    user = await user_store.get_user_by_id(principal.actor_id)
    if user is None:
        return OperationResult(
            False, "not_found", 404, "No unified user profile associated with this token.", {}
        )
    if not user.email_verified:
        return OperationResult(
            False,
            "forbidden",
            403,
            "Email verification is required before changing your password.",
            {},
        )
    if user.password_hash is not None and not await verify_password_async(
        current_password or "", user.password_hash
    ):
        return OperationResult(False, "forbidden", 403, "Current password is incorrect.", {})
    try:
        validate_password_strength(new_password, min_password_length)
        await check_password_not_breached(new_password, breach_checker)
        pw_hash = await hash_password_async(new_password, min_password_length)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    now_iso = utc_now_iso()
    updated = await user_store.update_user(
        user_id=user.user_id,
        display_name=user.display_name,
        roles=user.roles,
        status=user.status,
        password_hash=pw_hash,
        updated_at=now_iso,
    )
    assert updated is not None
    await user_store.revoke_tokens_for_user(user.user_id, "session", now_iso)
    return OperationResult(
        ok=True,
        status="password_updated",
        http_status=200,
        message="Local password updated.",
        data=_serialize_user(updated),
    )


async def create_my_mcp_token(
    user_store: UserStore,
    principal: Principal,
    name: str,
    expires_in_days: int | None,
) -> OperationResult:
    """Issue a personal MCP Bearer token for the authenticated user."""
    unauth = _require_authenticated(principal)
    if unauth is not None:
        return unauth
    assert principal.actor_id is not None
    user = await user_store.get_user_by_id(principal.actor_id)
    if user is None or user.status != "active":
        return OperationResult(
            False, "forbidden", 403, "Active unified user account required to issue MCP tokens.", {}
        )

    clean_name = name.strip() or "mcp-client"
    if expires_in_days is not None and (expires_in_days < 1 or expires_in_days > 3650):
        return OperationResult(
            False,
            "validation_failed",
            422,
            "expires_in_days must be between 1 and 3650 (or null for no expiry).",
            {},
        )
    expires_at = utc_future_iso(expires_in_days * 24) if expires_in_days is not None else None
    raw_token, prefix, token_hash = generate_bearer_token("mcp")
    tok = UserTokenRecord(
        token_id=f"tok-{uuid.uuid4().hex[:16]}",
        user_id=user.user_id,
        name=clean_name,
        token_kind="mcp",
        token_prefix=prefix,
        token_hash=token_hash,
        expires_at=expires_at,
        last_used_at=None,
        revoked_at=None,
        created_at=utc_now_iso(),
    )
    await user_store.create_token(tok)
    return OperationResult(
        ok=True,
        status="created",
        http_status=201,
        message=f"Issued MCP token {tok.token_id!r}; store the token securely now.",
        data={
            "token": raw_token,
            "token_type": "Bearer",
            "is_admin": "admin" in user.roles,
            **_serialize_token(tok),
        },
    )


async def list_my_tokens(
    user_store: UserStore,
    principal: Principal,
    include_revoked: bool,
) -> OperationResult:
    """List personal tokens issued by the authenticated user (without raw secrets)."""
    unauth = _require_authenticated(principal)
    if unauth is not None:
        return unauth
    assert principal.actor_id is not None
    tokens = await user_store.list_tokens_for_user(principal.actor_id, include_revoked)
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Found {len(tokens)} token(s).",
        data={"count": len(tokens), "tokens": [_serialize_token(t) for t in tokens]},
    )


async def revoke_my_token(
    user_store: UserStore,
    principal: Principal,
    token_id: str,
) -> OperationResult:
    """Revoke one of the authenticated caller's own tokens (or any token if admin)."""
    unauth = _require_authenticated(principal)
    if unauth is not None:
        return unauth
    owner_filter = None if is_admin_principal(principal) else principal.actor_id
    revoked = await user_store.revoke_token(token_id, owner_filter, utc_now_iso())
    if not revoked:
        return OperationResult(
            False, "not_found", 404, f"Active token {token_id!r} not found.", {}
        )
    return OperationResult(
        ok=True,
        status="revoked",
        http_status=200,
        message=f"Revoked token {token_id!r}.",
        data={"token_id": token_id, "revoked": True},
    )


def _require_admin(principal: Principal) -> OperationResult | None:
    unauth = _require_authenticated(principal)
    if unauth is not None:
        return unauth
    if not is_admin_principal(principal):
        return OperationResult(False, "forbidden", 403, "Admin role is required.", {})
    return None


async def admin_list_users(
    user_store: UserStore,
    principal: Principal,
    limit: int,
) -> OperationResult:
    """List unified user accounts (admin only)."""
    denied = _require_admin(principal)
    if denied is not None:
        return denied
    users = await user_store.list_users(limit)
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Listed {len(users)} user(s).",
        data={"count": len(users), "users": [_serialize_user(u) for u in users]},
    )


async def admin_create_user(
    storage: WikiStorage,
    user_store: UserStore,
    principal: Principal,
    email: str,
    display_name: str,
    password: str | None,
    roles: Sequence[str],
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
) -> OperationResult:
    """Pre-create or register a user account with explicit roles (admin only)."""
    denied = _require_admin(principal)
    if denied is not None:
        return denied
    try:
        clean_email = normalize_email(email)
        if password is not None:
            validate_password_strength(password, min_password_length)
            await check_password_not_breached(password, breach_checker)
        pw_hash = (
            await hash_password_async(password, min_password_length)
            if password is not None
            else None
        )
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    clean_roles = frozenset(str(r).strip() for r in roles if str(r).strip()) or frozenset({"user"})
    now_iso = utc_now_iso()
    record = UserRecord(
        user_id=f"user-{uuid.uuid4().hex[:16]}",
        email=clean_email,
        display_name=display_name.strip() or clean_email.split("@", 1)[0],
        password_hash=pw_hash,
        roles=clean_roles,
        status="active",
        created_at=now_iso,
        updated_at=now_iso,
    )
    try:
        saved = await user_store.create_user(record)
    except DuplicateEmailError:
        return OperationResult(
            False, "email_already_exists", 409, f"Email {clean_email!r} already exists.", {}
        )
    if "admin" in saved.roles:
        await ensure_bootstrap_admin_rule(storage, now_iso)
    return OperationResult(
        ok=True,
        status="created",
        http_status=201,
        message=f"Created user {saved.email!r}.",
        data=_serialize_user(saved),
    )


async def admin_update_user(
    storage: WikiStorage,
    user_store: UserStore,
    principal: Principal,
    target_user_id: str,
    display_name: str | None,
    roles: Sequence[str] | None,
    status: str | None,
    password: str | None,
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
) -> OperationResult:
    """Update a user's roles, active/disabled status, display name, or password (admin only)."""
    denied = _require_admin(principal)
    if denied is not None:
        return denied
    existing = await user_store.get_user_by_id(target_user_id)
    if existing is None:
        return OperationResult(False, "not_found", 404, f"User {target_user_id!r} not found.", {})

    next_name = display_name.strip() if display_name and display_name.strip() else existing.display_name
    next_roles = (
        frozenset(str(r).strip() for r in roles if str(r).strip()) or frozenset({"user"})
        if roles is not None
        else existing.roles
    )
    if status is not None:
        if status not in {"active", "disabled"}:
            return OperationResult(
                False, "validation_failed", 422, "status must be 'active' or 'disabled'.", {}
            )
        next_status: UserStatus = "disabled" if status == "disabled" else "active"
    else:
        next_status = existing.status

    if target_user_id == principal.actor_id and (
        next_status != "active" or "admin" not in next_roles
    ):
        return OperationResult(
            False,
            "forbidden",
            403,
            "Admins cannot disable or remove the admin role from their own account.",
            {},
        )

    next_pw: str | None = existing.password_hash
    if password is not None:
        try:
            validate_password_strength(password, min_password_length)
            await check_password_not_breached(password, breach_checker)
            next_pw = await hash_password_async(password, min_password_length)
        except ValueError as exc:
            return OperationResult(False, "validation_failed", 422, str(exc), {})

    now_iso = utc_now_iso()
    updated = await user_store.update_user(
        user_id=target_user_id,
        display_name=next_name,
        roles=next_roles,
        status=next_status,
        password_hash=next_pw,
        updated_at=now_iso,
    )
    assert updated is not None
    if next_status == "disabled":
        await user_store.revoke_tokens_for_user(target_user_id, None, now_iso)
    elif password is not None:
        await user_store.revoke_tokens_for_user(target_user_id, "session", now_iso)
    if "admin" in updated.roles:
        await ensure_bootstrap_admin_rule(storage, now_iso)
    return OperationResult(
        ok=True,
        status="updated",
        http_status=200,
        message=f"Updated user {updated.email!r}.",
        data=_serialize_user(updated),
    )
