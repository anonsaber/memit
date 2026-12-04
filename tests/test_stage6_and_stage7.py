"""End-to-end TDD tests for Stage 6 (fragments, history, search, graph) and Stage 7 (maintenance).

# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
# [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
"""

from __future__ import annotations

import copy
import sys
import types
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
)
from wiki.auth import (  # noqa: E402
    AccessRule,
    Action,
    ChainIdentityAdapter,
    Principal,
    StaticTokenIdentityAdapter,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import SqliteEmailAssetStore, SqliteQueryStore, SqliteWikiStorage  # noqa: E402


async def _make_env(approval_count: int) -> tuple[Any, SqliteWikiStorage]:
    admin = Principal(
        actor_id="agent-writer-1",
        authenticated=True,
        roles=frozenset({"admin"}),
        provider="static-token",
        claims={},
    )
    maint = Principal(
        actor_id="agent-maint-1",
        authenticated=True,
        roles=frozenset({"maintenance"}),
        provider="static-token",
        claims={},
    )
    identity = ChainIdentityAdapter(
        [StaticTokenIdentityAdapter({"tok-admin": admin, "tok-maint": maint})]
    )
    storage = SqliteWikiStorage.in_memory()
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="admin-all",
            effect="allow",
            actions=frozenset(Action),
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
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="maint-modify-only",
            effect="allow",
            actions=frozenset({Action.READ, Action.MODIFY}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"agent-maint-1"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-04T10:00:00Z",
    )
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="restrict-secret-tag",
            effect="restrict_read",
            actions=frozenset({Action.READ}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset({"confidential"}),
            actor_ids=frozenset(),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=False,
        ),
        "2026-12-04T10:00:00Z",
    )
    poster = ScriptedHttpPoster([_approved_openai_body("Approved.") for _ in range(approval_count)])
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
        SqliteEmailAssetStore(storage.connection),
        SqliteQueryStore(storage.connection),
        MemoryBlobStore(),
        reviewer,
        ("CF-Connecting-IP",),
    )
    return app, storage


@pytest.mark.asyncio
async def test_fragment_resolution_historical_views_missing_anchors_and_conflicts() -> None:
    """Current view follows updated source & reports conflicts/missing anchors; historical stays pinned."""
    app, _ = await _make_env(approval_count=8)

    # Source page: EPEL base command (rev1).
    source_v1 = make_valid_pdf_install_page()
    source_v1["page_id"] = "page-epel-base"
    source_v1["title"] = "EPEL Base Installation Snippet"

    # Citing page: includes blk-install-cmd from page-epel-base rev1.
    guide_v1 = make_valid_pdf_install_page()
    guide_v1["page_id"] = "page-nginx-guide"
    guide_v1["title"] = "Install Nginx Using EPEL on Rocky Linux 9"
    guide_v1["blocks"].append(
        {
            "id": "blk-inc-epel",
            "kind": "inclusion",
            "source_ids": ["src-pdf-p7"],
            "value": {"page_id": "page-epel-base", "block_id": "blk-install-cmd", "revision": 1},
        }
    )
    guide_v1["changed_blocks"].append("blk-inc-epel")
    guide_v1["relations"] = [{"type": "depends_on", "page_id": "page-epel-base"}]

    # Guide rev2 (so rev1 becomes a true historical view!).
    guide_v2 = copy.deepcopy(guide_v1)
    guide_v2["revision"] = 2
    guide_v2["update_reason"] = "新资料"
    guide_v2["change_note"] = "Minor title clarification."
    guide_v2["changed_blocks"] = ["blk-overview"]

    # Source rev2: updates blk-install-cmd text AND changes OS to Rocky Linux 10.x (applicability conflict!).
    source_v2 = copy.deepcopy(source_v1)
    source_v2["revision"] = 2
    source_v2["update_reason"] = "环境变化"
    source_v2["change_note"] = "Updated command for Rocky Linux 10."
    source_v2["environments"] = [
        {"dimension": "os", "value": "Rocky Linux 10.x", "source_ids": ["src-pdf-p7"]}
    ]
    source_v2["blocks"][1]["value"]["code"] = "sudo dnf install -y epel-next-release"
    source_v2["changed_blocks"] = ["blk-install-cmd"]

    # Source rev3: removes blk-install-cmd anchor completely.
    source_v3 = copy.deepcopy(source_v2)
    source_v3["revision"] = 3
    source_v3["update_reason"] = "纠错"
    source_v3["change_note"] = "Retired old install block."
    source_v3["steps"] = []
    source_v3["claims"] = []
    source_v3["blocks"] = [b for b in source_v3["blocks"] if b["id"] != "blk-install-cmd"]
    source_v3["changed_blocks"] = ["blk-install-cmd"]

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            h = {"Authorization": "Bearer tok-admin"}
            assert (await client.post("/api/v1/pages/submit", headers=h, json={"page": source_v1})).status_code == 201
            assert (await client.post("/api/v1/pages/submit", headers=h, json={"page": guide_v1})).status_code == 201
            assert (
                await client.post("/api/v1/pages/submit", headers=h, json={"page": guide_v2, "base_revision": 1})
            ).status_code == 200
            assert (
                await client.post("/api/v1/pages/submit", headers=h, json={"page": source_v2, "base_revision": 1})
            ).status_code == 200

            # Current view of guide_v2 follows source_v2 AND reports applicability_conflict!
            curr = (await client.get("/api/v1/pages/page-nginx-guide")).json()
            inc_curr = curr["resolved_inclusions"][0]
            assert inc_curr["status"] == "applicability_conflict"
            assert inc_curr["resolved_revision"] == 2
            assert inc_curr["resolved_block"]["value"]["code"] == "sudo dnf install -y epel-next-release"

            # Historical view of guide rev1 preserves pinned source_v1!
            hist = (await client.get("/api/v1/pages/page-nginx-guide?revision=1")).json()
            assert hist["is_historical_view"] is True
            inc_hist = hist["resolved_inclusions"][0]
            assert inc_hist["status"] == "resolved"
            assert inc_hist["resolved_revision"] == 1
            assert inc_hist["resolved_block"]["value"]["code"] == "sudo dnf install -y epel-release"

            # After source_v3 removes anchor: current view reports missing_anchor, historical still works!
            assert (
                await client.post("/api/v1/pages/submit", headers=h, json={"page": source_v3, "base_revision": 2})
            ).status_code == 200

            curr_after = (await client.get("/api/v1/pages/page-nginx-guide")).json()
            assert curr_after["resolved_inclusions"][0]["status"] == "missing_anchor"

            hist_after = (await client.get("/api/v1/pages/page-nginx-guide?revision=1")).json()
            assert hist_after["resolved_inclusions"][0]["status"] == "resolved"
            assert hist_after["resolved_inclusions"][0]["resolved_revision"] == 1


@pytest.mark.asyncio
async def test_permission_aware_search_similarity_graph_and_unattended_maintenance() -> None:
    """Search, similarity, graph, and maintenance enforce read/permission boundaries and evidence rules."""
    app, _ = await _make_env(approval_count=8)

    public_page = make_valid_pdf_install_page()
    public_page["page_id"] = "page-dns-troubleshoot"
    public_page["title"] = "Fix DNS Resolution Timeout in CoreDNS"
    public_page["page_kind"] = "排障"
    public_page["symptoms"] = [
        {"text": "Pod DNS lookup times out intermittently with SERVFAIL.", "source_ids": ["src-pdf-p7"]}
    ]
    public_page["error_messages"] = [
        {"text": "i/o timeout reading 10.96.0.10:53", "source_ids": ["src-pdf-p7"]}
    ]
    public_page["tags"] = ["dns", "coredns"]
    public_page["review_by"] = "2026-01-01"  # Past validity date -> still readable, flagged in health scan!
    public_page["relations"] = []

    secret_page = make_valid_pdf_install_page()
    secret_page["page_id"] = "page-secret-dns-keys"
    secret_page["title"] = "Internal DNSSEC Keys and CoreDNS Timeout Notes"
    secret_page["symptoms"] = [
        {"text": "CoreDNS SERVFAIL timeout during key rollover.", "source_ids": ["src-pdf-p7"]}
    ]
    secret_page["tags"] = ["dns", "confidential"]
    secret_page["relations"] = [{"type": "relates_to", "page_id": "page-dns-troubleshoot"}]

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            h_admin = {"Authorization": "Bearer tok-admin"}
            h_maint = {"Authorization": "Bearer tok-maint"}

            assert (
                await client.post("/api/v1/pages/submit", headers=h_admin, json={"page": public_page})
            ).status_code == 201
            assert (
                await client.post(
                    "/api/v1/pages/submit",
                    headers=h_admin,
                    json={"page": secret_page, "read_restricted": True},
                )
            ).status_code == 201

            # 1. Anonymous search by symptom finds public page (showing review_by) and hides secret page!
            search_anon = (await client.get("/api/v1/search?q=SERVFAIL+timeout")).json()
            assert [r["page_id"] for r in search_anon["results"]] == ["page-dns-troubleshoot"]
            assert search_anon["results"][0]["review_by"] == "2026-01-01"
            assert search_anon["results"][0]["review_by_reached"] is True

            # Admin search sees both and gets similarity indicator!
            search_admin = (await client.get("/api/v1/search?q=SERVFAIL+timeout", headers=h_admin)).json()
            assert {r["page_id"] for r in search_admin["results"]} == {
                "page-dns-troubleshoot",
                "page-secret-dns-keys",
            }

            # 2. Similarity check surfaces existing DNS page with explicit reasons.
            sim = (
                await client.post(
                    "/api/v1/search/similar",
                    json={
                        "title": "CoreDNS timeout troubleshooting",
                        "symptoms": ["SERVFAIL timeout"],
                        "search_phrases": ["CoreDNS"],
                        "tags": ["dns"],
                    },
                )
            ).json()
            assert sim["similar_count"] == 1
            assert sim["similar_pages"][0]["page_id"] == "page-dns-troubleshoot"
            assert sim["similar_pages"][0]["reasons"]

            # 3. Graph query filters out restricted nodes/edges for anonymous caller.
            graph_anon = (await client.get("/api/v1/graph")).json()
            assert [n["page_id"] for n in graph_anon["nodes"]] == ["page-dns-troubleshoot"]
            assert graph_anon["edges"] == []

            graph_admin = (await client.get("/api/v1/graph", headers=h_admin)).json()
            assert len(graph_admin["nodes"]) == 2
            assert len(graph_admin["edges"]) == 1

            # 4. Health scan detects past review_by and isolated public page without requiring reminders.
            health = (await client.get("/api/v1/maintenance/health?as_of_date=2026-12-04")).json()
            assert [p["page_id"] for p in health["past_review_by_pages"]] == ["page-dns-troubleshoot"]
            assert "page-dns-troubleshoot" in health["isolated_pages"]

            # 5. Unattended maintenance:
            # 5a. Metadata-only tag update succeeds for maintenance agent.
            meta_v2 = copy.deepcopy(public_page)
            meta_v2["revision"] = 2
            meta_v2["actor_id"] = "agent-maint-1"
            meta_v2["update_reason"] = "元数据维护"
            meta_v2["change_note"] = "Normalized canonical networking tag."
            meta_v2["tags"] = ["dns", "coredns", "networking"]
            meta_v2["changed_blocks"] = []

            ok_meta = await client.post(
                "/api/v1/maintenance/update",
                headers=h_maint,
                json={"page": meta_v2, "base_revision": 1, "metadata_only": True},
            )
            assert ok_meta.status_code == 200
            assert ok_meta.json()["revision"] == 2

            # 5b. Factual change without new source evidence is rejected (422)!
            fact_no_src = copy.deepcopy(meta_v2)
            fact_no_src["revision"] = 3
            fact_no_src["update_reason"] = "纠错"
            fact_no_src["summary"] = "Changed factual conclusion without new evidence."
            bad_fact = await client.post(
                "/api/v1/maintenance/update",
                headers=h_maint,
                json={"page": fact_no_src, "base_revision": 2, "metadata_only": False},
            )
            assert bad_fact.status_code == 422

            # 5c. Ordinary maintenance agent removing 'confidential' tag to expose secret page is blocked (403)!
            escalate = copy.deepcopy(secret_page)
            escalate["revision"] = 2
            escalate["actor_id"] = "agent-maint-1"
            escalate["update_reason"] = "元数据维护"
            escalate["change_note"] = "Attempted to remove confidential tag."
            escalate["tags"] = ["dns"]
            escalate["changed_blocks"] = []
            blocked = await client.post(
                "/api/v1/maintenance/update",
                headers=h_maint,
                json={"page": escalate, "base_revision": 1, "metadata_only": True},
            )
            assert blocked.status_code == 403
