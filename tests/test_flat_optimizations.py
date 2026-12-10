"""TDD regression tests for flat-first optimizations: projection, diff, source lookup, impact, and PDF page extraction.

# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
# [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import sys
import types
from email.message import EmailMessage
from typing import Any

import httpx
import pytest
from pypdf import PdfReader, PdfWriter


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
    AccessRule,
    Action,
    ChainIdentityAdapter,
    Principal,
    StaticTokenIdentityAdapter,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.pdf_extract import extract_pdf_pages, parse_page_locator  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import SqliteEmailAssetStore, SqliteQueryStore, SqliteWikiStorage  # noqa: E402


def _make_multipage_pdf(page_count: int) -> bytes:
    """Create a real valid multi-page PDF in memory using pypdf."""
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_parse_page_locator_and_single_page_pdf_extraction() -> None:
    """Locator parser handles English/Chinese/range formats and extracts standalone valid PDF."""
    assert parse_page_locator("page 7") == (7, 7)
    assert parse_page_locator("第7页") == (7, 7)
    assert parse_page_locator("pages 7-9") == (7, 9)
    assert parse_page_locator("p. 2-4") == (2, 4)
    assert parse_page_locator("全文") is None

    pdf_bytes = _make_multipage_pdf(10)
    extracted = extract_pdf_pages(pdf_bytes, "page 7")
    assert extracted.start_page == 7
    assert extracted.end_page == 7
    assert extracted.total_pages == 10

    parsed_out = PdfReader(io.BytesIO(extracted.extracted_pdf_bytes))
    assert len(parsed_out.pages) == 1

    with pytest.raises(ValueError, match="exceeds PDF page count"):
        extract_pdf_pages(pdf_bytes, "page 99")


@pytest.mark.asyncio
async def test_flat_projection_revision_diff_source_reverse_lookup_impact_and_pdf_extract() -> None:
    """Verify projection, revision diff, page_sources reverse lookup, 4D impact, and live PDF page extract."""
    admin = Principal("agent-writer-1", True, frozenset({"admin"}), "static-token", {})
    identity = ChainIdentityAdapter([StaticTokenIdentityAdapter({"tok-admin": admin})])
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    query_store = SqliteQueryStore(storage.connection)
    blobs = MemoryBlobStore()

    await storage.upsert_access_rule(
        AccessRule(
            "admin-all",
            "allow",
            frozenset(Action),
            frozenset(),
            frozenset(),
            frozenset(),
            frozenset({"agent-writer-1"}),
            frozenset(),
            (),
            True,
        ),
        "2026-12-04T10:00:00Z",
    )
    poster = ScriptedHttpPoster([_approved_openai_body("OK") for _ in range(8)])
    reviewer = OpenAiContentReviewer(
        "https://llm.example.com/v1", "free-power", "k", poster, 1, 10.0
    )
    app = build_asgi_app(identity, storage, email_store, query_store, blobs, reviewer, ("CF-Connecting-IP",))

    real_pdf = _make_multipage_pdf(10)
    msg = EmailMessage()
    msg["Message-ID"] = "<pdf-10pages-opt@motofans.club>"
    msg["From"] = "ops@motofans.club"
    msg["To"] = "wiki@motofans.club"
    msg["Subject"] = "10-page manual PDF"
    msg.set_content("See page 7.")
    msg.add_attachment(real_pdf, maintype="application", subtype="pdf", filename="manual-10p.pdf")

    mcp_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            h_admin = {"Authorization": "Bearer tok-admin"}

            # 1. Ingest real 10-page PDF email.
            ing = await client.post("/api/v1/emails/ingest", headers=h_admin, content=msg.as_bytes())
            assert ing.status_code == 201
            pdf_asset_id = ing.json()["attachments"][0]["asset_id"]

            # 2. Submit base page rev1 citing pdf_asset_id page 7, then update rev2!
            base_v1 = make_valid_pdf_install_page()
            base_v1["page_id"] = "page-base-epel"
            base_v1["tags"] = ["epel", "rocky-linux-9", "jenkins"]
            base_v1["attachments"][0]["asset_id"] = pdf_asset_id
            base_v1["asset_blocks"][0]["asset_id"] = pdf_asset_id
            base_v1["sources"][0]["ref"] = pdf_asset_id
            base_v1["sources"][0]["locator"] = "page 7"
            base_v1["relations"] = []
            assert (await client.post("/api/v1/pages/submit", headers=h_admin, json={"page": base_v1})).status_code == 201

            base_v2 = copy.deepcopy(base_v1)
            base_v2["revision"] = 2
            base_v2["update_reason"] = "新资料"
            base_v2["change_note"] = "Added jdk tag and refined install command."
            base_v2["tags"] = ["epel", "rocky-linux-9", "jenkins", "jdk"]
            base_v2["code_blocks"][0]["code"] = "sudo dnf install -y epel-release && sudo dnf makecache"
            base_v2["asset_blocks"] = []
            base_v2["changed_blocks"] = ["blk-install-cmd", "blk-pdf-asset"]
            assert (
                await client.post(
                    "/api/v1/pages/submit",
                    headers=h_admin,
                    json={"page": base_v2, "base_revision": 1},
                )
            ).status_code == 200

            # 3. Flat field projection read (HTTP + invalid field rejection).
            proj = await client.get("/api/v1/pages/page-base-epel?fields=title,tags,review_by")
            assert proj.status_code == 200
            assert set(proj.json()["page"].keys()) == {"title", "tags", "review_by"}
            assert proj.json()["projected_fields"] == ["title", "tags", "review_by"]

            bad_proj = await client.get("/api/v1/pages/page-base-epel?fields=title,nonexistent_col")
            assert bad_proj.status_code == 422

            # 4. Flat revision diff (rev1 -> rev2).
            diff_resp = await client.get("/api/v1/pages/page-base-epel/diff?from=1&to=2")
            assert diff_resp.status_code == 200
            diff_data = diff_resp.json()
            assert diff_data["added_tags"] == ["jdk"]
            assert diff_data["removed_tags"] == []
            assert diff_data["modified_blocks"] == ["blk-install-cmd"]
            assert diff_data["removed_blocks"] == ["blk-pdf-asset"]
            assert "tags" in diff_data["changed_fields"]

            # 5. Submit dependent public page & restricted secret page citing same PDF and base page!
            dep = make_valid_pdf_install_page()
            dep["page_id"] = "page-dep-guide"
            dep["tags"] = ["jenkins", "rocky-linux-9"]
            dep["attachments"][0]["asset_id"] = pdf_asset_id
            dep["asset_blocks"][0]["asset_id"] = pdf_asset_id
            dep["sources"][0]["ref"] = pdf_asset_id
            dep["sources"][0]["locator"] = "page 7"
            dep["relations"] = ["depends_on:page-base-epel"]
            dep["inclusion_blocks"].append(
                {
                    "id": "blk-inc-base",
                    "position": 4,
                    "target_page_id": "page-base-epel",
                    "target_block_id": "blk-install-cmd",
                    "target_revision": 2,
                    "source_ids": ["src-pdf-p7"],
                }
            )
            dep["changed_blocks"].append("blk-inc-base")
            assert (await client.post("/api/v1/pages/submit", headers=h_admin, json={"page": dep, "confirm_new_page": True})).status_code == 201

            secret_dep = copy.deepcopy(dep)
            secret_dep["page_id"] = "page-secret-dep"
            assert (
                await client.post(
                    "/api/v1/pages/submit",
                    headers=h_admin,
                    json={"page": secret_dep, "read_restricted": True, "confirm_new_page": True},
                )
            ).status_code == 201

            # 6. Reverse source lookup via page_sources index (respects read permissions!).
            src_anon = (
                await client.get(f"/api/v1/sources/pages?ref={pdf_asset_id}&locator=page+7")
            ).json()
            assert {p["page_id"] for p in src_anon["pages"]} == {"page-base-epel", "page-dep-guide"}

            src_admin = (
                await client.get(
                    f"/api/v1/sources/pages?ref={pdf_asset_id}&locator=page+7", headers=h_admin
                )
            ).json()
            assert len(src_admin["pages"]) == 3

            # 7. 4-dimensional cross-page impact analysis via HTTP & MCP (respects read permissions!).
            imp_anon = (await client.get("/api/v1/pages/page-base-epel/impact")).json()
            assert imp_anon["total_impacted_page_count"] == 1
            assert imp_anon["impacted_page_ids"] == ["page-dep-guide"]
            assert imp_anon["citing_inclusion_pages"][0]["target_block_ids"] == ["blk-install-cmd"]
            assert imp_anon["inbound_relation_pages"][0]["relation_types"] == ["depends_on"]
            assert set(imp_anon["shared_tag_pages"][0]["shared_tags"]) == {"jenkins", "rocky-linux-9"}
            assert pdf_asset_id in imp_anon["shared_source_pages"][0]["shared_source_refs"]

            imp_admin = (await client.get("/api/v1/pages/page-base-epel/impact", headers=h_admin)).json()
            assert imp_admin["total_impacted_page_count"] == 2

            # 8. Real single-page PDF extraction via MCP get_original_asset(..., extract_page=True)!
            pdf_mcp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "get_original_asset",
                        "arguments": {
                            "asset_id": pdf_asset_id,
                            "citing_page_id": "page-base-epel",
                            "locator": "page 7",
                            "extract_page": True,
                        },
                    },
                },
            )
            assert pdf_mcp.status_code == 200
            pdf_out = json.loads(pdf_mcp.json()["result"]["content"][0]["text"])
            assert pdf_out["extracted"] is True
            assert pdf_out["extracted_pages"] == [7]
            assert pdf_out["original_page_count"] == 10
            assert pdf_out["original_sha256"] == hashlib.sha256(real_pdf).hexdigest()
            single_page_bytes = base64.b64decode(pdf_out["content_base64"])
            assert len(PdfReader(io.BytesIO(single_page_bytes)).pages) == 1
            assert len(single_page_bytes) < len(real_pdf)

            # Out-of-range page request fails explicitly with 422.
            bad_page_resp = await client.get(
                f"/api/v1/assets/{pdf_asset_id}?page_id=page-base-epel&locator=page+99&extract_page=true"
            )
            assert bad_page_resp.status_code == 422
            assert bad_page_resp.json()["status"] == "pdf_extract_failed"
