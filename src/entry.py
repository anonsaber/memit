"""Cloudflare Python Worker entrypoint for Memit Wiki.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
"""

from __future__ import annotations

import json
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
    IdentityAdapter,
    Principal,
    StaticTokenIdentityAdapter,
)
from wiki.build_info import BUILD_INFO
from wiki.contract import PAGE_SCHEMA, validate_page
from wiki.internal_api import build_internal_api_routes
from wiki.mcp_tools import create_wiki_mcp_server
from wiki.review import (
    ContentReviewer,
    HttpxJsonPoster,
    OpenAiContentReviewer,
    WorkersFetchJsonPoster,
)
from wiki.storage import D1WikiStorage, SqliteWikiStorage, WikiStorage

CLOUDFLARE_TRUSTED_IP_HEADERS: tuple[str, ...] = ("CF-Connecting-IP",)


def _read_env_str(env: Any, key: str) -> str:
    """Safely read an optional string variable or secret from Cloudflare Worker env."""
    if env is None:
        return ""
    val = getattr(env, key, None)
    if val is None and isinstance(env, dict):
        val = env.get(key)
    return str(val).strip() if val is not None else ""


def _build_identity_adapter_from_env(env: Any) -> ChainIdentityAdapter:
    """Construct replaceable identity adapters from Worker runtime secrets."""
    adapters: list[IdentityAdapter] = []
    raw_tokens = _read_env_str(env, "AUTH_TOKENS_JSON")
    if raw_tokens:
        parsed = json.loads(raw_tokens)
        token_map: dict[str, Principal] = {}
        for token, spec in parsed.items():
            if not isinstance(spec, dict) or not spec.get("actor_id"):
                continue
            token_map[str(token)] = Principal(
                actor_id=str(spec["actor_id"]),
                authenticated=True,
                roles=frozenset(str(r) for r in spec.get("roles", [])),
                provider=str(spec.get("provider") or "static-token"),
                claims=dict(spec.get("claims") or {}),
            )
        if token_map:
            adapters.append(StaticTokenIdentityAdapter(token_map))
    return ChainIdentityAdapter(adapters)


def build_asgi_app(
    identity_adapter: ChainIdentityAdapter,
    storage: WikiStorage,
    reviewer: ContentReviewer,
    trusted_ip_headers: Sequence[str],
) -> Starlette:
    """Build the ASGI application wiring MCP, internal HTTP API, and AuthMiddleware."""
    mcp_server = create_wiki_mcp_server(storage, reviewer)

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
                    "internal_api": "/api/v1/pages/submit",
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
    for route in build_internal_api_routes(storage, reviewer):
        app.router.routes.append(route)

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
    """Create a standalone local ASGI application backed by in-memory SQLite."""
    storage = SqliteWikiStorage.in_memory()
    reviewer = OpenAiContentReviewer(
        base_url="",
        model="",
        api_key="",
        poster=HttpxJsonPoster(),
        max_retries=1,
        timeout_seconds=10.0,
    )
    return build_asgi_app(
        identity_adapter=ChainIdentityAdapter(()),
        storage=storage,
        reviewer=reviewer,
        trusted_ip_headers=CLOUDFLARE_TRUSTED_IP_HEADERS,
    )


def create_worker_asgi_app(env: Any) -> Starlette:
    """Create the Cloudflare Worker ASGI application bound to D1 and OpenAI reviewer."""
    db_binding = getattr(env, "WIKI_DB", None) if env is not None else None
    storage: WikiStorage = (
        D1WikiStorage(db_binding) if db_binding is not None else SqliteWikiStorage.in_memory()
    )
    reviewer = OpenAiContentReviewer(
        base_url=_read_env_str(env, "LLM_BASE_URL"),
        model=_read_env_str(env, "LLM_MODEL"),
        api_key=_read_env_str(env, "LLM_API_KEY"),
        poster=WorkersFetchJsonPoster(),
        max_retries=2,
        timeout_seconds=20.0,
    )
    identity_adapter = _build_identity_adapter_from_env(env)
    return build_asgi_app(
        identity_adapter=identity_adapter,
        storage=storage,
        reviewer=reviewer,
        trusted_ip_headers=CLOUDFLARE_TRUSTED_IP_HEADERS,
    )


class Default(WorkerEntrypoint):
    """Cloudflare Python Worker entrypoint delegating HTTP requests to ASGI."""

    _app: Starlette | None = None

    def _get_app(self) -> Starlette:
        """Lazily initialize the ASGI app after Worker startup with live env bindings."""
        if self._app is None:
            self._app = create_worker_asgi_app(self.env)
        return self._app

    async def fetch(self, request: Any) -> Any:
        """Handle incoming HTTP, internal API, and MCP requests via Cloudflare's ASGI bridge."""
        return await asgi.fetch(self._get_app(), request, self.env)
