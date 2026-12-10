"""End-to-end TDD tests for Stage 5 PDF email ingestion, retries, cleanup, and evidence retention.

# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import sys
import types
from email.message import EmailMessage
from typing import Any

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
from tests.test_contract import make_valid_pdf_install_page  # noqa: E402
from tests.test_submission_pipeline import (  # noqa: E402
    ScriptedHttpPoster,
    _approved_openai_body,
    _rejected_openai_body,
)
from wiki.auth import (  # noqa: E402
    AccessRule,
    Action,
    ChainIdentityAdapter,
    Principal,
    StaticTokenIdentityAdapter,
    find_page_owner_actor_ids,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
    UserRecord,
)


def _build_pdf_email(pdf_bytes: bytes) -> bytes:
    msg = EmailMessage()
    msg["Message-ID"] = "<epel-manual-20261204@motofans.club>"
    msg["From"] = "ops@motofans.club"
    msg["To"] = "wiki-ingest@motofans.club"
    msg["Subject"] = "Rocky Linux 9 EPEL installation manual (see page 7)"
    msg.set_content("Attached is the vendor PDF manual. See page 7 for EPEL installation steps.")
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename="rocky9-vendor-manual.pdf",
    )
    return msg.as_bytes()


def _build_sender_pdf_email(sender: str, message_id: str, pdf_bytes: bytes) -> bytes:
    """Build the same vendor PDF email as _build_pdf_email but from a given sender."""
    msg = EmailMessage()
    msg["Message-ID"] = message_id
    msg["From"] = sender
    msg["To"] = "wiki-ingest@motofans.club"
    msg["Subject"] = "Rocky Linux 9 EPEL installation manual (see page 7)"
    msg.set_content("Attached is the vendor PDF manual. See page 7 for EPEL installation steps.")
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename="rocky9-vendor-manual.pdf",
    )
    return msg.as_bytes()


async def _mcp_call(
    client: httpx.AsyncClient,
    name: str,
    arguments: dict[str, Any],
    token: str | None,
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token:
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


@pytest.mark.asyncio
async def test_pdf_email_rejection_correction_idempotent_submission_cleanup_and_retrieval() -> None:
    """Exercise full PDF email workflow: ingest -> reject -> correct -> retry -> clear -> retrieve."""
    agent = Principal(
        actor_id="agent-writer-1",
        authenticated=True,
        roles=frozenset({"ingest-agent"}),
        provider="static-token",
        claims={},
    )
    identity = ChainIdentityAdapter([StaticTokenIdentityAdapter({"tok-agent": agent})])
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    blobs = MemoryBlobStore()
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="agent-ingest-and-create",
            effect="allow",
            actions=frozenset({Action.READ, Action.WRITE, Action.CREATE, Action.MODIFY}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"agent-writer-1"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-04T10:00:00Z",
    )
    poster = ScriptedHttpPoster(
        [
            _rejected_openai_body(
                "$.verification[0]",
                "Missing execution output evidence.",
                "Provide actual dnf repolist observation or mark status='documented'.",
            ),
            _approved_openai_body("Verified PDF page 7 citation and documented check."),
        ]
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
        identity,
        storage,
        email_store,
        SqliteQueryStore(storage.connection),
        blobs,
        reviewer,
        ("CF-Connecting-IP",),
    )

    pdf_bytes = b"%PDF-1.4\n% Fake test manual page 7: sudo dnf install -y epel-release\n%%EOF\n"
    raw_eml = _build_pdf_email(pdf_bytes)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Ingest raw PDF email twice -> idempotent on Message-ID.
            ing1 = await client.post(
                "/api/v1/emails/ingest",
                headers={"Authorization": "Bearer tok-agent"},
                content=raw_eml,
            )
            assert ing1.status_code == 201
            ing2 = await client.post(
                "/api/v1/emails/ingest",
                headers={"Authorization": "Bearer tok-agent"},
                content=raw_eml,
            )
            assert ing2.status_code == 201
            email_id = ing1.json()["email_id"]
            assert ing2.json()["email_id"] == email_id
            pdf_asset_id = ing1.json()["attachments"][0]["asset_id"]
            raw_asset_id = ing1.json()["raw_asset_id"]

            # 2. Unauthorized caller cannot list pending emails.
            unauth = await _mcp_call(client, "list_pending_emails", {}, None)
            assert unauth["isError"] is True

            # 3. Authorized agent lists and claims pending email (repeated claim is idempotent).
            listed = await _mcp_call(client, "list_pending_emails", {}, "tok-agent")
            assert len(json.loads(listed["content"][0]["text"])["emails"]) == 1

            claim1 = await _mcp_call(client, "claim_pending_email", {"email_id": email_id}, "tok-agent")
            claim2 = await _mcp_call(client, "claim_pending_email", {"email_id": email_id}, "tok-agent")
            assert claim1["isError"] is False
            assert claim2["isError"] is False

            # Build formal page citing the exact ingested PDF asset_id on page 7!
            page = make_valid_pdf_install_page()
            page["attachments"][0]["asset_id"] = pdf_asset_id
            page["asset_blocks"][0]["asset_id"] = pdf_asset_id
            page["sources"][0]["ref"] = pdf_asset_id
            page["sources"][0]["locator"] = "page 7"

            # 4. First submission rejected by LLM review -> pending retained, clear refused!
            rej = await _mcp_call(
                client,
                "submit_from_pending_email",
                {"email_id": email_id, "idempotency_key": "idem-epel-1", "page": page},
                "tok-agent",
            )
            rej_data = json.loads(rej["content"][0]["text"])
            assert rej_data["ok"] is False
            assert rej_data["status"] == "review_rejected"

            premature_clear = await _mcp_call(
                client, "clear_pending_email", {"email_id": email_id}, "tok-agent"
            )
            assert premature_clear["isError"] is True

            # 5. Agent corrects verification to 'documented' and resubmits -> saved rev1!
            fixed_page = copy.deepcopy(page)
            fixed_page["verification"] = [
                "[documented] Run dnf repolist and check epel entry is enabled. => epel repository appears in enabled repo list. [^src-pdf-p7]"
            ]
            ok = await _mcp_call(
                client,
                "submit_from_pending_email",
                {"email_id": email_id, "idempotency_key": "idem-epel-1", "page": fixed_page},
                "tok-agent",
            )
            ok_data = json.loads(ok["content"][0]["text"])
            assert ok_data["ok"] is True
            assert ok_data["revision"] == 1

            # 6. Retried submission with same idempotency_key MUST NOT duplicate version or re-call LLM!
            calls_after_save = len(poster.calls)
            retry = await _mcp_call(
                client,
                "submit_from_pending_email",
                {"email_id": email_id, "idempotency_key": "idem-epel-1", "page": fixed_page},
                "tok-agent",
            )
            retry_data = json.loads(retry["content"][0]["text"])
            assert retry_data["ok"] is True
            assert retry_data["revision"] == 1
            assert retry_data["review"]["idempotent_replay"] is True
            assert len(poster.calls) == calls_after_save
            assert len(await storage.list_revisions("page-epel-install")) == 1

            # 7. Clear pending (and repeat clear idempotently) -> queue empty, cited PDF still retrievable!
            clr1 = await _mcp_call(client, "clear_pending_email", {"email_id": email_id}, "tok-agent")
            clr2 = await _mcp_call(client, "clear_pending_email", {"email_id": email_id}, "tok-agent")
            assert clr1["isError"] is False
            assert clr2["isError"] is False
            assert json.loads(clr1["content"][0]["text"])["status"] == "cleared"

            after_list = await _mcp_call(client, "list_pending_emails", {}, "tok-agent")
            assert json.loads(after_list["content"][0]["text"])["emails"] == []

            # 8. Public reader retrieves cited original PDF (page 7) and raw email after pending cleared!
            pdf_res = await _mcp_call(
                client,
                "get_original_asset",
                {
                    "asset_id": pdf_asset_id,
                    "citing_page_id": "page-epel-install",
                    "locator": "page 7",
                },
                None,
            )
            assert pdf_res["isError"] is False
            pdf_data = json.loads(pdf_res["content"][0]["text"])
            assert pdf_data["locator"] == "page 7"
            assert pdf_data["media_type"] == "application/pdf"
            assert base64.b64decode(pdf_data["content_base64"]) == pdf_bytes
            assert pdf_data["sha256"] == hashlib.sha256(pdf_bytes).hexdigest()

            raw_http = await client.get(
                f"/api/v1/assets/{raw_asset_id}?page_id=page-epel-install&locator=全文"
            )
            assert raw_http.status_code == 200
            assert base64.b64decode(raw_http.json()["content_base64"]) == raw_eml


@pytest.mark.asyncio
async def test_pending_email_owner_is_registered_sender_else_processing_admin() -> None:
    """Pending-email ownership: a registered sender owns the page, else the processing admin does."""
    storage = SqliteWikiStorage.in_memory()
    user_store = SqliteUserStore(storage.connection)
    email_store = SqliteEmailAssetStore(storage.connection)
    blobs = MemoryBlobStore()
    admin = Principal(
        actor_id="admin-1",
        authenticated=True,
        roles=frozenset({"admin"}),
        provider="static-token",
        claims={},
    )
    identity = ChainIdentityAdapter([StaticTokenIdentityAdapter({"tok-admin": admin})])
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="admin-ingest-and-create",
            effect="allow",
            actions=frozenset({Action.READ, Action.WRITE, Action.CREATE, Action.MODIFY}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"admin-1"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-04T10:00:00Z",
    )
    poster = ScriptedHttpPoster(
        [_approved_openai_body("Approved for tests.") for _ in range(4)]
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
        identity,
        storage,
        email_store,
        SqliteQueryStore(storage.connection),
        blobs,
        reviewer,
        ("CF-Connecting-IP",),
        user_store=user_store,
    )
    sender = UserRecord(
        user_id="user-sender-1",
        email="sender@motofans.club",
        display_name="Sender",
        password_hash=None,
        roles=frozenset({"user"}),
        status="active",
        created_at="2026-12-05T10:00:00Z",
        updated_at="2026-12-05T10:00:00Z",
    )
    await user_store.create_user(sender)

    pdf_bytes = b"%PDF-1.4\n% Fake test manual page 7: sudo dnf install -y epel-release\n%%EOF\n"

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Case A: the sender is a registered user -> the sender owns the new page.
            raw_a = _build_sender_pdf_email(
                "sender@motofans.club", "<sender-owned-20261205@motofans.club>", pdf_bytes
            )
            ing_a = await client.post(
                "/api/v1/emails/ingest",
                headers={"Authorization": "Bearer tok-admin"},
                content=raw_a,
            )
            assert ing_a.status_code == 201
            email_a = ing_a.json()["email_id"]
            pdf_a = ing_a.json()["attachments"][0]["asset_id"]
            page_a = make_valid_pdf_install_page()
            page_a["page_id"] = "page-sender-owned"
            page_a["actor_id"] = "admin-1"
            page_a["attachments"][0]["asset_id"] = pdf_a
            page_a["asset_blocks"][0]["asset_id"] = pdf_a
            page_a["sources"][0]["ref"] = pdf_a
            page_a["sources"][0]["locator"] = "page 7"
            ok_a = await _mcp_call(
                client,
                "submit_from_pending_email",
                {"email_id": email_a, "idempotency_key": "idem-owner-a", "page": page_a},
                "tok-admin",
            )
            ok_a_data = json.loads(ok_a["content"][0]["text"])
            assert ok_a_data["ok"] is True
            assert ok_a_data["revision"] == 1
            rules_a = await storage.list_access_rules()
            assert find_page_owner_actor_ids(rules_a, "page-sender-owned") == frozenset(
                {"user-sender-1"}
            )
            state_a = await storage.get_page_state("page-sender-owned")
            assert state_a is not None
            assert state_a.latest_payload["actor_id"] == "admin-1"

            # Case B: the sender is not registered -> the processing admin owns the new page.
            raw_b = _build_sender_pdf_email(
                "stranger@motofans.club", "<admin-owned-20261205@motofans.club>", pdf_bytes
            )
            ing_b = await client.post(
                "/api/v1/emails/ingest",
                headers={"Authorization": "Bearer tok-admin"},
                content=raw_b,
            )
            assert ing_b.status_code == 201
            email_b = ing_b.json()["email_id"]
            pdf_b = ing_b.json()["attachments"][0]["asset_id"]
            page_b = make_valid_pdf_install_page()
            page_b["page_id"] = "page-admin-owned"
            page_b["actor_id"] = "admin-1"
            page_b["attachments"][0]["asset_id"] = pdf_b
            page_b["asset_blocks"][0]["asset_id"] = pdf_b
            page_b["sources"][0]["ref"] = pdf_b
            page_b["sources"][0]["locator"] = "page 7"
            ok_b = await _mcp_call(
                client,
                "submit_from_pending_email",
                {"email_id": email_b, "idempotency_key": "idem-owner-b", "page": page_b,
                 "confirm_new_page": True},
                "tok-admin",
            )
            ok_b_data = json.loads(ok_b["content"][0]["text"])
            assert ok_b_data["ok"] is True
            assert ok_b_data["revision"] == 1
            rules_b = await storage.list_access_rules()
            assert find_page_owner_actor_ids(rules_b, "page-admin-owned") == frozenset(
                {"admin-1"}
            )

            # Case C: forged From: header targeting a registered user MUST NOT steal ownership;
            # envelope_from ("stranger@motofans.club") wins over From: ("sender@motofans.club").
            from wiki.email_ingest import ingest_raw_email

            raw_forged = _build_sender_pdf_email(
                "sender@motofans.club", "<forged-from-20261205@motofans.club>", pdf_bytes
            )
            pending_c = await ingest_raw_email(
                email_store=email_store,
                blobs=blobs,
                raw_eml=raw_forged,
                envelope_from="stranger@motofans.club",
                envelope_to="wiki@motofans.club",
                allowed_senders=("@motofans.club",),
            )
            assert pending_c.sender == "stranger@motofans.club"
            pdf_c = pending_c.attachments[0]["asset_id"]
            page_c = make_valid_pdf_install_page()
            page_c["page_id"] = "page-forged-from-check"
            page_c["actor_id"] = "admin-1"
            page_c["attachments"][0]["asset_id"] = pdf_c
            page_c["asset_blocks"][0]["asset_id"] = pdf_c
            page_c["sources"][0]["ref"] = pdf_c
            page_c["sources"][0]["locator"] = "page 7"
            ok_c = await _mcp_call(
                client,
                "submit_from_pending_email",
                {"email_id": pending_c.email_id, "idempotency_key": "idem-owner-c", "page": page_c,
                 "confirm_new_page": True},
                "tok-admin",
            )
            ok_c_data = json.loads(ok_c["content"][0]["text"])
            assert ok_c_data["ok"] is True
            rules_c = await storage.list_access_rules()
            assert find_page_owner_actor_ids(rules_c, "page-forged-from-check") == frozenset(
                {"admin-1"}
            )
