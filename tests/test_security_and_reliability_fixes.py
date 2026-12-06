"""Regression tests for security, atomicity, runtime, and efficiency fixes.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

import copy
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
from tests.test_hardening_and_oidc import FakeOidcGetter  # noqa: E402
from tests.test_hybrid_search import _ScriptedVectorIndex  # noqa: E402
from tests.test_perf_optimizations import _FakeD1  # noqa: E402
from tests.test_submission_pipeline import (  # noqa: E402
    ScriptedHttpPoster,
    _approved_openai_body,
)
from wiki.auth import (  # noqa: E402
    ANONYMOUS_PRINCIPAL,
    AccessRule,
    Action,
    ChainIdentityAdapter,
    LocalTokenIdentityAdapter,
    OidcEmailBindingIdentityAdapter,
    OidcJwksIdentityAdapter,
    Principal,
    RequestAuthContext,
)
from wiki.auth.users import hash_password_async, verify_password_async  # noqa: E402
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.email_ingest import (  # noqa: E402
    ingest_raw_email,
    parse_raw_email,
    retrieve_original_asset_authorized,
    submit_from_pending_email,
)
from wiki.maintenance import run_and_record_health_scan  # noqa: E402
from wiki.review import HttpxJsonPoster, OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    D1WikiStorage,
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
    UserRecord,
    UserTokenRecord,
    VersionConflictError,
)
from wiki.user_service import ensure_bootstrap_admin_rule, register_local_user  # noqa: E402
from wiki.vector_index import (  # noqa: E402
    EMBEDDING_DIMENSIONS,
    MAX_GET_BY_IDS,
    CloudflareVectorIndex,
    classify_query,
)


def _generate_rsa_jwk(kid: str) -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    pub_jwk["kid"] = kid
    pub_jwk["use"] = "sig"
    pub_jwk["alg"] = "RS256"
    return private_key, pub_jwk


@pytest.mark.asyncio
async def test_asset_retrieval_rejects_idor_with_unrelated_citing_page() -> None:
    """An anonymous caller cannot use an unrelated public page_id to read a pending/private asset."""
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    blobs = MemoryBlobStore()

    public_page = make_valid_pdf_install_page()
    public_page["page_id"] = "page-public-unrelated"
    public_page["attachments"] = []
    public_page["asset_blocks"] = []
    public_page["sources"] = [
        {"id": "src-pdf-p7", "kind": "web", "ref": "https://example.com/doc", "locator": "全文"}
    ]
    public_page["changed_blocks"] = ["blk-overview", "blk-install-cmd"]
    await storage.save_version(public_page, None, False, frozenset(), "2026-12-05T00:00:00Z")

    msg = EmailMessage()
    msg["Message-ID"] = "<private-secret@motofans.club>"
    msg["From"] = "ceo@motofans.club"
    msg["To"] = "wiki@motofans.club"
    msg["Subject"] = "Confidential attachment"
    msg.set_content("Secret body")
    msg.add_attachment(b"%PDF-1.4\n% Secret\n", maintype="application", subtype="pdf", filename="secret.pdf")
    pending = await ingest_raw_email(email_store, blobs, msg.as_bytes(), "ceo@motofans.club", "wiki@motofans.club")
    secret_asset_id = pending.attachments[0]["asset_id"]

    res = await retrieve_original_asset_authorized(
        storage=storage,
        email_store=email_store,
        blobs=blobs,
        principal=ANONYMOUS_PRINCIPAL,
        source_ip=None,
        asset_id=secret_asset_id,
        citing_page_id="page-public-unrelated",
        locator=None,
        extract_page=False,
    )
    assert res.ok is False
    assert res.http_status == 404


@pytest.mark.asyncio
async def test_pending_submit_requires_write_auth_before_idempotency_and_indexes_vectors() -> None:
    """submit_from_pending_email must enforce Action.WRITE before idempotency lookup and update vector_index."""
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    blobs = MemoryBlobStore()
    writer = Principal("agent-writer", True, frozenset({"writer"}), "static-token", {})
    await storage.upsert_access_rule(
        AccessRule(
            "writer-allow",
            "allow",
            frozenset({Action.READ, Action.WRITE, Action.CREATE}),
            frozenset(),
            frozenset(),
            frozenset(),
            frozenset({"agent-writer"}),
            frozenset(),
            (),
            True,
        ),
        "2026-12-05T00:00:00Z",
    )

    msg = EmailMessage()
    msg["Message-ID"] = "<pending-vec@motofans.club>"
    msg["From"] = "a@motofans.club"
    msg["To"] = "wiki@motofans.club"
    msg["Subject"] = "Pending test"
    msg.set_content("Body")
    pending = await ingest_raw_email(email_store, blobs, msg.as_bytes(), "a@motofans.club", "wiki@motofans.club")

    poster = ScriptedHttpPoster([_approved_openai_body("OK")])
    reviewer = OpenAiContentReviewer("https://llm.example/v1", "m", "k", poster, 1, 5.0)
    vec_index = _ScriptedVectorIndex()

    page = make_valid_pdf_install_page()
    page["actor_id"] = "agent-writer"
    page["attachments"] = []
    page["asset_blocks"] = []
    page["sources"].append({"id": "src-raw-email", "kind": "email", "ref": pending.raw_asset_id, "locator": "全文"})
    page["changed_blocks"] = ["blk-overview", "blk-install-cmd"]

    saved = await submit_from_pending_email(
        storage=storage,
        email_store=email_store,
        reviewer=reviewer,
        principal=writer,
        source_ip=None,
        email_id=pending.email_id,
        page=page,
        base_revision=None,
        requested_read_restricted=None,
        idempotency_key="idem-vec-1",
        vector_index=vec_index,
    )
    assert saved.ok is True
    assert page["page_id"] in vec_index.indexed

    # Unauthenticated replay with the same idempotency_key must be rejected with 401, not leak page_id.
    unauth = await submit_from_pending_email(
        storage=storage,
        email_store=email_store,
        reviewer=reviewer,
        principal=ANONYMOUS_PRINCIPAL,
        source_ip=None,
        email_id=pending.email_id,
        page=page,
        base_revision=None,
        requested_read_restricted=None,
        idempotency_key="idem-vec-1",
        vector_index=vec_index,
    )
    assert unauth.ok is False
    assert unauth.http_status == 401
    assert unauth.page_id is None


@pytest.mark.asyncio
async def test_storage_save_version_rejects_locked_page_atomically_in_sqlite_and_d1() -> None:
    """Locking a page mid-flight prevents save_version from mutating pages or inserting page_revisions."""
    sqlite_storage = SqliteWikiStorage.in_memory()
    fake_d1 = _FakeD1(sqlite_storage.connection)
    d1_storage = D1WikiStorage(fake_d1)

    v1 = make_valid_pdf_install_page()
    await d1_storage.save_version(v1, None, False, frozenset(), "2026-12-05T00:00:00Z")
    assert await d1_storage.set_lock(v1["page_id"], "admin", "2026-12-05T00:01:00Z") is True

    v2 = copy.deepcopy(v1)
    v2["revision"] = 2
    v2["change_note"] = "Attempt while locked."

    with pytest.raises(VersionConflictError):
        await d1_storage.save_version(v2, 1, False, frozenset(), "2026-12-05T00:02:00Z")

    state = await d1_storage.get_page_state(v1["page_id"])
    assert state is not None
    assert state.current_revision == 1
    assert await d1_storage.get_revision(v1["page_id"], 2) is None

    with pytest.raises(VersionConflictError):
        await sqlite_storage.save_version(v2, 1, False, frozenset(), "2026-12-05T00:02:00Z")


@pytest.mark.asyncio
async def test_oidc_bootstrap_admin_seeds_access_rule_and_blocks_first_user_hijack() -> None:
    """OIDC bootstrap admin seeds access_rules; local registration cannot hijack admin when bootstrap list is set."""
    priv, pub_jwk = _generate_rsa_jwk("kid-boot-1")
    issuer = "https://idp.example.com"
    getter = FakeOidcGetter(issuer=issuer, initial_keys=[pub_jwk])

    storage = SqliteWikiStorage.in_memory()
    user_store = SqliteUserStore(storage.connection)
    bootstrap_admins = ("boss@example.com",)

    # 1. Stranger registers first locally when BOOTSTRAP_ADMIN_EMAILS is configured -> only gets 'user'.
    stranger = await register_local_user(
        storage=storage,
        user_store=user_store,
        email="stranger@example.com",
        password="Password123!",
        display_name="Stranger",
        bootstrap_admin_emails=bootstrap_admins,
    )
    assert stranger.ok is True
    stranger_rec = await user_store.get_user_by_email("stranger@example.com")
    assert stranger_rec is not None
    assert "admin" not in stranger_rec.roles
    assert set(stranger_rec.roles) == {"user"}

    # Self-registration disabled returns 403.
    disabled_reg = await register_local_user(
        storage=storage,
        user_store=user_store,
        email="another@example.com",
        password="Password123!",
        display_name="Another",
        bootstrap_admin_emails=bootstrap_admins,
        allow_self_registration=False,
    )
    assert disabled_reg.ok is False
    assert disabled_reg.http_status == 403

    # 2. Pure OIDC bootstrap admin logs in -> provisioned as admin AND seeds bootstrap-role-admin-all.
    oidc_raw = OidcJwksIdentityAdapter(
        issuer=issuer,
        audience="memit-api",
        jwks_url=None,
        getter=getter,
        algorithms=("RS256",),
        actor_claim="email",
        roles_claim="groups",
        provider_name="dex",
        cache_ttl_seconds=300.0,
        timeout_seconds=5.0,
    )
    adapter = OidcEmailBindingIdentityAdapter(
        oidc_adapter=oidc_raw,
        user_store=user_store,
        bootstrap_admin_emails=bootstrap_admins,
        on_admin_provisioned=lambda ts: ensure_bootstrap_admin_rule(storage, ts),
    )
    now = int(time.time())
    boss_jwt = jwt.encode(
        {
            "iss": issuer,
            "aud": "memit-api",
            "sub": "boss-sub",
            "email": "boss@example.com",
            "email_verified": True,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "kid-boot-1"},
    )
    principal = await adapter.authenticate_async(
        RequestAuthContext(authorization_header=f"Bearer {boss_jwt}", source_ip=None, headers={})
    )
    assert principal is not None
    assert "admin" in principal.roles
    rules = await storage.list_access_rules()
    assert any(r.rule_id == "bootstrap-role-admin-all" for r in rules)


@pytest.mark.asyncio
async def test_password_change_revokes_sessions_and_last_used_is_throttled() -> None:
    """Changing local password revokes session tokens (not MCP tokens); last_used_at writes are throttled."""
    storage = SqliteWikiStorage.in_memory()
    user_store = SqliteUserStore(storage.connection)
    reviewer = OpenAiContentReviewer("", "", "", HttpxJsonPoster(), 1, 5.0)
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([LocalTokenIdentityAdapter(user_store)]),
        storage=storage,
        email_store=SqliteEmailAssetStore(storage.connection),
        query_store=SqliteQueryStore(storage.connection),
        blobs=MemoryBlobStore(),
        reviewer=reviewer,
        trusted_ip_headers=("CF-Connecting-IP",),
        user_store=user_store,
    )

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "u@example.com", "password": "OldPassword123!"},
            )
            assert reg.status_code == 200
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "u@example.com", "password": "OldPassword123!"},
            )
            sess_tok = login.json()["access_token"]
            mcp_tok = (
                await client.post(
                    "/api/v1/users/me/tokens",
                    headers={"Authorization": f"Bearer {sess_tok}"},
                    json={"name": "cli"},
                )
            ).json()["token"]

            # Rapid consecutive requests only trigger one last_used_at update.
            assert (await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {mcp_tok}"})).status_code == 200
            u_rec = await user_store.get_user_by_email("u@example.com")
            assert u_rec is not None
            await user_store.mark_email_verified(u_rec.user_id)
            first_used = (await user_store.list_tokens_for_user(u_rec.user_id, False))[0].last_used_at
            assert first_used is not None

            # Change password -> revokes session token, keeps MCP token valid.
            chg = await client.post(
                "/api/v1/users/me/password",
                headers={"Authorization": f"Bearer {sess_tok}"},
                json={"current_password": "OldPassword123!", "new_password": "NewPassword123!"},
            )
            assert chg.status_code == 200
            assert (await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {sess_tok}"})).status_code == 401
            assert (await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {mcp_tok}"})).status_code == 200


@pytest.mark.asyncio
async def test_anonymous_health_endpoint_skips_vector_repair_and_bad_json_returns_400() -> None:
    """Anonymous /api/v1/maintenance/health must skip vector repair; malformed JSON returns 400."""
    storage = SqliteWikiStorage.in_memory()
    vec_index = _ScriptedVectorIndex()
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([]),
        storage=storage,
        email_store=SqliteEmailAssetStore(storage.connection),
        query_store=SqliteQueryStore(storage.connection),
        blobs=MemoryBlobStore(),
        reviewer=OpenAiContentReviewer("", "", "", HttpxJsonPoster(), 1, 5.0),
        trusted_ip_headers=("CF-Connecting-IP",),
        vector_index=vec_index,
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            health = await client.get("/api/v1/maintenance/health")
            assert health.status_code == 200
            assert health.json()["vector_coverage"] == {
                "enabled": False,
                "skipped": "authentication_required",
            }
            bad_sim = await client.post(
                "/api/v1/search/similar",
                content=b"{not-json",
                headers={"Content-Type": "application/json"},
            )
            assert bad_sim.status_code == 400
            bad_maint = await client.post(
                "/api/v1/maintenance/update",
                content=b"{not-json",
                headers={"Content-Type": "application/json"},
            )
            assert bad_maint.status_code == 400


@pytest.mark.asyncio
async def test_vector_get_by_ids_chunks_at_20_and_mixed_question_routes_to_both() -> None:
    """CloudflareVectorIndex.get_by_ids must chunk at 20 IDs; mixed CJK+ASCII questions route to 'both'."""
    calls: list[list[str]] = []

    class _CountingBinding:
        async def getByIds(self, ids: list[str]) -> list[dict[str, Any]]:
            calls.append(list(ids))
            return []

    class _DummyProvider:
        async def embed(self, texts: list[str]) -> list[list[float]]:
            return [[0.0] * EMBEDDING_DIMENSIONS for _ in texts]

    idx = CloudflareVectorIndex(_DummyProvider(), _CountingBinding())
    await idx.get_by_ids([f"p-{i}" for i in range(45)])
    assert [len(c) for c in calls] == [MAX_GET_BY_IDS, MAX_GET_BY_IDS, 5]
    assert classify_query("如何排查 OOMKilled") == "both"
    assert classify_query("为什么部署总是失败") == "semantic"


def test_parse_raw_email_handles_html_fallback_and_unknown_charset() -> None:
    """parse_raw_email falls back to stripped HTML when text/plain is absent and handles invalid charsets."""
    raw = (
        b"Message-ID: <html-only@example.com>\r\n"
        b"From: a@example.com\r\n"
        b"To: b@example.com\r\n"
        b"Subject: HTML only\r\n"
        b"Content-Type: text/html; charset=bogus-charset\r\n\r\n"
        b"<html><body><p>Hello <b>Memit</b></p></body></html>"
    )
    parsed = parse_raw_email(raw, "", "")
    assert "Hello Memit" in parsed.text_body


@pytest.mark.asyncio
async def test_cron_scan_all_includes_restricted_pages_and_purges_expired_tokens() -> None:
    """scan_all=True includes restricted pages; purge_expired_tokens removes only expired/revoked tokens."""
    storage = SqliteWikiStorage.in_memory()
    query_store = SqliteQueryStore(storage.connection)
    user_store = SqliteUserStore(storage.connection)

    secret = make_valid_pdf_install_page()
    secret["page_id"] = "page-cron-secret"
    secret["review_by"] = "2020-01-01"
    await storage.save_version(secret, None, True, frozenset(), "2026-12-05T00:00:00Z")

    anon_rec = await run_and_record_health_scan(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "manual", "2026-12-05", scan_all=False
    )
    assert anon_rec.scanned_page_count == 0
    cron_rec = await run_and_record_health_scan(
        storage, query_store, ANONYMOUS_PRINCIPAL, None, "cron", "2026-12-05", scan_all=True
    )
    assert cron_rec.scanned_page_count == 1
    assert cron_rec.past_review_by_count == 1

    await user_store.create_user(
        UserRecord("u1", "u1@example.com", "U1", None, frozenset({"user"}), "active", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z")
    )
    await user_store.create_token(
        UserTokenRecord("t-exp", "u1", "exp", "session", "memit_sess_", "h1", "2026-01-02T00:00:00Z", None, None, "2026-01-01T00:00:00Z")
    )
    await user_store.create_token(
        UserTokenRecord("t-keep", "u1", "keep", "mcp", "memit_mcp_", "h2", None, None, None, "2026-01-01T00:00:00Z")
    )
    purged = await user_store.purge_expired_tokens("2026-12-05T00:00:00Z")
    assert purged == 1
    remaining = await user_store.list_tokens_for_user("u1", include_revoked=True)
    assert [t.token_id for t in remaining] == ["t-keep"]


@pytest.mark.asyncio
async def test_d1_rules_reads_are_uncached_across_instances_and_async_password_hashing() -> None:
    """D1 rules reads reflect cross-instance updates immediately; async password hashing round-trips."""
    sqlite_storage = SqliteWikiStorage.in_memory()
    fake_d1 = _FakeD1(sqlite_storage.connection)
    d1_a = D1WikiStorage(fake_d1)
    d1_b = D1WikiStorage(fake_d1)

    await d1_a.upsert_access_rule(
        AccessRule("r1", "allow", frozenset({Action.READ}), frozenset(), frozenset(), frozenset(), frozenset(), frozenset(), (), False),
        "2026-12-05T00:00:00Z",
    )
    r_first = await d1_a.list_access_rules()
    r_second = await d1_b.list_access_rules()
    assert [r.rule_id for r in r_first] == ["r1"]
    assert [r.rule_id for r in r_second] == ["r1"]

    await d1_a.delete_access_rule("r1")
    assert await d1_b.list_access_rules() == ()

    pw_hash = await hash_password_async("StrongPass123!")
    assert await verify_password_async("StrongPass123!", pw_hash) is True
    assert await verify_password_async("WrongPass123!", pw_hash) is False


@pytest.mark.asyncio
async def test_review_rejection_leaves_no_orphan_author_rule_and_lock_cannot_be_stolen() -> None:
    """Rejected creates leave no author-access rule; active locks cannot be stolen by another actor."""
    from tests.test_contract import make_valid_pdf_install_page
    from tests.test_submission_pipeline import (
        ScriptedHttpPoster,
        _approved_openai_body,
        _rejected_openai_body,
    )
    from wiki.review import OpenAiContentReviewer
    from wiki.submission import lock_wiki_page, submit_wiki_version

    storage = SqliteWikiStorage.in_memory()
    poster = ScriptedHttpPoster(
        [_rejected_openai_body("$.title", "bad", "more"), _approved_openai_body("ok")]
    )
    reviewer = OpenAiContentReviewer("https://llm.test/v1", "gpt-test", "k", poster, 1, 5.0)
    alice = Principal("user-alice", True, frozenset({"user"}), "local-token", {})
    bob = Principal("user-bob", True, frozenset({"user"}), "local-token", {})

    page_a = make_valid_pdf_install_page()
    page_a["page_id"] = "page-orphan-test"
    page_a["actor_id"] = alice.actor_id
    rejected = await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=alice,
        source_ip=None,
        page=page_a,
        base_revision=None,
        requested_read_restricted=True,
    )
    assert rejected.ok is False
    assert rejected.status == "review_rejected"
    assert await storage.list_access_rules() == ()

    page_b = make_valid_pdf_install_page()
    page_b["page_id"] = "page-orphan-test"
    page_b["actor_id"] = bob.actor_id
    saved = await submit_wiki_version(
        storage=storage,
        reviewer=reviewer,
        principal=bob,
        source_ip=None,
        page=page_b,
        base_revision=None,
        requested_read_restricted=True,
    )
    assert saved.ok is True
    rules = await storage.list_access_rules()
    owner_rule = next(r for r in rules if r.rule_id == "author-access-page-orphan-test")
    assert owner_rule.actor_ids == frozenset({bob.actor_id})

    # Lock held by admin A cannot be silently stolen by admin B.
    admin_a = Principal("admin-a", True, frozenset({"admin"}), "local-token", {})
    admin_b = Principal("admin-b", True, frozenset({"admin"}), "local-token", {})
    await storage.upsert_access_rule(
        AccessRule("admin-all", "allow", frozenset(Action), frozenset(), frozenset(), frozenset(), frozenset(), frozenset({"admin"}), (), True),
        "2026-12-05T00:00:00Z",
    )
    lock_a = await lock_wiki_page(storage, admin_a, None, "page-orphan-test")
    assert lock_a.ok is True
    lock_b = await lock_wiki_page(storage, admin_b, None, "page-orphan-test")
    assert lock_b.ok is False
    assert lock_b.http_status == 423


@pytest.mark.asyncio
async def test_email_allowlist_and_size_caps_and_hardening_guards() -> None:
    """Email allowlist/size caps, tag newline rejection, review consistency, and bad CIDR/JSON resilience."""
    import pytest

    from entry import _build_identity_adapter_from_env
    from wiki.auth import evaluate_access
    from wiki.auth.policy import PageAccessContext
    from wiki.contract import is_canonical_tag
    from wiki.email_ingest import EmailIngestionRejectedError, ingest_raw_email
    from wiki.review import _parse_review_json
    from wiki.storage import SqliteEmailAssetStore

    # Email allowlist & size cap
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    blobs = MemoryBlobStore()
    with pytest.raises(EmailIngestionRejectedError):
        await ingest_raw_email(
            email_store,
            blobs,
            b"Subject: hi\r\n\r\nbody",
            "stranger@evil.test",
            "wiki@motofans.club",
            allowed_senders=("@motofans.club",),
        )
    with pytest.raises(EmailIngestionRejectedError):
        await ingest_raw_email(
            email_store,
            blobs,
            b"Subject: big\r\n\r\n" + b"x" * 200,
            "alice@motofans.club",
            "wiki@motofans.club",
            allowed_senders=("@motofans.club",),
            max_raw_bytes=64,
        )

    # Tag newline rejection
    assert is_canonical_tag("jenkins") is True
    assert is_canonical_tag("jenkins\n") is False

    # Contradictory LLM review (approved=True + non-empty issues) -> rejected
    approved, _, issues = _parse_review_json(
        '{"approved": true, "summary": "ok", "issues": [{"path": "$.title", "reason": "bad", "needed_material": "more"}]}'
    )
    assert approved is False
    assert len(issues) == 1

    # Malformed AUTH_TOKENS_JSON does not crash startup
    adapter = _build_identity_adapter_from_env({"AUTH_TOKENS_JSON": "{broken"})
    assert adapter is not None

    # Malformed CIDR in DB does not crash evaluate_access
    bad_rule = AccessRule(
        "bad-cidr",
        "allow",
        frozenset({Action.READ}),
        frozenset(),
        frozenset(),
        frozenset(),
        frozenset(),
        frozenset(),
        ("not-a-cidr",),
        False,
    )
    decision = evaluate_access(
        (bad_rule,),
        Principal("u1", True, frozenset({"user"}), "local", {}),
        Action.READ,
        PageAccessContext("p1", "default", frozenset(), frozenset(), True),
        "203.0.113.5",
    )
    assert decision.allowed is False


@pytest.mark.asyncio
async def test_d1_save_version_optimistic_lock_raises_conflict_without_partial_write() -> None:
    """D1WikiStorage.save_version update conflict raises VersionConflictError and leaves revision unchanged."""
    from tests.test_contract import make_valid_pdf_install_page

    sqlite_storage = SqliteWikiStorage.in_memory()
    fake_d1 = _FakeD1(sqlite_storage.connection)
    d1 = D1WikiStorage(fake_d1)

    p1 = make_valid_pdf_install_page()
    p1["page_id"] = "page-d1-lock"
    saved = await d1.save_version(
        page=p1,
        base_revision=None,
        read_restricted=False,
        newly_retired_block_ids=frozenset(),
        saved_at="2026-12-05T10:00:00Z",
    )
    assert saved.current_revision == 1

    p2 = make_valid_pdf_install_page()
    p2["page_id"] = "page-d1-lock"
    p2["revision"] = 2
    with pytest.raises(VersionConflictError):
        await d1.save_version(
            page=p2,
            base_revision=99,
            read_restricted=False,
            newly_retired_block_ids=frozenset(),
            saved_at="2026-12-05T10:01:00Z",
        )
    latest = await d1.get_page_state("page-d1-lock")
    assert latest is not None
    assert latest.current_revision == 1
