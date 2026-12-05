"""User registration, local login, OIDC-compatible profile, and MCP token management.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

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


def _serialize_user(user: UserRecord) -> dict[str, Any]:
    return {
        "user_id": user.user_id,
        "email": user.email,
        "display_name": user.display_name,
        "roles": sorted(user.roles),
        "is_admin": "admin" in user.roles,
        "status": user.status,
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
) -> OperationResult:
    """Register a local email+password user (first user when no bootstrap list is set, or bootstrap email, becomes admin)."""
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

    if await user_store.get_user_by_email(clean_email) is not None:
        return OperationResult(
            False,
            "email_already_exists",
            409,
            f"Email {clean_email!r} is already registered (via local registration or OpenID).",
            {},
        )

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
        created_at=now_iso,
        updated_at=now_iso,
    )
    try:
        saved = await user_store.create_user(record)
    except DuplicateEmailError:
        # Intentional 409: Memit has no outbound email-verification or password-reset
        # flow yet; silent 200 would confuse users who previously registered via OIDC.
        return OperationResult(
            False,
            "email_already_exists",
            409,
            f"Email {clean_email!r} is already registered (via local registration or OpenID).",
            {},
        )

    if "admin" in saved.roles:
        await ensure_bootstrap_admin_rule(storage, now_iso)

    return OperationResult(
        ok=True,
        status="registered",
        http_status=201,
        message=f"Registered user {saved.email!r}.",
        data=_serialize_user(saved),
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
    if user is None or not await verify_password_async(password, user.password_hash):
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
