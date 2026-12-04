"""TDD regression tests verifying declarative flat v1 contract exposure via /v1/mcp discovery.

# [PLANS]: 2. Complete the versioned declarative flat v1 field registry (zero multi-level nested objects, one-line extensibility for future mandatory fields) with cross-reference and citation validation. Expose the same contract dynamically during versioned MCP (`/v1/mcp`) tool discovery.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry (all registered top-level fields required, zero multi-level nested objects, and extensible by adding field specs to the registry). Structural validation reports missing, extra, invalid and dangling citation fields with paths. Agents receive the complete active contract, dynamic field count and rejection consequences through versioned MCP (`/v1/mcp`) before submitting.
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
from wiki.contract import (  # noqa: E402
    API_VERSION,
    FIELD_COUNT,
    MCP_CONTRACT_INSTRUCTIONS,
    PAGE_SCHEMA,
    UNKNOWN_ALLOWED_FIELDS,
)


@pytest.mark.asyncio
async def test_newly_connected_agent_discovers_complete_flat_v1_contract() -> None:
    """Before first write, initialize + tools/list must publish all flat v1 fields and rejection rules."""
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
            assert f"{FIELD_COUNT} top-level fields" in validate_tool["description"]
            assert "rejected without creating a formal version" in validate_tool["description"]

            page_schema = validate_tool["inputSchema"]["properties"]["page"]
            assert len(page_schema["properties"]) == FIELD_COUNT
            assert set(page_schema["required"]) == set(PAGE_SCHEMA["required"])
            assert page_schema["additionalProperties"] is False
            assert page_schema["properties"]["context_conditions"]["type"] == "array"
            assert page_schema["properties"]["tags"]["minItems"] == 1
            assert page_schema["properties"]["relations"]["items"]["type"] == "string"
            assert "text_blocks" in page_schema["properties"]
            assert "code_blocks" in page_schema["properties"]

            # Also verify get_wiki_contract exposes Horizontal-Vertical Weaving metadata.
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
            assert contract_doc["api_version"] == API_VERSION
            assert contract_doc["design_philosophy"] == "Horizontal-Vertical Weaving (连横合纵)"
            assert contract_doc["field_count"] == FIELD_COUNT
            assert contract_doc["unknown_allowed_fields"] == list(UNKNOWN_ALLOWED_FIELDS)
            assert len(contract_doc["field_registry"]) == FIELD_COUNT
            assert "tags" in contract_doc["non_empty_array_fields"]
            assert "jenkins" in contract_doc["tag_style_rules"]["examples"]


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
    broken_page["steps"] = ["#blk-nonexistent Install epel-release. [^src-pdf-p7]"]
    broken_page["applicability_source_ids"] = ["src-nonexistent"]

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
            assert "$.steps[0]" in bad_paths
            assert "$.applicability_source_ids" in bad_paths
