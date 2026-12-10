"""Tests for /dash user dashboard and MCP OAuth 2.0 authorization flow.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import base64
import hashlib
import sqlite3
import sys
import types
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest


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
from wiki.auth import ChainIdentityAdapter, LocalTokenIdentityAdapter  # noqa: E402
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    D1UserStore,
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
)
from wiki.storage.bootstrap import ensure_sqlite_schema  # noqa: E402


class _NoopPoster:
    async def post_json(
        self, url: str, headers: Any, payload: dict[str, Any], timeout_seconds: float
    ) -> dict[str, Any]:
        return {"choices": [{"message": {"content": '{"approved": true, "issues": []}'}}]}


def _build_test_app() -> tuple[Any, SqliteUserStore]:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    ensure_sqlite_schema(conn)
    storage = SqliteWikiStorage(conn)
    email_store = SqliteEmailAssetStore(conn)
    query_store = SqliteQueryStore(conn)
    user_store = SqliteUserStore(conn)
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([LocalTokenIdentityAdapter(user_store)]),
        storage=storage,
        email_store=email_store,
        query_store=query_store,
        blobs=MemoryBlobStore(),
        reviewer=OpenAiContentReviewer(
            base_url="https://example.invalid/v1",
            api_key="test-key",
            model="test-model",
            max_retries=1,
            timeout_seconds=5.0,
            poster=_NoopPoster(),
        ),
        trusted_ip_headers=("CF-Connecting-IP",),
        user_store=user_store,
        allow_self_registration=True,
        public_base_url="https://wiki.example.test",
    )
    return app, user_store


@pytest.mark.asyncio
async def test_dash_and_oauth_metadata_endpoints() -> None:
    app, _ = _build_test_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://wiki.example.test") as client:
        dash_zh = await client.get("/dash?lang=zh")
        assert dash_zh.status_code == 200
        assert "Memit 用户中心" in dash_zh.text
        assert "Cloud MCP OAuth" in dash_zh.text

        dash_en = await client.get("/dash?lang=en")
        assert dash_en.status_code == 200
        assert "Memit Dashboard" in dash_en.text
        assert "sideNav" not in dash_en.text

        admin_en = await client.get("/admin?lang=en")
        assert admin_en.status_code == 200
        assert "sideNav" not in admin_en.text
        assert 'id="section-oauth"' in admin_en.text
        assert "Cloud MCP OAuth Clients" in admin_en.text

        admin_zh = await client.get("/admin?lang=zh")
        assert admin_zh.status_code == 200
        assert 'id="section-oauth"' in admin_zh.text
        assert "Cloud MCP OAuth 客户端" in admin_zh.text

        landing = await client.get("/", headers={"Accept": "text/html"})
        assert landing.status_code == 200
        assert 'href="/dash"' in landing.text
        assert 'href="/admin"' not in landing.text

        prm = await client.get("/.well-known/oauth-protected-resource")
        assert prm.status_code == 200
        assert prm.json()["resource"] == "https://wiki.example.test/mcp"
        assert prm.json()["authorization_servers"] == ["https://wiki.example.test"]

        asm = await client.get("/.well-known/oauth-authorization-server")
        assert asm.status_code == 200
        asm_json = asm.json()
        assert asm_json["authorization_endpoint"] == "https://wiki.example.test/oauth/authorize"
        assert asm_json["token_endpoint"] == "https://wiki.example.test/oauth/token"
        assert asm_json["registration_endpoint"] == "https://wiki.example.test/oauth/register"


@pytest.mark.asyncio
async def test_non_admin_user_oauth_client_and_confidential_gemini_flow() -> None:
    app, _ = _build_test_app()
    transport = httpx.ASGITransport(app=app)
    gemini_redirect = "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-test123"

    async with httpx.AsyncClient(
        transport=transport, base_url="https://wiki.example.test", follow_redirects=False
    ) as client:
        # First user (admin) + second user (regular non-admin user)
        r1 = await client.post(
            "/api/v1/auth/register",
            json={"email": "admin@example.com", "password": "StrongPassword!123", "display_name": "Admin"},
        )
        assert r1.status_code == 200
        r2 = await client.post(
            "/api/v1/auth/register",
            json={"email": "alice@example.com", "password": "AlicePassword!123", "display_name": "Alice"},
        )
        assert r2.status_code == 200

        login_alice = await client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "AlicePassword!123"},
        )
        assert login_alice.status_code == 200
        alice_session = login_alice.json()["access_token"]
        assert login_alice.json()["roles"] == ["user"]

        login_admin = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.com", "password": "StrongPassword!123"},
        )
        admin_session = login_admin.json()["access_token"]

        # Alice (non-admin) creates her own OAuth client
        create_resp = await client.post(
            "/api/v1/users/me/oauth-clients",
            headers={"Authorization": f"Bearer {alice_session}"},
            json={"client_name": "Alice Gemini", "redirect_uris_text": gemini_redirect},
        )
        assert create_resp.status_code == 201
        created = create_resp.json()
        client_id = created["client_id"]
        client_secret = created["client_secret"]
        assert client_id.startswith("memit_cid_")
        assert client_secret.startswith("memit_csec_")

        # Unregistered redirect_uri is rejected
        bad_auth = await client.get(
            "/oauth/authorize",
            params={
                "client_id": client_id,
                "redirect_uri": "https://evil.example/callback",
                "response_type": "code",
            },
        )
        assert bad_auth.status_code == 400

        # Valid authorize page renders
        good_auth = await client.get(
            "/oauth/authorize",
            params={
                "client_id": client_id,
                "redirect_uri": gemini_redirect,
                "response_type": "code",
                "state": "xyz123",
                "scope": "mcp",
            },
        )
        assert good_auth.status_code == 200
        assert "Alice Gemini" in good_auth.text

        # Wrong password rejected
        wrong_pw = await client.post(
            "/oauth/authorize",
            data={
                "client_id": client_id,
                "redirect_uri": gemini_redirect,
                "response_type": "code",
                "state": "xyz123",
                "scope": "mcp",
                "email": "alice@example.com",
                "password": "WrongPassword!999",
            },
        )
        assert wrong_pw.status_code == 401

        # Valid login redirects with authorization code + state
        ok_auth = await client.post(
            "/oauth/authorize",
            data={
                "client_id": client_id,
                "redirect_uri": gemini_redirect,
                "response_type": "code",
                "state": "xyz123",
                "scope": "mcp",
                "email": "alice@example.com",
                "password": "AlicePassword!123",
            },
        )
        assert ok_auth.status_code == 302
        location = ok_auth.headers["location"]
        parsed = urlparse(location)
        qs = parse_qs(parsed.query)
        assert parsed.scheme == "https"
        assert parsed.netloc == "oauth-redirect.googleusercontent.com"
        assert qs["state"] == ["xyz123"]
        code = qs["code"][0]

        # Wrong client_secret rejected
        bad_tok = await client.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": gemini_redirect,
                "client_id": client_id,
                "client_secret": "wrong-secret",
            },
        )
        assert bad_tok.status_code == 401

        # Valid exchange via HTTP Basic Auth
        basic_creds = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode("ascii")
        tok_resp = await client.post(
            "/oauth/token",
            headers={"Authorization": f"Basic {basic_creds}"},
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": gemini_redirect,
            },
        )
        assert tok_resp.status_code == 200
        tok_json = tok_resp.json()
        assert tok_json["token_type"] == "Bearer"
        assert tok_json["access_token"].startswith("memit_mcp_")

        # Code replay is rejected
        replay = await client.post(
            "/oauth/token",
            headers={"Authorization": f"Basic {basic_creds}"},
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": gemini_redirect,
            },
        )
        assert replay.status_code == 400

        # Issued access_token authenticates as Alice
        me_resp = await client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {tok_json['access_token']}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == "alice@example.com"

        # Another non-admin user cannot revoke Alice's client (admin can, owner can)
        r3 = await client.post(
            "/api/v1/auth/register",
            json={"email": "bob@example.com", "password": "BobPassword!1234", "display_name": "Bob"},
        )
        assert r3.status_code == 200
        bob_session = (
            await client.post(
                "/api/v1/auth/login",
                json={"email": "bob@example.com", "password": "BobPassword!1234"},
            )
        ).json()["access_token"]
        bob_del = await client.delete(
            f"/api/v1/users/me/oauth-clients/{client_id}",
            headers={"Authorization": f"Bearer {bob_session}"},
        )
        assert bob_del.status_code == 404

        alice_del = await client.delete(
            f"/api/v1/users/me/oauth-clients/{client_id}",
            headers={"Authorization": f"Bearer {alice_session}"},
        )
        assert alice_del.status_code == 200
        assert admin_session


@pytest.mark.asyncio
async def test_dynamic_registration_and_pkce_s256_flow() -> None:
    app, _ = _build_test_app()
    transport = httpx.ASGITransport(app=app)
    local_redirect = "http://127.0.0.1:49152/callback"
    verifier = "test-pkce-verifier-with-sufficient-length-123456"
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )

    async with httpx.AsyncClient(
        transport=transport, base_url="https://wiki.example.test", follow_redirects=False
    ) as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": "u1@example.com", "password": "UserPassword!123", "display_name": "U1"},
        )
        reg = await client.post(
            "/oauth/register",
            json={"client_name": "Cursor Local", "redirect_uris": [local_redirect]},
        )
        assert reg.status_code == 201
        cid = reg.json()["client_id"]

        # Public client requires PKCE
        no_pkce = await client.get(
            "/oauth/authorize",
            params={"client_id": cid, "redirect_uri": local_redirect, "response_type": "code"},
        )
        assert no_pkce.status_code == 400

        ok_auth = await client.post(
            "/oauth/authorize",
            data={
                "client_id": cid,
                "redirect_uri": local_redirect,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "email": "u1@example.com",
                "password": "UserPassword!123",
            },
        )
        assert ok_auth.status_code == 302
        code = parse_qs(urlparse(ok_auth.headers["location"]).query)["code"][0]

        bad_pkce = await client.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": local_redirect,
                "client_id": cid,
                "code_verifier": "wrong-verifier",
            },
        )
        assert bad_pkce.status_code == 400

        # New code for valid PKCE exchange
        ok_auth2 = await client.post(
            "/oauth/authorize",
            data={
                "client_id": cid,
                "redirect_uri": local_redirect,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "email": "u1@example.com",
                "password": "UserPassword!123",
            },
        )
        code2 = parse_qs(urlparse(ok_auth2.headers["location"]).query)["code"][0]
        good_pkce = await client.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code2,
                "redirect_uri": local_redirect,
                "client_id": cid,
                "code_verifier": verifier,
            },
        )
        assert good_pkce.status_code == 200
        assert good_pkce.json()["access_token"].startswith("memit_mcp_")


@pytest.mark.asyncio
async def test_d1_user_store_auto_bootstraps_oauth_tables_on_existing_db() -> None:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE users (
            user_id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
            password_hash TEXT, roles_json TEXT NOT NULL, status TEXT NOT NULL,
            email_verified INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )"""
    )
    conn.commit()

    class _FakePrepared:
        def __init__(self, sql: str) -> None:
            self._sql = sql
            self._params: tuple[Any, ...] = ()

        def bind(self, *params: Any) -> _FakePrepared:
            self._params = params
            return self

        async def all(self) -> Any:
            rows = [dict(r) for r in conn.execute(self._sql, self._params).fetchall()]
            return types.SimpleNamespace(results=rows)

        async def first(self) -> Any:
            row = conn.execute(self._sql, self._params).fetchone()
            return dict(row) if row is not None else None

        async def run(self) -> Any:
            cur = conn.execute(self._sql, self._params)
            conn.commit()
            return types.SimpleNamespace(meta=types.SimpleNamespace(changes=cur.rowcount))

    class _FakeD1:
        def prepare(self, sql: str) -> _FakePrepared:
            return _FakePrepared(sql)

        async def batch(self, stmts: list[_FakePrepared]) -> None:
            for s in stmts:
                conn.execute(s._sql, s._params)
            conn.commit()

    store = D1UserStore(_FakeD1())
    assert await store.list_oauth_clients_for_user("user-1", False) == []
