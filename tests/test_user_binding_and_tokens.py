"""End-to-end tests for unified local users, OIDC email binding, personal MCP tokens, and admin recognition.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import json
import sys
import time
import types
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa


def _install_workers_stub() -> None:
    if "workers" in sys.modules:
        return
    stub = types.ModuleType("workers")

    class _WorkerEntrypoint:
        env: Any = None

    class _Asgi:
        @staticmethod
        async def fetch(app: Any, request: Any, env: Any) -> Any:
            return None

    stub.WorkerEntrypoint = _WorkerEntrypoint  # type: ignore[attr-defined]
    stub.asgi = _Asgi  # type: ignore[attr-defined]
    sys.modules["workers"] = stub


_install_workers_stub()

from entry import build_asgi_app  # noqa: E402
from tests.test_hardening_and_oidc import FakeOidcGetter  # noqa: E402
from wiki.auth import (  # noqa: E402
    ChainIdentityAdapter,
    LocalTokenIdentityAdapter,
    OidcEmailBindingIdentityAdapter,
    OidcJwksIdentityAdapter,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import HttpxJsonPoster, OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
)


def _generate_rsa_jwk(kid: str) -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    pub_jwk["kid"] = kid
    pub_jwk["use"] = "sig"
    pub_jwk["alg"] = "RS256"
    return private_key, pub_jwk


def _make_app_with_users(
    *,
    issuer: str = "https://idp.example.com",
    jwk_getter: FakeOidcGetter | None = None,
    bootstrap_admin_emails: tuple[str, ...] = (),
) -> tuple[Any, SqliteWikiStorage, SqliteUserStore]:
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    query_store = SqliteQueryStore(storage.connection)
    user_store = SqliteUserStore(storage.connection)
    reviewer = OpenAiContentReviewer("", "", "", HttpxJsonPoster(), 1, 5.0)
    adapters: list[Any] = [LocalTokenIdentityAdapter(user_store=user_store)]
    if jwk_getter is not None:
        oidc_raw = OidcJwksIdentityAdapter(
            issuer=issuer,
            audience="memit-api",
            jwks_url=None,
            getter=jwk_getter,
            algorithms=("RS256",),
            actor_claim="email",
            roles_claim="groups",
            provider_name="dex-oidc",
            cache_ttl_seconds=300.0,
            timeout_seconds=5.0,
        )
        adapters.append(
            OidcEmailBindingIdentityAdapter(
                oidc_adapter=oidc_raw,
                user_store=user_store,
                bootstrap_admin_emails=bootstrap_admin_emails,
            )
        )
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter(adapters),
        storage=storage,
        email_store=email_store,
        query_store=query_store,
        blobs=MemoryBlobStore(),
        reviewer=reviewer,
        trusted_ip_headers=("CF-Connecting-IP",),
        user_store=user_store,
        bootstrap_admin_emails=bootstrap_admin_emails,
    )
    return app, storage, user_store


async def _call_mcp_tool(
    client: httpx.AsyncClient,
    name: str,
    arguments: dict[str, Any],
    token: str | None = None,
) -> dict[str, Any]:
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    resp = await client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    )
    assert resp.status_code == 200
    return resp.json()["result"]


def _parse_mcp_json(result: dict[str, Any]) -> dict[str, Any]:
    text = result["content"][0]["text"]
    return json.loads(text)


@pytest.mark.asyncio
async def test_local_register_login_personal_mcp_tokens_and_admin_whoami() -> None:
    """First local user is admin, second is user; personal MCP tokens authenticate /mcp and whoami reports is_admin."""
    app, _storage, _user_store = _make_app_with_users()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # First registered user becomes admin + user and seeds bootstrap-role-admin-all.
            reg1 = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "Alice@Example.com",
                    "password": "Password123!",
                    "display_name": "Alice Admin",
                },
            )
            assert reg1.status_code == 200
            assert reg1.json()["status"] == "registered"
            assert reg1.json()["message"] == (
                "If the email address is correct, you will receive a verification email."
            )
            assert "user_id" not in reg1.json()
            alice_rec = await _user_store.get_user_by_email("alice@example.com")
            assert alice_rec is not None
            assert alice_rec.email == "alice@example.com"
            assert set(alice_rec.roles) == {"admin", "user"}

            # Duplicate email (case-insensitive) returns a generic success:
            # no 409 leak, no second account, and no user data in the response.
            dup = await client.post(
                "/api/v1/auth/register",
                json={"email": "alice@example.com", "password": "Password123!"},
            )
            assert dup.status_code == 200
            assert dup.json()["status"] == "registered"
            assert "user_id" not in dup.json()

            # Second registered user is a normal user.
            reg2 = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "bob@example.com",
                    "password": "Password123!",
                    "display_name": "Bob User",
                },
            )
            assert reg2.status_code == 200
            assert reg2.json()["status"] == "registered"
            assert "user_id" not in reg2.json()
            bob_rec = await _user_store.get_user_by_email("bob@example.com")
            assert bob_rec is not None
            assert "admin" not in bob_rec.roles
            assert set(bob_rec.roles) == {"user"}

            # Local login works with email + password and fails with wrong password.
            bad_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "alice@example.com", "password": "wrong-password"},
            )
            assert bad_login.status_code == 401
            good_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "ALICE@example.com", "password": "Password123!"},
            )
            assert good_login.status_code == 200
            login_a = good_login.json()
            assert login_a["user_id"] == alice_rec.user_id
            assert login_a["access_token"].startswith("memit_sess_")
            alice_sess = login_a["access_token"]

            login_b = await client.post(
                "/api/v1/auth/login",
                json={"email": "bob@example.com", "password": "Password123!"},
            )
            assert login_b.status_code == 200
            bob_sess = login_b.json()["access_token"]

            # Create personal MCP tokens for Alice and Bob.
            tok_a = await client.post(
                "/api/v1/users/me/tokens",
                headers={"Authorization": f"Bearer {alice_sess}"},
                json={"name": "alice-claude"},
            )
            assert tok_a.status_code == 201
            alice_mcp = tok_a.json()["token"]
            alice_tok_id = tok_a.json()["token_id"]
            assert alice_mcp.startswith("memit_mcp_")

            tok_b = await client.post(
                "/api/v1/users/me/tokens",
                headers={"Authorization": f"Bearer {bob_sess}"},
                json={"name": "bob-cursor"},
            )
            assert tok_b.status_code == 201
            bob_mcp = tok_b.json()["token"]

            # List personal tokens only returns metadata, never plaintext token.
            listed = await client.get(
                "/api/v1/users/me/tokens",
                headers={"Authorization": f"Bearer {alice_sess}"},
            )
            assert listed.status_code == 200
            tokens = listed.json()["tokens"]
            assert any(item["token_id"] == alice_tok_id and "token" not in item for item in tokens)

            # MCP whoami with Alice's personal MCP token recognizes admin.
            who_a = _parse_mcp_json(await _call_mcp_tool(client, "whoami", {}, token=alice_mcp))
            assert who_a["authenticated"] is True
            assert who_a["is_admin"] is True
            assert who_a["email"] == "alice@example.com"
            assert who_a["display_name"] == "Alice Admin"
            assert "admin" in who_a["roles"]

            # Alice can call list_access_rules (manage_permissions) and sees bootstrap-role-admin-all.
            rules_a = await _call_mcp_tool(client, "list_access_rules", {}, token=alice_mcp)
            assert rules_a.get("isError") is not True
            rules_payload = _parse_mcp_json(rules_a)
            assert any(r["rule_id"] == "bootstrap-role-admin-all" for r in rules_payload["rules"])

            # MCP whoami with Bob's personal MCP token recognizes non-admin user.
            who_b = _parse_mcp_json(await _call_mcp_tool(client, "whoami", {}, token=bob_mcp))
            assert who_b["authenticated"] is True
            assert who_b["is_admin"] is False
            assert who_b["email"] == "bob@example.com"

            # Bob cannot call list_access_rules.
            rules_b = await _call_mcp_tool(client, "list_access_rules", {}, token=bob_mcp)
            assert rules_b.get("isError") is True

            # Revoke Alice's MCP token; it stops authenticating.
            rev = await client.delete(
                f"/api/v1/users/me/tokens/{alice_tok_id}",
                headers={"Authorization": f"Bearer {alice_sess}"},
            )
            assert rev.status_code == 200
            me_after = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {alice_mcp}"},
            )
            assert me_after.status_code == 401
            who_revoked = _parse_mcp_json(
                await _call_mcp_tool(client, "whoami", {}, token=alice_mcp)
            )
            assert who_revoked["authenticated"] is False
            assert who_revoked["is_admin"] is False


@pytest.mark.asyncio
async def test_oidc_email_binding_auto_provisions_and_merges_with_local_users() -> None:
    """OIDC binds by verified email to existing local user, auto-provisions unknown verified emails as user, and rejects unverified emails."""
    priv, pub_jwk = _generate_rsa_jwk("kid-bind-1")
    issuer = "https://idp.example.com"
    getter = FakeOidcGetter(issuer=issuer, initial_keys=[pub_jwk])
    app, _storage, user_store = _make_app_with_users(
        issuer=issuer,
        jwk_getter=getter,
        bootstrap_admin_emails=("alice@example.com",),
    )

    def _mint_oidc(email: str, sub: str, *, email_verified: bool = True) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "iss": issuer,
                "aud": "memit-api",
                "sub": sub,
                "email": email,
                "email_verified": email_verified,
                "name": f"Name for {sub}",
                "iat": now,
                "exp": now + 300,
            },
            priv,
            algorithm="RS256",
            headers={"kid": "kid-bind-1"},
        )

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Register local admin alice@example.com first.
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "alice@example.com", "password": "Password123!"},
            )
            assert reg.status_code == 200
            alice_rec = await user_store.get_user_by_email("alice@example.com")
            assert alice_rec is not None
            alice_id = alice_rec.user_id

            # 2. Authenticate as Alice via OIDC -> binds to same user_id and admin role.
            alice_oidc = _mint_oidc("Alice@Example.com", "dex-alice-sub")
            who_alice = _parse_mcp_json(
                await _call_mcp_tool(client, "whoami", {}, token=alice_oidc)
            )
            assert who_alice["authenticated"] is True
            assert who_alice["actor_id"] == alice_id
            assert who_alice["is_admin"] is True
            assert who_alice["email"] == "alice@example.com"

            # 3. Unknown verified OIDC email auto-provisions as standard user.
            carol_oidc = _mint_oidc("Carol@Example.com", "dex-carol-sub")
            me_carol = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {carol_oidc}"},
            )
            assert me_carol.status_code == 200
            carol_user = me_carol.json()
            assert carol_user["email"] == "carol@example.com"
            assert carol_user["roles"] == ["user"]
            assert carol_user["is_admin"] is False
            assert carol_user["has_password"] is False

            # 4. Carol sets a local password and can then log in locally as the exact same user_id.
            set_pw = await client.post(
                "/api/v1/users/me/password",
                headers={"Authorization": f"Bearer {carol_oidc}"},
                json={"new_password": "CarolPassword123!"},
            )
            assert set_pw.status_code == 200
            assert set_pw.json()["has_password"] is True

            carol_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "carol@example.com", "password": "CarolPassword123!"},
            )
            assert carol_login.status_code == 200
            assert carol_login.json()["user_id"] == carol_user["user_id"]

            # 5. Unverified OIDC email is rejected (both for unknown email AND existing local email!).
            unverified_unknown = _mint_oidc("dave@example.com", "dex-dave-sub", email_verified=False)
            me_dave = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {unverified_unknown}"},
            )
            assert me_dave.status_code == 401
            assert await user_store.get_user_by_email("dave@example.com") is None

            unverified_existing = _mint_oidc(
                "alice@example.com", "dex-attacker-sub", email_verified=False
            )
            me_alice_unverified = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {unverified_existing}"},
            )
            assert me_alice_unverified.status_code == 401


@pytest.mark.asyncio
async def test_admin_user_management_and_disable_blocks_all_auth_paths() -> None:
    """Admin can create/update/disable users; disabled users are blocked across local login, personal MCP tokens, and OIDC."""
    priv, pub_jwk = _generate_rsa_jwk("kid-admin-1")
    issuer = "https://idp.example.com"
    getter = FakeOidcGetter(issuer=issuer, initial_keys=[pub_jwk])
    app, _storage, _user_store = _make_app_with_users(issuer=issuer, jwk_getter=getter)

    now = int(time.time())
    bob_oidc = jwt.encode(
        {
            "iss": issuer,
            "aud": "memit-api",
            "sub": "dex-bob-sub",
            "email": "bob@example.com",
            "email_verified": True,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-admin-1"},
    )

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg_admin = await client.post(
                "/api/v1/auth/register",
                json={"email": "admin@example.com", "password": "Password123!"},
            )
            assert reg_admin.status_code == 200
            login_admin = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.com", "password": "Password123!"},
            )
            assert login_admin.status_code == 200
            admin_sess = login_admin.json()["access_token"]

            # Admin creates Bob via /api/v1/admin/users.
            created = await client.post(
                "/api/v1/admin/users",
                headers={"Authorization": f"Bearer {admin_sess}"},
                json={
                    "email": "bob@example.com",
                    "password": "BobPassword123!",
                    "display_name": "Bob",
                    "roles": ["user"],
                },
            )
            assert created.status_code == 201
            bob_id = created.json()["user_id"]

            # Bob logs in and mints a personal MCP token.
            bob_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "bob@example.com", "password": "BobPassword123!"},
            )
            assert bob_login.status_code == 200
            bob_sess = bob_login.json()["access_token"]

            bob_tok = await client.post(
                "/api/v1/users/me/tokens",
                headers={"Authorization": f"Bearer {bob_sess}"},
                json={"name": "bob-mcp"},
            )
            bob_mcp = bob_tok.json()["token"]

            # Non-admin Bob cannot call /api/v1/admin/users.
            forbidden = await client.get(
                "/api/v1/admin/users",
                headers={"Authorization": f"Bearer {bob_sess}"},
            )
            assert forbidden.status_code == 403

            # Admin lists users and disables Bob.
            listed = await client.get(
                "/api/v1/admin/users",
                headers={"Authorization": f"Bearer {admin_sess}"},
            )
            assert listed.status_code == 200
            assert len(listed.json()["users"]) == 2

            disabled = await client.patch(
                f"/api/v1/admin/users/{bob_id}",
                headers={"Authorization": f"Bearer {admin_sess}"},
                json={"status": "disabled"},
            )
            assert disabled.status_code == 200
            assert disabled.json()["status"] == "disabled"

            # Disabled Bob is blocked on local login, personal MCP token, and OIDC.
            blocked_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "bob@example.com", "password": "BobPassword123!"},
            )
            assert blocked_login.status_code == 403

            blocked_mcp = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {bob_mcp}"},
            )
            assert blocked_mcp.status_code == 401

            blocked_oidc = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {bob_oidc}"},
            )
            assert blocked_oidc.status_code == 401
