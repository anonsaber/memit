"""TDD regression tests verifying complete 46-field contract exposure via MCP discovery.

# [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
# [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
"""

from __future__ import annotations

import json
import sys
import types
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

from entry import create_asgi_app  # noqa: E402
from tests.test_contract import make_valid_pdf_install_page  # noqa: E402
from wiki.contract import MCP_CONTRACT_INSTRUCTIONS, PAGE_SCHEMA  # noqa: E402


@pytest.mark.asyncio
async def test_newly_connected_agent_discovers_complete_46_field_contract() -> None:
    """Before first write, initialize + tools/list must publish all 46 fields and rejection rules."""
    app = create_asgi_app()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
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
                        "clientInfo": {"name": "fresh-agent", "version": "1.0.0"},
                    },
                },
            )
            assert init_resp.status_code == 200
            instructions = init_resp.json()["result"]["instructions"]
            assert instructions == MCP_CONTRACT_INSTRUCTIONS

            tools_resp = await client.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert tools_resp.status_code == 200
            tools = {t["name"]: t for t in tools_resp.json()["result"]["tools"]}
            assert {"validate_wiki_page", "get_wiki_contract"} <= set(tools)

            validate_tool = tools["validate_wiki_page"]
            assert "46 top-level fields" in validate_tool["description"]
            assert "rejected without creating a formal version" in validate_tool["description"]

            page_schema = validate_tool["inputSchema"]["properties"]["page"]
            assert len(page_schema["properties"]) == 46
            assert set(page_schema["required"]) == set(PAGE_SCHEMA["required"])
            assert page_schema["additionalProperties"] is False
            assert page_schema["properties"]["applicability"]["required"] == [
                "status",
                "description",
                "source_ids",
            ]
            assert "depends_on" in page_schema["properties"]["relations"]["items"]["properties"]["type"]["enum"]

            # Also verify get_wiki_contract exposes complete contract metadata.
            contract_resp = await client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "get_wiki_contract", "arguments": {}},
                },
            )
            assert contract_resp.status_code == 200
            contract_doc = json.loads(contract_resp.json()["result"]["content"][0]["text"])
            assert contract_doc["field_count"] == 46
            assert contract_doc["unknown_allowed_fields"] == ["applicability"]
            assert "blocks" in contract_doc["non_empty_array_fields"]


@pytest.mark.asyncio
async def test_mcp_validate_tool_accepts_valid_page_and_rejects_dangling_refs() -> None:
    """MCP validate_wiki_page must pass a valid PDF page and report all cross-ref errors together."""
    app = create_asgi_app()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    valid_page = make_valid_pdf_install_page()
    broken_page = make_valid_pdf_install_page()
    broken_page["steps"][0]["block_id"] = "blk-nonexistent"
    broken_page["applicability"]["source_ids"] = ["src-nonexistent"]

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            ok_resp = await client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "validate_wiki_page", "arguments": {"page": valid_page}},
                },
            )
            assert ok_resp.status_code == 200
            ok_data = json.loads(ok_resp.json()["result"]["content"][0]["text"])
            assert ok_data["valid"] is True
            assert ok_data["error_count"] == 0

            bad_resp = await client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "validate_wiki_page", "arguments": {"page": broken_page}},
                },
            )
            assert bad_resp.status_code == 200
            bad_data = json.loads(bad_resp.json()["result"]["content"][0]["text"])
            assert bad_data["valid"] is False
            bad_paths = {item["path"] for item in bad_data["errors"]}
            assert "$.steps[0].block_id" in bad_paths
            assert "$.applicability.source_ids[0]" in bad_paths
