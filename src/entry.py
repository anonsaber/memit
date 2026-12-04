"""Cloudflare Python Worker entrypoint for Memit Wiki.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from workers import WorkerEntrypoint, asgi

from wiki.auth import (
    AuthMiddleware,
    ChainIdentityAdapter,
    InMemoryPolicyStore,
    PolicyStore,
)
from wiki.build_info import BUILD_INFO
from wiki.contract import PAGE_SCHEMA, validate_page
from wiki.mcp_tools import create_wiki_mcp_server

CLOUDFLARE_TRUSTED_IP_HEADERS: tuple[str, ...] = ("CF-Connecting-IP",)


def build_asgi_app(
    identity_adapter: ChainIdentityAdapter,
    policy_store: PolicyStore,
    trusted_ip_headers: Sequence[str],
) -> Starlette:
    """Build the ASGI application with pluggable identity adapter and policy store."""
    mcp_server = create_wiki_mcp_server(policy_store)

    @mcp_server.custom_route("/", methods=["GET"])
    async def root_handler(request: Request) -> JSONResponse:
        """Expose deployed commit metadata and service entry points on GET /."""
        return JSONResponse(
            {
                "service": BUILD_INFO["service"],
                "runtime": "cloudflare-python-worker",
                "build": dict(BUILD_INFO),
                "endpoints": {
                    "root": "/",
                    "health": "/health",
                    "mcp": "/mcp",
                },
            }
        )

    @mcp_server.custom_route("/health", methods=["GET"])
    async def health_handler(request: Request) -> JSONResponse:
        """Report basic runtime diagnostics and contract readiness."""
        started = time.perf_counter()
        sample_errors = validate_page({})
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return JSONResponse(
            {
                "status": "ok",
                "service": BUILD_INFO["service"],
                "commit_short": BUILD_INFO["commit_short"],
                "runtime": "cloudflare-python-worker",
                "field_count": len(PAGE_SCHEMA["properties"]),
                "probe_error_count": len(sample_errors),
                "probe_ms": round(elapsed_ms, 3),
            }
        )

    app = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    app.user_middleware.insert(
        0,
        Middleware(
            AuthMiddleware,
            identity_adapter=identity_adapter,
            trusted_ip_headers=trusted_ip_headers,
        ),
    )
    app.middleware_stack = app.build_middleware_stack()
    return app


def create_asgi_app() -> Starlette:
    """Create the default Worker ASGI application with anonymous-capable chain and policy store."""
    return build_asgi_app(
        identity_adapter=ChainIdentityAdapter(()),
        policy_store=InMemoryPolicyStore(()),
        trusted_ip_headers=CLOUDFLARE_TRUSTED_IP_HEADERS,
    )


class Default(WorkerEntrypoint):
    """Cloudflare Python Worker entrypoint delegating HTTP requests to ASGI."""

    _app: Starlette | None = None

    def _get_app(self) -> Starlette:
        """Lazily initialize the ASGI app after Worker startup so per-isolate entropy is valid."""
        if self._app is None:
            self._app = create_asgi_app()
        return self._app

    async def fetch(self, request: Any) -> Any:
        """Handle incoming HTTP and MCP requests via Cloudflare's ASGI bridge."""
        return await asgi.fetch(self._get_app(), request, self.env)
