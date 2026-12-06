"""End-to-end tests for page ownership, reader lists, and registration control.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import sys
import time
import types
from typing import Any

import httpx
import jwt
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
from tests.test_contract import make_valid_pdf_install_page  # noqa: E402
from tests.test_hardening_and_oidc import FakeOidcGetter  # noqa: E402
from tests.test_submission_pipeline import ScriptedHttpPoster, _approved_openai_body  # noqa: E402
from tests.test_user_binding_and_tokens import (  # noqa: E402
    _call_mcp_tool,
    _generate_rsa_jwk,
    _parse_mcp_json,
)
from wiki.auth import (  # noqa: E402
    ChainIdentityAdapter,
    LocalTokenIdentityAdapter,
    OidcEmailBindingIdentityAdapter,
    OidcJwksIdentityAdapter,
    RequestAuthContext,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
)
from wiki.user_service import register_local_user  # noqa: E402


def _make_app_with_reviewer(
    *, approvals: int = 20, allow_self_registration: bool = True
) -> tuple[Any, SqliteWikiStorage, SqliteUserStore]:
    """Build the ASGI app with local users and an always-approving reviewer."""
    storage = SqliteWikiStorage.in_memory()
    user_store = SqliteUserStore(storage.connection)
    poster = ScriptedHttpPoster(
        [_approved_openai_body("Approved for tests.") for _ in range(approvals)]
    )
    reviewer = OpenAiContentReviewer(
        base_url="https://llm.example.com/v1",
        model="free-power",
        api_key="test-key",
        poster=poster,
        max_retries=1,
        timeout_seconds=10.0,
    )
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([LocalTokenIdentityAdapter(user_store)]),
        storage=storage,
        email_store=SqliteEmailAssetStore(storage.connection),
        query_store=SqliteQueryStore(storage.connection),
        blobs=MemoryBlobStore(),
        reviewer=reviewer,
        trusted_ip_headers=("CF-Connecting-IP",),
        user_store=user_store,
        allow_self_registration=allow_self_registration,
    )
    return app, storage, user_store


async def _register_and_token(client: httpx.AsyncClient, email: str) -> tuple[str, str]:
    """Register a local user and mint a personal MCP token; return (user_id, token)."""
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Password123!"}
    )
    assert reg.status_code == 200, reg.text
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "Password123!"}
    )
    assert login.status_code == 200, login.text
    sess = login.json()["access_token"]
    me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {sess}"})
    assert me.status_code == 200, me.text
    user_id = me.json()["user_id"]
    tok = await client.post(
        "/api/v1/users/me/tokens",
        headers={"Authorization": f"Bearer {sess}"},
        json={"name": "cli"},
    )
    assert tok.status_code == 201, tok.text
    return user_id, tok.json()["token"]


async def _register_verified_and_token(
    client: httpx.AsyncClient, user_store: Any, email: str
) -> tuple[str, str]:
    """Register a local user, mark their email verified, and mint a personal MCP token."""
    user_id, token = await _register_and_token(client, email)
    await user_store.mark_email_verified(user_id)
    return user_id, token


def _page_for(actor_id: str, page_id: str, revision: int = 1) -> dict[str, Any]:
    """Build a valid v1 page owned by actor_id at the given revision."""
    page = make_valid_pdf_install_page()
    page["page_id"] = page_id
    page["actor_id"] = actor_id
    page["revision"] = revision
    return page


async def _submit(
    client: httpx.AsyncClient,
    page: dict[str, Any],
    token: str | None,
    *,
    base_revision: int | None = None,
    read_restricted: bool | None = None,
) -> dict[str, Any]:
    args: dict[str, Any] = {"page": page}
    if base_revision is not None:
        args["base_revision"] = base_revision
    if read_restricted is not None:
        args["read_restricted"] = read_restricted
    return _parse_mcp_json(await _call_mcp_tool(client, "submit_wiki_page", args, token=token))


async def _read(client: httpx.AsyncClient, page_id: str, token: str | None) -> dict[str, Any]:
    """Read a page over MCP; forbidden reads arrive as MCP tool errors, not JSON."""
    result = await _call_mcp_tool(client, "read_wiki_page", {"page_id": page_id}, token=token)
    if result.get("isError"):
        text = str(result["content"][0]["text"])
        status = "error"
        for candidate in ("forbidden", "not_found", "unauthenticated", "validation_failed"):
            if f"{candidate}:" in text:
                status = candidate
                break
        return {"ok": False, "status": status, "message": text}
    return _parse_mcp_json(result)


def _tool_error_text(result: dict[str, Any]) -> str:
    assert result.get("isError") is True, result
    return str(result["content"][0]["text"])


@pytest.mark.asyncio
async def test_ordinary_user_creates_restricted_page_and_keeps_access() -> None:
    """An ordinary user may create and restrict their own page; others cannot read it."""
    app, _storage, user_store = _make_app_with_reviewer()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            _admin_id, admin_tok = await _register_verified_and_token(
                client, user_store, "admin@example.com"
            )
            alice_id, alice_tok = await _register_verified_and_token(
                client, user_store, "alice@example.com"
            )
            _bob_id, bob_tok = await _register_verified_and_token(
                client, user_store, "bob@example.com"
            )

            saved = await _submit(
                client,
                _page_for(alice_id, "page-alice-secret"),
                alice_tok,
                read_restricted=True,
            )
            assert saved["ok"] is True, saved
            assert saved["status"] == "saved"
            assert saved["read_restricted"] is True

            assert (await _read(client, "page-alice-secret", alice_tok))["ok"] is True
            assert (await _read(client, "page-alice-secret", admin_tok))["ok"] is True
            bob_read = await _read(client, "page-alice-secret", bob_tok)
            assert bob_read["ok"] is False
            assert bob_read["status"] == "forbidden"
            anon_read = await _read(client, "page-alice-secret", None)
            assert anon_read["ok"] is False
            assert anon_read["status"] == "forbidden"


@pytest.mark.asyncio
async def test_non_owner_cannot_modify_or_restrict_others_page() -> None:
    """Only the creator (or admin) may edit a page or change its visibility."""
    app, _storage, user_store = _make_app_with_reviewer()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            _admin_id, _admin_tok = await _register_verified_and_token(
                client, user_store, "admin@example.com"
            )
            alice_id, alice_tok = await _register_verified_and_token(
                client, user_store, "alice@example.com"
            )
            bob_id, bob_tok = await _register_verified_and_token(
                client, user_store, "bob@example.com"
            )

            saved = await _submit(client, _page_for(alice_id, "page-alice-note"), alice_tok)
            assert saved["ok"] is True, saved

            bob_update = await _submit(
                client,
                _page_for(bob_id, "page-alice-note", revision=2),
                bob_tok,
                base_revision=1,
            )
            assert bob_update["ok"] is False
            assert bob_update["status"] == "forbidden"

            bob_restrict = await _submit(
                client,
                _page_for(bob_id, "page-alice-note", revision=2),
                bob_tok,
                base_revision=1,
                read_restricted=True,
            )
            assert bob_restrict["ok"] is False
            assert bob_restrict["status"] == "forbidden"

            # The owner may flip their own page to restricted.
            alice_restrict = await _submit(
                client,
                _page_for(alice_id, "page-alice-note", revision=2),
                alice_tok,
                base_revision=1,
                read_restricted=True,
            )
            assert alice_restrict["ok"] is True, alice_restrict
            assert alice_restrict["read_restricted"] is True
            bob_read = await _read(client, "page-alice-note", bob_tok)
            assert bob_read["ok"] is False
            assert bob_read["status"] == "forbidden"


@pytest.mark.asyncio
async def test_owner_sets_readers_and_clears_them() -> None:
    """The owner names readers by email; an empty list clears access again."""
    app, _storage, user_store = _make_app_with_reviewer()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            _admin_id, _admin_tok = await _register_verified_and_token(
                client, user_store, "admin@example.com"
            )
            alice_id, alice_tok = await _register_verified_and_token(
                client, user_store, "alice@example.com"
            )
            _bob_id, bob_tok = await _register_verified_and_token(
                client, user_store, "bob@example.com"
            )
            _carol_id, carol_tok = await _register_verified_and_token(
                client, user_store, "carol@example.com"
            )

            saved = await _submit(
                client,
                _page_for(alice_id, "page-alice-secret"),
                alice_tok,
                read_restricted=True,
            )
            assert saved["ok"] is True, saved

            set_readers = _parse_mcp_json(
                await _call_mcp_tool(
                    client,
                    "set_page_readers",
                    {"page_id": "page-alice-secret", "reader_emails": ["bob@example.com"]},
                    token=alice_tok,
                )
            )
            assert set_readers["status"] == "saved", set_readers
            assert set_readers["readers"] == ["bob@example.com"]
            assert (await _read(client, "page-alice-secret", bob_tok))["ok"] is True
            carol_read = await _read(client, "page-alice-secret", carol_tok)
            assert carol_read["ok"] is False
            assert carol_read["status"] == "forbidden"

            cleared = _parse_mcp_json(
                await _call_mcp_tool(
                    client,
                    "set_page_readers",
                    {"page_id": "page-alice-secret", "reader_emails": []},
                    token=alice_tok,
                )
            )
            assert cleared["status"] == "cleared", cleared
            bob_read = await _read(client, "page-alice-secret", bob_tok)
            assert bob_read["ok"] is False
            assert bob_read["status"] == "forbidden"

            bob_set = await _call_mcp_tool(
                client,
                "set_page_readers",
                {"page_id": "page-alice-secret", "reader_emails": ["carol@example.com"]},
                token=bob_tok,
            )
            assert "Forbidden" in _tool_error_text(bob_set)

            unknown_set = await _call_mcp_tool(
                client,
                "set_page_readers",
                {"page_id": "page-alice-secret", "reader_emails": ["nobody@example.com"]},
                token=alice_tok,
            )
            # Non-enumeration: valid-format unregistered emails return saved without leaking existence,
            # while the page stays restricted to its owner.
            assert _parse_mcp_json(unknown_set)["status"] == "saved"
            assert (await _read(client, "page-alice-secret", bob_tok))["ok"] is False

            bad_fmt = await _call_mcp_tool(
                client,
                "set_page_readers",
                {"page_id": "page-alice-secret", "reader_emails": ["not-an-email"]},
                token=alice_tok,
            )
            assert "Invalid reader email format" in _tool_error_text(bad_fmt)


@pytest.mark.asyncio
async def test_admin_transfers_ownership() -> None:
    """Admin transfers a page to another user; edit rights move with it."""
    app, _storage, user_store = _make_app_with_reviewer()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            _admin_id, admin_tok = await _register_verified_and_token(
                client, user_store, "admin@example.com"
            )
            alice_id, alice_tok = await _register_verified_and_token(
                client, user_store, "alice@example.com"
            )
            bob_id, bob_tok = await _register_verified_and_token(
                client, user_store, "bob@example.com"
            )

            saved = await _submit(client, _page_for(alice_id, "page-alice-note"), alice_tok)
            assert saved["ok"] is True, saved

            transferred = _parse_mcp_json(
                await _call_mcp_tool(
                    client,
                    "set_page_owner",
                    {"page_id": "page-alice-note", "owner_email": "bob@example.com"},
                    token=admin_tok,
                )
            )
            assert transferred["status"] == "transferred", transferred
            assert transferred["owner_actor_id"] == bob_id

            bob_update = await _submit(
                client,
                _page_for(bob_id, "page-alice-note", revision=2),
                bob_tok,
                base_revision=1,
            )
            assert bob_update["ok"] is True, bob_update

            alice_update = await _submit(
                client,
                _page_for(alice_id, "page-alice-note", revision=3),
                alice_tok,
                base_revision=2,
            )
            assert alice_update["ok"] is False
            assert alice_update["status"] == "forbidden"

            unknown_owner = await _call_mcp_tool(
                client,
                "set_page_owner",
                {"page_id": "page-alice-note", "owner_email": "nobody@example.com"},
                token=admin_tok,
            )
            assert "Unknown user email" in _tool_error_text(unknown_owner)

            bob_transfer = await _call_mcp_tool(
                client,
                "set_page_owner",
                {"page_id": "page-alice-note", "owner_email": "alice@example.com"},
                token=bob_tok,
            )
            assert "Forbidden" in _tool_error_text(bob_transfer)


@pytest.mark.asyncio
async def test_registration_toggle_blocks_local_register_and_oidc_provisioning() -> None:
    """ALLOW_SELF_REGISTRATION=false blocks local register and OIDC auto-provisioning alike."""
    app, _storage, _user_store = _make_app_with_reviewer(allow_self_registration=False)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "new@example.com", "password": "Password123!"},
            )
            assert reg.status_code == 403
            assert "Self-service registration is disabled" in reg.json()["message"]

    # OIDC: unknown emails are rejected when registration is off, existing users still bind.
    priv, pub_jwk = _generate_rsa_jwk("kid-reg-1")
    issuer = "https://idp.example.com"
    getter = FakeOidcGetter(issuer=issuer, initial_keys=[pub_jwk])
    storage = SqliteWikiStorage.in_memory()
    user_store = SqliteUserStore(storage.connection)
    oidc_raw = OidcJwksIdentityAdapter(
        issuer=issuer,
        audience="memit-api",
        jwks_url=None,
        getter=getter,
        algorithms=("RS256",),
        actor_claim="email",
        roles_claim="groups",
        provider_name="dex-oidc",
        cache_ttl_seconds=300.0,
        timeout_seconds=5.0,
    )
    adapter = OidcEmailBindingIdentityAdapter(
        oidc_adapter=oidc_raw,
        user_store=user_store,
        allow_self_registration=False,
    )

    def _mint(email: str, sub: str) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "iss": issuer,
                "aud": "memit-api",
                "sub": sub,
                "email": email,
                "email_verified": True,
                "name": f"Name for {sub}",
                "iat": now,
                "exp": now + 300,
            },
            priv,
            algorithm="RS256",
            headers={"kid": "kid-reg-1"},
        )

    unknown = await adapter.authenticate_async(
        RequestAuthContext(
            authorization_header=f"Bearer {_mint('new@example.com', 'sub-new')}",
            source_ip=None,
            headers={},
        )
    )
    assert unknown is None
    assert await user_store.get_user_by_email("new@example.com") is None

    # Pre-provision a local user through the service layer (registration on),
    # then confirm the same adapter still binds their OIDC login.
    result = await register_local_user(
        storage=storage,
        user_store=user_store,
        email="known@example.com",
        password="Password123!",
        display_name="Known",
        bootstrap_admin_emails=(),
        allow_self_registration=True,
    )
    assert result.ok is True, result.message
    known_rec = await user_store.get_user_by_email("known@example.com")
    assert known_rec is not None
    known = await adapter.authenticate_async(
        RequestAuthContext(
            authorization_header=f"Bearer {_mint('known@example.com', 'sub-known')}",
            source_ip=None,
            headers={},
        )
    )
    assert known is not None
    assert known.actor_id == known_rec.user_id
    assert "user" in known.roles


@pytest.mark.asyncio
async def test_unverified_user_cannot_write_via_mcp_until_verified() -> None:
    """Unverified local users cannot submit pages or mutate visibility via MCP."""
    app, _storage, user_store = _make_app_with_reviewer()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            uid, tok = await _register_and_token(client, "unverified@example.com")

            who_before = _parse_mcp_json(await _call_mcp_tool(client, "whoami", {}, token=tok))
            assert who_before["email_verified"] is False
            assert "verify your email address (unverified@example.com)" in who_before["verification_notice"]

            blocked_submit = await _submit(client, _page_for(uid, "page-unverified"), tok)
            assert blocked_submit["ok"] is False
            assert blocked_submit["status"] == "forbidden"
            assert "Email verification is required" in blocked_submit["message"]
            assert "verify your email address (unverified@example.com)" in blocked_submit["message"]

            blocked_readers = await _call_mcp_tool(
                client,
                "set_page_readers",
                {"page_id": "page-unverified", "reader_emails": []},
                token=tok,
            )
            readers_err = _tool_error_text(blocked_readers)
            assert "Email verification is required" in readers_err
            assert "verify your email address (unverified@example.com)" in readers_err

            await user_store.mark_email_verified(uid)

            who_after = _parse_mcp_json(await _call_mcp_tool(client, "whoami", {}, token=tok))
            assert who_after["email_verified"] is True
            assert who_after["verification_notice"] is None

            saved = await _submit(client, _page_for(uid, "page-unverified"), tok)
            assert saved["ok"] is True, saved
            assert saved["status"] == "saved"

            cleared = _parse_mcp_json(
                await _call_mcp_tool(
                    client,
                    "set_page_readers",
                    {"page_id": "page-unverified", "reader_emails": []},
                    token=tok,
                )
            )
            assert cleared["status"] == "cleared"
