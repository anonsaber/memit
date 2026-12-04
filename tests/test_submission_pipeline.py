"""End-to-end TDD tests for Stage 4 shared submission pipeline, MCP, internal API, and LLM review.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
"""

from __future__ import annotations

import copy
import json
import sys
import types
from collections.abc import Mapping
from typing import Any

import httpx
import pytest


def _install_workers_stub() -> None:
    """Provide a minimal workers module stub for pure-Python ASGI tests outside workerd."""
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


class ScriptedHttpPoster:
    """Deterministic OpenAI-compatible HTTP transport double for reviewer tests."""

    def __init__(self, responses: list[tuple[int, dict[str, Any]]]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append({"url": url, "headers": dict(headers), "payload": payload})
        if not self._responses:
            raise RuntimeError("No scripted response remaining")
        return self._responses.pop(0)


def _approved_openai_body(summary: str) -> tuple[int, dict[str, Any]]:
    return (
        200,
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"approved": True, "summary": summary, "issues": []}
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 210, "completion_tokens": 35, "total_tokens": 245},
        },
    )


def _rejected_openai_body(path: str, reason: str, needed: str) -> tuple[int, dict[str, Any]]:
    return (
        200,
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "approved": False,
                                "summary": "Evidence gap detected.",
                                "issues": [
                                    {
                                        "path": path,
                                        "reason": reason,
                                        "needed_material": needed,
                                    }
                                ],
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 200, "completion_tokens": 50, "total_tokens": 250},
        },
    )


async def _setup_app(
    responses: list[tuple[int, dict[str, Any]]],
) -> tuple[Any, SqliteWikiStorage, ScriptedHttpPoster]:
    writer = Principal(
        actor_id="agent-writer-1",
        authenticated=True,
        roles=frozenset({"writer"}),
        provider="static-token",
        claims={},
    )
    bg_agent = Principal(
        actor_id="agent-bg-1",
        authenticated=True,
        roles=frozenset({"background"}),
        provider="static-token",
        claims={},
    )
    identity = ChainIdentityAdapter(
        [StaticTokenIdentityAdapter({"tok-writer": writer, "tok-bg": bg_agent})]
    )
    storage = SqliteWikiStorage.in_memory()
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="writer-create-modify",
            effect="allow",
            actions=frozenset({Action.CREATE, Action.MODIFY, Action.LOCK}),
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
            rule_id="bg-modify-unlock-delete",
            effect="allow",
            actions=frozenset({Action.MODIFY, Action.UNLOCK, Action.DELETE}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"agent-bg-1"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-04T10:00:00Z",
    )
    poster = ScriptedHttpPoster(responses)
    reviewer = OpenAiContentReviewer(
        base_url="https://llm.example.com/v1",
        model="free-power",
        api_key="test-review-key",
        poster=poster,
        max_retries=2,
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
    return app, storage, poster


@pytest.mark.asyncio
async def test_mcp_submission_review_rejection_then_approval_and_internal_api_update() -> None:
    """MCP creates rev1 after fixing LLM rejection; background agent updates rev2 via internal API."""
    app, storage, poster = await _setup_app(
        [
            _rejected_openai_body(
                "$.claims[0]",
                "Claim lacks explicit quote of page 7 dnf command.",
                "Cite exact command from PDF page 7.",
            ),
            # Retry transient 503 then succeed on second attempt for rev1!
            (503, {"error": "temporarily overloaded"}),
            _approved_openai_body("Evidence and page 7 citations verified."),
            _approved_openai_body("Revision 2 correction verified."),
        ]
    )
    mcp_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": "Bearer tok-writer",
        "CF-Connecting-IP": "203.0.113.8",
    }
    page_v1 = make_valid_pdf_install_page()

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. First MCP submission is rejected by LLM reviewer -> NO formal version created!
            rej_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "submit_wiki_page", "arguments": {"page": page_v1}},
                },
            )
            assert rej_resp.status_code == 200
            rej_data = json.loads(rej_resp.json()["result"]["content"][0]["text"])
            assert rej_data["ok"] is False
            assert rej_data["status"] == "review_rejected"
            assert rej_data["issues"][0]["path"] == "$.claims[0]"
            assert await storage.get_page_state("page-epel-install") is None

            # 2. Resubmitting after review correction (with transient 503 retry) saves rev1!
            ok_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "submit_wiki_page", "arguments": {"page": page_v1}},
                },
            )
            assert ok_resp.status_code == 200
            ok_data = json.loads(ok_resp.json()["result"]["content"][0]["text"])
            assert ok_data["ok"] is True
            assert ok_data["status"] == "saved"
            assert ok_data["revision"] == 1
            assert ok_data["review"]["usage"]["total_tokens"] == 245

            # 3. Anonymous reader can read unrestricted new page over internal API and sees review_by.
            anon_get = await client.get("/api/v1/pages/page-epel-install")
            assert anon_get.status_code == 200
            assert anon_get.json()["review_by"] == "2027-06-04"
            assert anon_get.json()["current_revision"] == 1

            # 4. Concurrent stale base_revision=0 via internal API is rejected (409) without calling LLM!
            page_v2 = copy.deepcopy(page_v1)
            page_v2["revision"] = 2
            page_v2["actor_id"] = "agent-bg-1"
            page_v2["update_reason"] = "纠错"
            page_v2["change_note"] = "Removed redundant PDF asset block."
            page_v2["blocks"] = [b for b in page_v2["blocks"] if b["id"] != "blk-pdf-asset"]
            page_v2["changed_blocks"] = ["blk-pdf-asset"]

            calls_before_conflict = len(poster.calls)
            conflict_resp = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-bg", "CF-Connecting-IP": "198.51.100.10"},
                json={"page": page_v2, "base_revision": 99},
            )
            assert conflict_resp.status_code == 409
            assert conflict_resp.json()["status"] == "version_conflict"
            assert len(poster.calls) == calls_before_conflict

            # 5. Lock page (writer has LOCK, not UNLOCK) -> bg update blocked with 423 until unlocked!
            lock_resp = await client.post(
                "/api/v1/pages/page-epel-install/lock",
                headers={"Authorization": "Bearer tok-writer"},
            )
            assert lock_resp.status_code == 200

            locked_submit = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-bg"},
                json={"page": page_v2, "base_revision": 1},
            )
            assert locked_submit.status_code == 423
            assert locked_submit.json()["status"] == "page_locked"

            # Writer cannot unlock (lock != unlock).
            writer_unlock = await client.post(
                "/api/v1/pages/page-epel-install/unlock",
                headers={"Authorization": "Bearer tok-writer"},
            )
            assert writer_unlock.status_code == 403

            # Background agent unlocks and submits rev2 through internal API!
            bg_unlock = await client.post(
                "/api/v1/pages/page-epel-install/unlock",
                headers={"Authorization": "Bearer tok-bg"},
            )
            assert bg_unlock.status_code == 200

            v2_resp = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-bg"},
                json={"page": page_v2, "base_revision": 1},
            )
            assert v2_resp.status_code == 200
            assert v2_resp.json()["revision"] == 2

            # 6. Historical rev1 remains intact and retired block ID blk-pdf-asset is recorded!
            rev1_hist = await client.get("/api/v1/pages/page-epel-install?revision=1")
            assert rev1_hist.status_code == 200
            assert len(rev1_hist.json()["page"]["blocks"]) == 3

            revs = await client.get("/api/v1/pages/page-epel-install/revisions")
            assert revs.status_code == 200
            assert [r["revision"] for r in revs.json()["revisions"]] == [1, 2]

            state = await storage.get_page_state("page-epel-install")
            assert state is not None
            assert "blk-pdf-asset" in state.retired_block_ids

            # 7. Review logs captured both rejected and approved attempts.
            logs = await storage.list_review_logs("page-epel-install")
            assert [entry.status for entry in logs] == ["rejected", "approved", "approved"]


@pytest.mark.asyncio
async def test_actor_mismatch_and_unavailable_reviewer_create_no_version() -> None:
    """Spoofed actor_id (403) and unavailable LLM (503) must never save a version."""
    app, storage, _ = await _setup_app(
        [(503, {"error": "down"}), (503, {"error": "still down"})]
    )
    page = make_valid_pdf_install_page()

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Spoofed actor_id rejected before calling LLM.
            spoof = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-bg"},
                json={"page": page, "base_revision": None},
            )
            assert spoof.status_code == 403

            # Unavailable reviewer returns 503 and creates no formal version.
            unavail = await client.post(
                "/api/v1/pages/submit",
                headers={"Authorization": "Bearer tok-writer"},
                json={"page": page, "base_revision": None},
            )
            assert unavail.status_code == 503
            assert unavail.json()["status"] == "review_unavailable"
            assert await storage.get_page_state("page-epel-install") is None
