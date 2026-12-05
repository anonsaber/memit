"""End-to-end MCP authorization and rule-management tests over ASGI + SQLite.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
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

from entry import build_asgi_app  # noqa: E402
from wiki.auth import (  # noqa: E402
    AccessRule,
    Action,
    ChainIdentityAdapter,
    Principal,
    StaticTokenIdentityAdapter,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import HttpxJsonPoster, OpenAiContentReviewer  # noqa: E402
from wiki.storage import SqliteEmailAssetStore, SqliteQueryStore, SqliteWikiStorage  # noqa: E402


async def _call_tool(
    client: httpx.AsyncClient,
    name: str,
    arguments: dict[str, Any],
    extra_headers: dict[str, str],
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **extra_headers,
    }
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
async def test_mcp_rule_configuration_and_conditional_ip_enforcement() -> None:
    """Admin configures user+page+IP rule via MCP; enforcement honors CF-Connecting-IP."""
    admin = Principal(
        actor_id="admin-1",
        authenticated=True,
        roles=frozenset({"admin"}),
        provider="static-token",
        claims={},
    )
    user_a = Principal(
        actor_id="user-a",
        authenticated=True,
        roles=frozenset({"editor"}),
        provider="static-token",
        claims={},
    )
    identity = ChainIdentityAdapter(
        [StaticTokenIdentityAdapter({"tok-admin": admin, "tok-user-a": user_a})]
    )
    storage = SqliteWikiStorage.in_memory()
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="admin-manage-perms",
            effect="allow",
            actions=frozenset({Action.MANAGE_PERMISSIONS}),
            page_ids=frozenset({"__policy__"}),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset(),
            roles=frozenset({"admin"}),
            cidrs=(),
            require_authenticated=True,
        ),
        "2026-12-04T10:00:00Z",
    )
    reviewer = OpenAiContentReviewer("", "", "", HttpxJsonPoster(), 1, 5.0)
    app = build_asgi_app(
        identity,
        storage,
        SqliteEmailAssetStore(storage.connection),
        SqliteQueryStore(storage.connection),
        MemoryBlobStore(),
        reviewer,
        ("CF-Connecting-IP",),
    )

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            who_res = await _call_tool(
                client,
                "whoami",
                {},
                {"CF-Connecting-IP": "198.51.100.7", "X-Forwarded-For": "203.0.113.8"},
            )
            who = json.loads(who_res["content"][0]["text"])
            assert who["authenticated"] is False
            assert who["source_ip"] == "198.51.100.7"

            anon_read = await _call_tool(
                client,
                "check_access",
                {
                    "action": "read",
                    "page_id": "page-epel-install",
                    "categories": ["linux"],
                    "tags": ["epel"],
                    "read_restricted": False,
                },
                {"CF-Connecting-IP": "198.51.100.7"},
            )
            anon_payload = json.loads(anon_read["content"][0]["text"])
            assert anon_payload["allowed"] is True
            assert set(anon_payload.keys()) == {"allowed"}

            anon_upsert = await _call_tool(
                client,
                "upsert_access_rule",
                {
                    "rule": {
                        "rule_id": "illegal",
                        "effect": "allow",
                        "actions": ["delete"],
                    }
                },
                {"CF-Connecting-IP": "198.51.100.7"},
            )
            assert anon_upsert["isError"] is True
            assert "Forbidden" in anon_upsert["content"][0]["text"]

            saved = await _call_tool(
                client,
                "upsert_access_rule",
                {
                    "rule": {
                        "rule_id": "user-a-modify-epel",
                        "effect": "allow",
                        "actions": ["modify"],
                        "page_ids": ["page-epel-install"],
                        "actor_ids": ["user-a"],
                        "cidrs": ["203.0.113.8"],
                        "require_authenticated": True,
                    }
                },
                {"Authorization": "Bearer tok-admin", "CF-Connecting-IP": "198.51.100.1"},
            )
            assert saved["isError"] is False
            assert json.loads(saved["content"][0]["text"])["status"] == "saved"

            ok_modify = await _call_tool(
                client,
                "check_access",
                {
                    "action": "modify",
                    "page_id": "page-epel-install",
                    "categories": ["linux"],
                    "tags": ["epel"],
                    "read_restricted": False,
                },
                {"Authorization": "Bearer tok-user-a", "CF-Connecting-IP": "203.0.113.8"},
            )
            assert json.loads(ok_modify["content"][0]["text"])["allowed"] is True

            bad_ip_modify = await _call_tool(
                client,
                "check_access",
                {
                    "action": "modify",
                    "page_id": "page-epel-install",
                    "categories": ["linux"],
                    "tags": ["epel"],
                    "read_restricted": False,
                },
                {"Authorization": "Bearer tok-user-a", "CF-Connecting-IP": "203.0.113.9"},
            )
            assert json.loads(bad_ip_modify["content"][0]["text"])["allowed"] is False

            bad_delete = await _call_tool(
                client,
                "check_access",
                {
                    "action": "delete",
                    "page_id": "page-epel-install",
                    "categories": ["linux"],
                    "tags": ["epel"],
                    "read_restricted": False,
                },
                {"Authorization": "Bearer tok-user-a", "CF-Connecting-IP": "203.0.113.8"},
            )
            assert json.loads(bad_delete["content"][0]["text"])["allowed"] is False
