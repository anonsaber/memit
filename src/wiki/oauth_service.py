"""OAuth 2.0 client management and authorization code flow for Cloud MCP.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from wiki.auth.identity import Principal
from wiki.auth.users import (
    generate_bearer_token,
    hash_token,
    is_admin_principal,
    normalize_email,
    utc_now_iso,
    verify_password_async,
)
from wiki.storage.user_store import (
    OAuthClientRecord,
    OAuthCodeRecord,
    UserStore,
    UserTokenRecord,
)
from wiki.user_service import OperationResult

_REDIRECT_SPLIT_RE = re.compile(r"[\s,]+")
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def parse_redirect_uris(raw_text: str) -> tuple[str, ...]:
    """Parse and validate one or more exact OAuth redirect URIs from flat text."""
    seen: list[str] = []
    for part in _REDIRECT_SPLIT_RE.split(raw_text.strip()):
        uri = part.strip()
        if not uri:
            continue
        parsed = urlparse(uri)
        if parsed.fragment:
            raise ValueError(f"Redirect URI must not contain a fragment: {uri}")
        host = (parsed.hostname or "").lower()
        is_https = parsed.scheme == "https" and bool(parsed.netloc)
        is_local_http = parsed.scheme == "http" and host in _LOCAL_HOSTS
        if not (is_https or is_local_http):
            raise ValueError(
                f"Redirect URI must use https:// (or http://localhost / 127.0.0.1): {uri}"
            )
        if uri not in seen:
            seen.append(uri)
    if not seen:
        raise ValueError("At least one valid redirect URI is required.")
    return tuple(seen)


def _serialize_oauth_client(client: OAuthClientRecord) -> dict[str, Any]:
    return {
        "client_id": client.client_id,
        "owner_user_id": client.owner_user_id,
        "client_name": client.client_name,
        "client_secret_prefix": client.client_secret_prefix,
        "redirect_uris_text": client.redirect_uris_text,
        "revoked_at": client.revoked_at,
        "created_at": client.created_at,
    }


def _oauth_error(error: str, description: str, status: int) -> tuple[dict[str, Any], int]:
    return {"error": error, "error_description": description}, status


async def create_my_oauth_client(
    user_store: UserStore,
    principal: Principal,
    client_name: str,
    redirect_uris_text: str,
) -> OperationResult:
    """Create a confidential OAuth 2.0 client owned by the authenticated user."""
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication is required.", {})
    user = await user_store.get_user_by_id(principal.actor_id)
    if user is None or user.status != "active":
        return OperationResult(
            False, "forbidden", 403, "Active unified user account required to create OAuth clients.", {}
        )
    try:
        uris = parse_redirect_uris(redirect_uris_text)
    except ValueError as exc:
        return OperationResult(False, "validation_failed", 422, str(exc), {})

    clean_name = client_name.strip() or "Cloud MCP"
    client_id = f"memit_cid_{secrets.token_hex(12)}"
    raw_secret = f"memit_csec_{secrets.token_urlsafe(32)}"
    record = OAuthClientRecord(
        client_id=client_id,
        owner_user_id=user.user_id,
        client_name=clean_name,
        client_secret_prefix=raw_secret[:17],
        client_secret_hash=hash_token(raw_secret),
        redirect_uris_text="\n".join(uris),
        revoked_at=None,
        created_at=utc_now_iso(),
    )
    await user_store.create_oauth_client(record)
    return OperationResult(
        ok=True,
        status="created",
        http_status=201,
        message=f"Created OAuth client {record.client_id!r}; copy client_secret now.",
        data={
            "client_secret": raw_secret,
            **_serialize_oauth_client(record),
        },
    )


async def list_my_oauth_clients(
    user_store: UserStore,
    principal: Principal,
    include_revoked: bool,
) -> OperationResult:
    """List OAuth 2.0 clients owned by the authenticated caller."""
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication is required.", {})
    clients = await user_store.list_oauth_clients_for_user(principal.actor_id, include_revoked)
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Found {len(clients)} OAuth client(s).",
        data={
            "count": len(clients),
            "clients": [_serialize_oauth_client(c) for c in clients],
        },
    )


async def revoke_my_oauth_client(
    user_store: UserStore,
    principal: Principal,
    client_id: str,
) -> OperationResult:
    """Revoke an OAuth 2.0 client owned by the caller (or any client if admin)."""
    if not principal.authenticated or not principal.actor_id:
        return OperationResult(False, "unauthenticated", 401, "Authentication is required.", {})
    owner_filter = None if is_admin_principal(principal) else principal.actor_id
    revoked = await user_store.revoke_oauth_client(client_id, owner_filter, utc_now_iso())
    if not revoked:
        return OperationResult(
            False, "not_found", 404, "OAuth client not found or already revoked.", {}
        )
    return OperationResult(
        ok=True,
        status="ok",
        http_status=200,
        message=f"Revoked OAuth client {client_id!r}.",
        data={"client_id": client_id, "revoked": True},
    )


async def register_dynamic_oauth_client(
    user_store: UserStore,
    client_name: str,
    redirect_uris: list[str],
) -> tuple[dict[str, Any], int]:
    """Register a public PKCE-only OAuth 2.0 client (RFC 7591)."""
    try:
        uris = parse_redirect_uris("\n".join(redirect_uris))
    except ValueError as exc:
        return _oauth_error("invalid_redirect_uri", str(exc), 400)
    clean_name = client_name.strip() or "MCP Client"
    client_id = f"memit_cid_{secrets.token_hex(12)}"
    now_iso = utc_now_iso()
    record = OAuthClientRecord(
        client_id=client_id,
        owner_user_id=None,
        client_name=clean_name,
        client_secret_prefix="",
        client_secret_hash="",
        redirect_uris_text="\n".join(uris),
        revoked_at=None,
        created_at=now_iso,
    )
    await user_store.create_oauth_client(record)
    return {
        "client_id": record.client_id,
        "client_name": record.client_name,
        "redirect_uris": list(uris),
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
    }, 201


async def validate_authorize_request(
    user_store: UserStore,
    client_id: str,
    redirect_uri: str,
    response_type: str,
    code_challenge: str,
    code_challenge_method: str,
) -> tuple[OAuthClientRecord | None, str | None]:
    """Validate incoming OAuth /oauth/authorize parameters against the stored client."""
    if response_type != "code":
        return None, "Unsupported response_type; expected 'code'."
    if not client_id.strip():
        return None, "Missing client_id."
    client = await user_store.get_oauth_client(client_id.strip())
    if client is None or client.revoked_at is not None:
        return None, "Unknown or revoked client_id."
    allowed = parse_redirect_uris(client.redirect_uris_text)
    if redirect_uri not in allowed:
        return None, "redirect_uri is not registered for this client."
    is_public = client.client_secret_hash == ""
    if is_public and not code_challenge:
        return None, "Public OAuth clients must provide PKCE code_challenge."
    if code_challenge and code_challenge_method != "S256":
        return None, "Only PKCE code_challenge_method=S256 is supported."
    return client, None


async def authorize_with_credentials(
    user_store: UserStore,
    client: OAuthClientRecord,
    email: str,
    password: str,
    redirect_uri: str,
    scope: str,
    code_challenge: str,
    code_challenge_method: str,
) -> tuple[str | None, str | None]:
    """Authenticate a local user and issue a short-lived authorization code."""
    try:
        clean_email = normalize_email(email)
    except ValueError:
        return None, "Invalid email or password."
    user = await user_store.get_user_by_email(clean_email)
    if user is None or user.status != "active":
        return None, "Invalid email or password."
    if not await verify_password_async(password, user.password_hash):
        return None, "Invalid email or password."

    raw_code = f"memit_code_{secrets.token_urlsafe(24)}"
    now = datetime.now(UTC)
    record = OAuthCodeRecord(
        code_hash=hash_token(raw_code),
        client_id=client.client_id,
        user_id=user.user_id,
        redirect_uri=redirect_uri,
        scope=scope.strip() or "mcp",
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method if code_challenge else "",
        expires_at=(now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        used_at=None,
        created_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    await user_store.create_oauth_code(record)
    return raw_code, None


def _verify_pkce_s256(code_verifier: str, expected_challenge: str) -> bool:
    if not code_verifier:
        return False
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, expected_challenge)


async def exchange_authorization_code(
    user_store: UserStore,
    grant_type: str,
    code: str,
    redirect_uri: str,
    client_id: str,
    client_secret: str,
    code_verifier: str,
) -> tuple[dict[str, Any], int]:
    """Exchange a valid single-use authorization code for a personal MCP Bearer token."""
    if grant_type != "authorization_code":
        return _oauth_error("unsupported_grant_type", "Only authorization_code is supported.", 400)
    if not code.strip() or not client_id.strip() or not redirect_uri.strip():
        return _oauth_error("invalid_request", "Missing code, client_id, or redirect_uri.", 400)

    client = await user_store.get_oauth_client(client_id.strip())
    if client is None or client.revoked_at is not None:
        return _oauth_error("invalid_client", "Unknown or revoked OAuth client.", 401)
    if client.client_secret_hash and (
        not client_secret
        or not hmac.compare_digest(hash_token(client_secret), client.client_secret_hash)
    ):
        return _oauth_error("invalid_client", "Invalid client credentials.", 401)

    record = await user_store.consume_oauth_code(hash_token(code.strip()), utc_now_iso())
    if record is None:
        return _oauth_error("invalid_grant", "Authorization code is invalid, expired, or used.", 400)
    if record.client_id != client.client_id or record.redirect_uri != redirect_uri:
        return _oauth_error("invalid_grant", "Authorization code does not match client or redirect_uri.", 400)
    if record.code_challenge and not _verify_pkce_s256(code_verifier, record.code_challenge):
        return _oauth_error("invalid_grant", "PKCE code_verifier verification failed.", 400)

    user = await user_store.get_user_by_id(record.user_id)
    if user is None or user.status != "active":
        return _oauth_error("invalid_grant", "User account is disabled or missing.", 400)

    raw_token, prefix, token_hash = generate_bearer_token("mcp")
    tok = UserTokenRecord(
        token_id=f"tok-{uuid.uuid4().hex[:16]}",
        user_id=user.user_id,
        name=f"OAuth: {client.client_name}"[:80],
        token_kind="mcp",
        token_prefix=prefix,
        token_hash=token_hash,
        expires_at=None,
        last_used_at=None,
        revoked_at=None,
        created_at=utc_now_iso(),
    )
    await user_store.create_token(tok)
    return {
        "access_token": raw_token,
        "token_type": "Bearer",
        "expires_in": 31536000,
        "scope": record.scope or "mcp",
    }, 200
