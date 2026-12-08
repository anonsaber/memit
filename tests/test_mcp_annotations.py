"""Regression tests verifying MCP ToolAnnotations on all 33 tools in tools/list.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.
"""

from __future__ import annotations

import json
import sqlite3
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
from wiki.auth import ChainIdentityAdapter  # noqa: E402
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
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


def _parse_mcp_json(resp: httpx.Response) -> dict[str, Any]:
    ctype = resp.headers.get("content-type", "")
    if "application/json" in ctype:
        return dict(resp.json())
    for line in resp.text.splitlines():
        if line.startswith("data: "):
            return dict(json.loads(line[6:]))
    raise AssertionError(f"Unexpected MCP response: {resp.status_code} {resp.text}")


@pytest.mark.asyncio
async def test_all_mcp_tools_expose_readonly_and_destructive_hints() -> None:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    ensure_sqlite_schema(conn)
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([]),
        storage=SqliteWikiStorage(conn),
        email_store=SqliteEmailAssetStore(conn),
        query_store=SqliteQueryStore(conn),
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
        user_store=SqliteUserStore(conn),
    )

    transport = httpx.ASGITransport(app=app)
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://localhost") as client,
    ):
        init_resp = await client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "test-client", "version": "1.0"},
                },
            },
        )
        assert init_resp.status_code == 200
        init_result = _parse_mcp_json(init_resp)["result"]
        server_info = init_result["serverInfo"]
        assert server_info["name"] == "memit"
        assert server_info["title"] == "Memit"
        assert server_info["version"]
        assert server_info["icons"][0]["mimeType"] == "image/svg+xml"

        list_resp = await client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert list_resp.status_code == 200
        tools = _parse_mcp_json(list_resp)["result"]["tools"]
        assert len(tools) == 33

        by_name = {tool["name"]: tool for tool in tools}
        for name, tool in by_name.items():
            ann = tool.get("annotations")
            assert isinstance(ann, dict), f"{name} missing annotations"
            assert isinstance(ann.get("readOnlyHint"), bool), f"{name} missing readOnlyHint"
            assert isinstance(ann.get("destructiveHint"), bool), f"{name} missing destructiveHint"
            assert isinstance(ann.get("idempotentHint"), bool), f"{name} missing idempotentHint"
            assert isinstance(ann.get("openWorldHint"), bool), f"{name} missing openWorldHint"

        assert by_name["read_wiki_page"]["annotations"]["readOnlyHint"] is True
        assert by_name["read_wiki_page"]["annotations"]["destructiveHint"] is False
        assert by_name["validate_wiki_page"]["annotations"]["readOnlyHint"] is True
        assert by_name["submit_wiki_page"]["annotations"]["readOnlyHint"] is False
        assert by_name["submit_wiki_page"]["annotations"]["destructiveHint"] is False
        assert by_name["delete_wiki_page"]["annotations"]["readOnlyHint"] is False
        assert by_name["delete_wiki_page"]["annotations"]["destructiveHint"] is True
        assert by_name["clear_pending_email"]["annotations"]["destructiveHint"] is True
        assert by_name["delete_access_rule"]["annotations"]["destructiveHint"] is True
        assert by_name["set_page_owner"]["annotations"]["destructiveHint"] is True

        # RFC 9728 WWW-Authenticate discovery header on 401 Unauthorized
        unauth = await client.get("/api/v1/users/me")
        assert unauth.status_code == 401
        assert (
            unauth.headers.get("www-authenticate")
            == 'Bearer resource_metadata="http://localhost/.well-known/oauth-protected-resource"'
        )
