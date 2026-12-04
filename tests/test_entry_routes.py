"""Regression tests for HTTP routes (/, /health) and MCP endpoints.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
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
from wiki.build_info import BUILD_INFO  # noqa: E402


@pytest.mark.asyncio
async def test_root_exposes_commit_build_info() -> None:
    """GET / must expose service name, runtime, endpoints, and embedded commit info."""
    app = create_asgi_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "memit"
    assert payload["runtime"] == "cloudflare-python-worker"
    assert payload["build"] == BUILD_INFO
    assert payload["endpoints"] == {
        "root": "/",
        "health": "/health",
        "mcp": "/mcp",
        "internal_api": "/api/v1/pages/submit",
    }


@pytest.mark.asyncio
async def test_health_and_mcp_discovery() -> None:
    """GET /health and POST /mcp must expose 46-field instructions and validation tools."""
    app = create_asgi_app()
    mcp_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json()["field_count"] == 46

            init_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "0.1.0"},
                    },
                },
            )
            assert init_resp.status_code == 200
            init_data = init_resp.json()
            assert "46 top-level fields" in init_data["result"]["instructions"]

            tools_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert tools_resp.status_code == 200
            tool_names = {tool["name"] for tool in tools_resp.json()["result"]["tools"]}
            assert {"validate_wiki_page", "get_wiki_contract"} <= tool_names

            call_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "validate_wiki_page", "arguments": {"page": {}}},
                },
            )
            assert call_resp.status_code == 200
            result_payload = json.loads(call_resp.json()["result"]["content"][0]["text"])
            assert result_payload["valid"] is False
            assert result_payload["error_count"] == 46
