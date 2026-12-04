"""Real OpenID Connect (Dex container) end-to-end verification against Memit MCP auth.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import types
from typing import Any

import httpx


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
from wiki.auth import (  # noqa: E402
    AccessRule,
    Action,
    ChainIdentityAdapter,
    HttpxJsonGetter,
    OidcJwksIdentityAdapter,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import HttpxJsonPoster, OpenAiContentReviewer  # noqa: E402
from wiki.storage import SqliteEmailAssetStore, SqliteQueryStore, SqliteWikiStorage  # noqa: E402


async def run_dex_verification(
    issuer: str,
    client_id: str,
    client_secret: str,
    username: str,
    password: str,
) -> int:
    """Obtain a genuine RS256 OIDC id_token from Dex and verify it through Memit MCP."""
    issuer_clean = issuer.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0) as http_client:
        discovery = (await http_client.get(f"{issuer_clean}/.well-known/openid-configuration")).json()
        token_endpoint = discovery["token_endpoint"]
        jwks_uri = discovery["jwks_uri"]

        token_resp = await http_client.post(
            token_endpoint,
            auth=(client_id, client_secret),
            data={
                "grant_type": "password",
                "username": username,
                "password": password,
                "scope": "openid profile email",
            },
        )
        if token_resp.status_code != 200:
            print(f"[oidc] FAIL: Dex token endpoint HTTP {token_resp.status_code}: {token_resp.text}")
            return 1
        id_token = token_resp.json()["id_token"]

    oidc_adapter = OidcJwksIdentityAdapter(
        issuer=issuer_clean,
        audience=client_id,
        jwks_url=None,
        getter=HttpxJsonGetter(),
        algorithms=("RS256",),
        actor_claim="email",
        roles_claim="groups",
        provider_name="dex-oidc",
        cache_ttl_seconds=300.0,
        timeout_seconds=10.0,
    )
    storage = SqliteWikiStorage.in_memory()
    await storage.upsert_access_rule(
        AccessRule(
            rule_id="oidc-alice-modify-epel",
            effect="allow",
            actions=frozenset({Action.MODIFY}),
            page_ids=frozenset({"page-epel-install"}),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({username}),
            roles=frozenset(),
            cidrs=("203.0.113.8",),
            require_authenticated=True,
        ),
        "2026-12-04T13:00:00Z",
    )
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([oidc_adapter]),
        storage=storage,
        email_store=SqliteEmailAssetStore(storage.connection),
        query_store=SqliteQueryStore(storage.connection),
        blobs=MemoryBlobStore(),
        reviewer=OpenAiContentReviewer("", "", "", HttpxJsonPoster(), 1, 5.0),
        trusted_ip_headers=("CF-Connecting-IP",),
    )

    mcp_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {id_token}",
        "CF-Connecting-IP": "203.0.113.8",
    }

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            who_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
            )
            who = json.loads(who_resp.json()["result"]["content"][0]["text"])

            allow_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "check_access",
                        "arguments": {
                            "action": "modify",
                            "page_id": "page-epel-install",
                            "categories": ["linux"],
                            "tags": ["epel"],
                            "read_restricted": False,
                        },
                    },
                },
            )
            allow_data = json.loads(allow_resp.json()["result"]["content"][0]["text"])

            tampered_headers = {**mcp_headers, "Authorization": f"Bearer {id_token[:-4]}XXXX"}
            bad_resp = await client.post(
                "/mcp",
                headers=tampered_headers,
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
            )
            bad_who = json.loads(bad_resp.json()["result"]["content"][0]["text"])

    report = {
        "oidc_issuer": issuer_clean,
        "discovered_jwks_uri": jwks_uri,
        "authenticated": who["authenticated"],
        "actor_id": who["actor_id"],
        "provider": who["provider"],
        "source_ip": who["source_ip"],
        "conditional_modify_allowed": allow_data["allowed"],
        "tampered_jwt_rejected_to_anonymous": bad_who["authenticated"] is False,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    ok = (
        who["authenticated"] is True
        and who["actor_id"] == username
        and who["provider"] == "dex-oidc"
        and allow_data["allowed"] is True
        and bad_who["authenticated"] is False
    )
    return 0 if ok else 1


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse CLI switches for Dex OIDC verification."""
    parser = argparse.ArgumentParser(description="Verify real OIDC JWKS auth against Dex.")
    parser.add_argument("--issuer", default="http://172.16.10.180:5556/dex")
    parser.add_argument("--client-id", default="memit-wiki")
    parser.add_argument("--client-secret", default="memit-local-oidc-client-secret")
    parser.add_argument("--username", default="alice@motofans.club")
    parser.add_argument("--password", default="password")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run real Dex OIDC verification."""
    args = parse_args(argv)
    return asyncio.run(
        run_dex_verification(
            issuer=args.issuer,
            client_id=args.client_id,
            client_secret=args.client_secret,
            username=args.username,
            password=args.password,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
