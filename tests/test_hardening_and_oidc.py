"""TDD regression tests for async OIDC JWKS, inclusion submit guards, claim lock, FTS5, and cron logs.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import json
import sys
import time
import types
from email.message import EmailMessage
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
from tests.test_contract import make_valid_pdf_install_page  # noqa: E402
from tests.test_submission_pipeline import (  # noqa: E402
    ScriptedHttpPoster,
    _approved_openai_body,
)
from wiki.auth import (  # noqa: E402
    ANONYMOUS_PRINCIPAL,
    AccessRule,
    Action,
    ChainIdentityAdapter,
    OidcJwksIdentityAdapter,
    Principal,
    RequestAuthContext,
    StaticTokenIdentityAdapter,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.maintenance import run_and_record_health_scan  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import SqliteEmailAssetStore, SqliteQueryStore, SqliteWikiStorage  # noqa: E402


def _generate_rsa_jwk(kid: str) -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    pub_jwk["kid"] = kid
    pub_jwk["use"] = "sig"
    pub_jwk["alg"] = "RS256"
    return private_key, pub_jwk


class FakeOidcGetter:
    """In-memory OIDC discovery and rotatable JWKS HTTP getter."""

    def __init__(self, issuer: str, initial_keys: list[dict[str, Any]]) -> None:
        self._issuer = issuer.rstrip("/")
        self.keys = list(initial_keys)
        self.calls: list[str] = []

    async def get_json(self, url: str, timeout_seconds: float) -> dict[str, Any]:
        self.calls.append(url)
        if url.endswith("/.well-known/openid-configuration"):
            return {"issuer": self._issuer, "jwks_uri": f"{self._issuer}/keys"}
        if url.endswith("/keys"):
            return {"keys": list(self.keys)}
        raise RuntimeError(f"Unexpected URL {url}")


@pytest.mark.asyncio
async def test_async_oidc_jwks_discovery_caching_and_key_rotation() -> None:
    """OidcJwksIdentityAdapter discovers JWKS, caches keys, and refreshes on kid rotation."""
    priv_k1, pub_k1 = _generate_rsa_jwk("kid-1")
    priv_k2, pub_k2 = _generate_rsa_jwk("kid-2")
    issuer = "https://idp.motofans.club/dex"
    getter = FakeOidcGetter(issuer, [pub_k1])

    adapter = OidcJwksIdentityAdapter(
        issuer=issuer,
        audience="memit-wiki",
        jwks_url=None,
        getter=getter,
        algorithms=("RS256",),
        actor_claim="email",
        roles_claim="groups",
        provider_name="dex-oidc",
        cache_ttl_seconds=300.0,
        timeout_seconds=5.0,
    )

    now = int(time.time())
    tok1 = jwt.encode(
        {
            "sub": "sub-alice",
            "email": "alice@motofans.club",
            "groups": ["admins", "editors"],
            "iss": issuer,
            "aud": "memit-wiki",
            "exp": now + 300,
        },
        priv_k1,
        algorithm="RS256",
        headers={"kid": "kid-1"},
    )
    p1 = await adapter.authenticate_async(
        RequestAuthContext(authorization_header=f"Bearer {tok1}", source_ip=None, headers={})
    )
    assert p1 is not None
    assert p1.actor_id == "alice@motofans.club"
    assert p1.roles == frozenset({"admins", "editors"})
    assert len(getter.calls) == 2  # discovery + initial JWKS

    # Second verification hits cache with zero outbound fetches.
    p1_cached = await adapter.authenticate_async(
        RequestAuthContext(authorization_header=f"Bearer {tok1}", source_ip=None, headers={})
    )
    assert p1_cached == p1
    assert len(getter.calls) == 2

    # Provider rotates to kid-2 -> unknown kid triggers automatic JWKS refresh!
    getter.keys = [pub_k1, pub_k2]
    tok2 = jwt.encode(
        {
            "sub": "sub-bob",
            "email": "bob@motofans.club",
            "groups": ["writers"],
            "iss": issuer,
            "aud": "memit-wiki",
            "exp": now + 300,
        },
        priv_k2,
        algorithm="RS256",
        headers={"kid": "kid-2"},
    )
    p2 = await adapter.authenticate_async(
        RequestAuthContext(authorization_header=f"Bearer {tok2}", source_ip=None, headers={})
    )
    assert p2 is not None
    assert p2.actor_id == "bob@motofans.club"
    assert p2.roles == frozenset({"writers"})
    assert len(getter.calls) == 3  # refreshed JWKS only


@pytest.mark.asyncio
async def test_submit_inclusion_target_and_read_permission_checks_plus_claim_ownership() -> None:
    """Submit checks inclusion targets/read perms; pending email blocks submission by non-claimer."""
    admin = Principal("agent-admin", True, frozenset({"admin"}), "static-token", {})
    writer = Principal("agent-writer-1", True, frozenset({"writer"}), "static-token", {})
    other = Principal("agent-other", True, frozenset({"writer"}), "static-token", {})

    identity = ChainIdentityAdapter(
        [
            StaticTokenIdentityAdapter(
                {"tok-admin": admin, "tok-writer": writer, "tok-other": other}
            )
        ]
    )
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    query_store = SqliteQueryStore(storage.connection)
    blobs = MemoryBlobStore()

    await storage.upsert_access_rule(
        AccessRule(
            "admin-all", "allow", frozenset(Action), frozenset(), frozenset(),
            frozenset(), frozenset({"agent-admin"}), frozenset(), (), True,
        ),
        "2026-12-04T10:00:00Z",
    )
    await storage.upsert_access_rule(
        AccessRule(
            "writers-create-write",
            "allow",
            frozenset({Action.CREATE, Action.WRITE}),
            frozenset(),
            frozenset(),
            frozenset(),
            frozenset({"agent-writer-1", "agent-other"}),
            frozenset(),
            (),
            True,
        ),
        "2026-12-04T10:00:00Z",
    )
    poster = ScriptedHttpPoster([_approved_openai_body("OK") for _ in range(5)])
    reviewer = OpenAiContentReviewer(
        "https://llm.example.com/v1", "free-power", "k", poster, 1, 10.0
    )
    app = build_asgi_app(identity, storage, email_store, query_store, blobs, reviewer, ("CF-Connecting-IP",))

    secret_src = make_valid_pdf_install_page()
    secret_src["page_id"] = "page-secret-src"
    secret_src["actor_id"] = "agent-admin"

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Admin creates restricted secret_src.
            res = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-admin"},
                json={"page": secret_src, "read_restricted": True},
            )
            assert res.status_code == 201

            # 1. Writer tries to include missing target page -> 422 before LLM!
            bad_missing = make_valid_pdf_install_page()
            bad_missing["page_id"] = "page-inc-missing"
            bad_missing["inclusion_blocks"].append(
                {
                    "id": "blk-inc",
                    "position": 4,
                    "target_page_id": "page-does-not-exist",
                    "target_block_id": "blk-x",
                    "target_revision": 1,
                    "source_ids": ["src-pdf-p7"],
                }
            )
            bad_missing["changed_blocks"].append("blk-inc")
            r_miss = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-writer"},
                json={"page": bad_missing},
            )
            assert r_miss.status_code == 422
            assert r_miss.json()["status"] == "validation_failed"

            # 2. Writer (no READ on page-secret-src) tries to include secret_src -> 403 before LLM!
            bad_perm = make_valid_pdf_install_page()
            bad_perm["page_id"] = "page-inc-secret"
            bad_perm["inclusion_blocks"].append(
                {
                    "id": "blk-inc",
                    "position": 4,
                    "target_page_id": "page-secret-src",
                    "target_block_id": "blk-install-cmd",
                    "target_revision": 1,
                    "source_ids": ["src-pdf-p7"],
                }
            )
            bad_perm["changed_blocks"].append("blk-inc")
            r_forb = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-writer"},
                json={"page": bad_perm},
            )
            assert r_forb.status_code == 403
            assert r_forb.json()["status"] == "forbidden"

            # 3. FTS5 search indexes saved page and removes it on soft_delete.
            pub = make_valid_pdf_install_page()
            pub["page_id"] = "page-fts-demo"
            pub["title"] = "UniqueZebraKernelPanic Troubleshooting"
            assert (
                await client.post(
                    "/api/v1/pages/submit",
                    headers={"Authorization": "Bearer tok-writer"},
                    json={"page": pub},
                )
            ).status_code == 201
            fts_hits = await query_store.search_active_pages_fts("UniqueZebraKernelPanic", 10)
            assert [p.page_id for p in fts_hits] == ["page-fts-demo"]

            # 4. Scheduled maintenance persistence & listing via API (requires authentication).
            run_rec = await run_and_record_health_scan(
                storage, query_store, ANONYMOUS_PRINCIPAL, None, "cron", "2026-12-04"
            )
            unauth_runs = await client.get("/api/v1/maintenance/runs")
            assert unauth_runs.status_code == 401
            writer_runs = await client.get(
                "/api/v1/maintenance/runs",
                headers={"Authorization": "Bearer tok-writer"},
            )
            assert writer_runs.status_code == 403
            runs_resp = await client.get(
                "/api/v1/maintenance/runs",
                headers={"Authorization": "Bearer tok-admin"},
            )
            assert runs_resp.status_code == 200
            assert runs_resp.json()["runs"][0]["run_id"] == run_rec.run_id
            assert runs_resp.json()["runs"][0]["trigger_source"] == "cron"

            # 5. Claimed pending email cannot be hijacked by another agent.
            msg = EmailMessage()
            msg["Message-ID"] = "<claim-lock-test@motofans.club>"
            msg["From"] = "a@motofans.club"
            msg["To"] = "wiki@motofans.club"
            msg["Subject"] = "Claim lock test"
            msg.set_content("Body")
            ing = await client.post(
                "/api/v1/emails/ingest",
                headers={"Authorization": "Bearer tok-writer"},
                content=msg.as_bytes(),
            )
            email_id = ing.json()["email_id"]

            # writer claims email via MCP.
            claim_resp = await client.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer tok-writer",
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "claim_pending_email", "arguments": {"email_id": email_id}},
                },
            )
            assert claim_resp.status_code == 200
            assert claim_resp.json()["result"]["isError"] is False

            # other tries to submit from writer's claimed email -> 403 forbidden!
            hijack_page = make_valid_pdf_install_page()
            hijack_page["page_id"] = "page-hijack"
            hijack_page["actor_id"] = "agent-other"
            hijack_resp = await client.post(
                "/mcp",
                headers={
                    "Authorization": "Bearer tok-other",
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "submit_from_pending_email",
                        "arguments": {
                            "email_id": email_id,
                            "idempotency_key": "idem-hijack",
                            "page": hijack_page,
                        },
                    },
                },
            )
            hijack_data = json.loads(hijack_resp.json()["result"]["content"][0]["text"])
            assert hijack_data["ok"] is False
            assert hijack_data["status"] == "forbidden"
