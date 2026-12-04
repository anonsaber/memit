"""Cloudflare Python Worker entrypoint for Memit Wiki (HTTP, MCP, Internal API, Email, Cron).

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
# [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships. Factual changes require evidence and automated review. The validity date is presented to readers without requiring reminders.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes Python Workers and the official Python SDK. The LLM endpoint and model are configurable through an OpenAI-compatible interface. Redis and an external executor remain conditional choices.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from typing import Any

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from workers import WorkerEntrypoint, asgi

from wiki.auth import (
    ANONYMOUS_PRINCIPAL,
    AsyncIdentityAdapter,
    AuthMiddleware,
    ChainIdentityAdapter,
    IdentityAdapter,
    OidcJwksIdentityAdapter,
    Principal,
    StaticTokenIdentityAdapter,
    WorkersFetchJsonGetter,
)
from wiki.blobs import BlobStore, MemoryBlobStore, R2BlobStore
from wiki.build_info import BUILD_INFO
from wiki.contract import API_VERSION, FIELD_COUNT, SCHEMA_VERSION, validate_page
from wiki.email_ingest import ingest_raw_email
from wiki.internal_api import build_internal_api_routes
from wiki.maintenance import run_and_record_health_scan
from wiki.mcp_tools import create_wiki_mcp_server
from wiki.review import (
    ContentReviewer,
    HttpxJsonPoster,
    OpenAiContentReviewer,
    WorkersFetchJsonPoster,
)
from wiki.storage import (
    D1EmailAssetStore,
    D1QueryStore,
    D1WikiStorage,
    EmailAssetStore,
    QueryStore,
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteWikiStorage,
    WikiStorage,
)

CLOUDFLARE_TRUSTED_IP_HEADERS: tuple[str, ...] = ("CF-Connecting-IP",)
# R2 object key for the distributable agent skill package. CI builds
# skill.zip from skill/ (scripts/build_skill_zip.py) and uploads it to the
# WIKI_BLOBS bucket after every successful deploy; GET /download/skill.zip
# serves it publicly. See skill/SKILL.md.
SKILL_ZIP_BLOB_KEY = "skill.zip"
SKILL_ZIP_MEDIA_TYPE = "application/zip"
logger = logging.getLogger("memit.entry")


class ApiVersionHeaderMiddleware:
    """Inject explicit X-Memit-API-Version and X-Memit-Schema-Version headers on HTTP responses."""

    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_version(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.append((b"x-memit-api-version", API_VERSION.encode("ascii")))
                headers.append((b"x-memit-schema-version", str(SCHEMA_VERSION).encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, send_with_version)


def _read_env_str(env: Any, key: str) -> str:
    """Safely read an optional string variable or secret from Cloudflare Worker env."""
    if env is None:
        return ""
    val = getattr(env, key, None)
    if val is None and isinstance(env, dict):
        val = env.get(key)
    return str(val).strip() if val is not None else ""


def _build_identity_adapter_from_env(env: Any) -> ChainIdentityAdapter:
    """Construct replaceable static-token and OIDC JWKS identity adapters from Worker env."""
    adapters: list[IdentityAdapter | AsyncIdentityAdapter] = []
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

    oidc_issuer = _read_env_str(env, "OIDC_ISSUER")
    oidc_audience = _read_env_str(env, "OIDC_AUDIENCE")
    if oidc_issuer and oidc_audience:
        raw_algs = _read_env_str(env, "OIDC_ALGORITHMS") or "RS256,ES256,PS256"
        algorithms = tuple(a.strip() for a in raw_algs.split(",") if a.strip())
        adapters.append(
            OidcJwksIdentityAdapter(
                issuer=oidc_issuer,
                audience=oidc_audience,
                jwks_url=_read_env_str(env, "OIDC_JWKS_URL") or None,
                getter=WorkersFetchJsonGetter(),
                algorithms=algorithms,
                actor_claim=_read_env_str(env, "OIDC_ACTOR_CLAIM") or "sub",
                roles_claim=_read_env_str(env, "OIDC_ROLES_CLAIM") or "groups",
                provider_name=_read_env_str(env, "OIDC_PROVIDER_NAME") or "oidc",
                cache_ttl_seconds=300.0,
                timeout_seconds=10.0,
            )
        )
    return ChainIdentityAdapter(adapters)


async def _read_js_stream_bytes(stream: Any) -> bytes:
    """Consume a Cloudflare Email Worker ReadableStream into raw bytes."""
    reader = stream.getReader()
    chunks: list[bytes] = []
    while True:
        result = await reader.read()
        done = bool(getattr(result, "done", False))
        if done:
            break
        val = getattr(result, "value", None)
        if val is not None:
            chunks.append(bytes(val.to_py()) if hasattr(val, "to_py") else bytes(val))
    return b"".join(chunks)


def build_asgi_app(
    identity_adapter: ChainIdentityAdapter,
    storage: WikiStorage,
    email_store: EmailAssetStore,
    query_store: QueryStore,
    blobs: BlobStore,
    reviewer: ContentReviewer,
    trusted_ip_headers: Sequence[str],
) -> Starlette:
    """Build the ASGI application wiring MCP, internal HTTP API, and AuthMiddleware."""
    mcp_server = create_wiki_mcp_server(storage, email_store, query_store, blobs, reviewer)

    @mcp_server.custom_route("/", methods=["GET"])
    async def root_handler(request: Request) -> JSONResponse:
        """Expose deployed commit metadata, active contract version, and latest/v1 endpoints."""
        return JSONResponse(
            {
                "service": BUILD_INFO["service"],
                "design_philosophy": "Horizontal-Vertical Weaving (连横合纵)",
                "api_version": API_VERSION,
                "schema_version": SCHEMA_VERSION,
                "field_count": FIELD_COUNT,
                "runtime": "cloudflare-python-worker",
                "build": dict(BUILD_INFO),
                "endpoints": {
                    "root": "/",
                    "health": f"/{API_VERSION}/health",
                    "mcp": "/mcp",
                    "internal_api": f"/api/{API_VERSION}",
                    "internal_api_submit": f"/api/{API_VERSION}/pages/submit",
                    "internal_api_tags": f"/api/{API_VERSION}/tags",
                    "skill_download": "/download/skill.zip",
                },
            }
        )

    @mcp_server.custom_route(f"/{API_VERSION}/health", methods=["GET"])
    async def health_handler(request: Request) -> JSONResponse:
        """Report versioned runtime diagnostics and declarative flat v1 contract readiness."""
        started = time.perf_counter()
        sample_errors = validate_page({})
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return JSONResponse(
            {
                "status": "ok",
                "service": BUILD_INFO["service"],
                "api_version": API_VERSION,
                "schema_version": SCHEMA_VERSION,
                "commit_short": BUILD_INFO["commit_short"],
                "runtime": "cloudflare-python-worker",
                "field_count": FIELD_COUNT,
                "probe_error_count": len(sample_errors),
                "probe_ms": round(elapsed_ms, 3),
            }
        )

    @mcp_server.custom_route("/download/skill.zip", methods=["GET"])
    async def skill_zip_handler(request: Request) -> Response:
        """Serve the distributable agent skill package from R2, publicly.

        The zip is published by CI after every deploy; until the first
        publish this returns 404 with a hint instead of an empty file.
        """
        blob = await blobs.get(SKILL_ZIP_BLOB_KEY)
        if blob is None:
            return JSONResponse(
                {
                    "error": "skill package not published yet",
                    "hint": "The skill package is published to R2 by CI after a deploy; check the latest deploy run.",
                    "key": SKILL_ZIP_BLOB_KEY,
                },
                status_code=404,
            )
        return Response(
            content=blob.data,
            media_type=SKILL_ZIP_MEDIA_TYPE,
            headers={
                "Content-Disposition": 'attachment; filename="skill.zip"',
                "Cache-Control": "public, max-age=300",
            },
        )

    app = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    for route in build_internal_api_routes(storage, email_store, query_store, blobs, reviewer):
        app.router.routes.append(route)

    app.user_middleware.insert(
        0,
        Middleware(
            AuthMiddleware,
            identity_adapter=identity_adapter,
            trusted_ip_headers=trusted_ip_headers,
        ),
    )
    app.user_middleware.insert(0, Middleware(ApiVersionHeaderMiddleware))
    app.middleware_stack = app.build_middleware_stack()
    return app


def create_asgi_app() -> Starlette:
    """Create a standalone local ASGI application backed by in-memory SQLite and MemoryBlobStore."""
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    query_store = SqliteQueryStore(storage.connection)
    blobs = MemoryBlobStore()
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
        email_store=email_store,
        query_store=query_store,
        blobs=blobs,
        reviewer=reviewer,
        trusted_ip_headers=CLOUDFLARE_TRUSTED_IP_HEADERS,
    )


def _create_worker_stores(
    env: Any,
) -> tuple[WikiStorage, EmailAssetStore, QueryStore, BlobStore]:
    """Build D1 + R2 storage adapters when Worker bindings are present, else local fallbacks."""
    db_binding = getattr(env, "WIKI_DB", None) if env is not None else None
    bucket_binding = getattr(env, "WIKI_BLOBS", None) if env is not None else None

    if db_binding is not None:
        storage: WikiStorage = D1WikiStorage(db_binding)
        email_store: EmailAssetStore = D1EmailAssetStore(db_binding)
        query_store: QueryStore = D1QueryStore(db_binding)
    else:
        sqlite_store = SqliteWikiStorage.in_memory()
        storage = sqlite_store
        email_store = SqliteEmailAssetStore(sqlite_store.connection)
        query_store = SqliteQueryStore(sqlite_store.connection)

    blobs: BlobStore = (
        R2BlobStore(bucket_binding) if bucket_binding is not None else MemoryBlobStore()
    )
    return storage, email_store, query_store, blobs


def create_worker_asgi_app(env: Any) -> Starlette:
    """Create the Cloudflare Worker ASGI application bound to D1, R2, and OpenAI reviewer."""
    storage, email_store, query_store, blobs = _create_worker_stores(env)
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
        email_store=email_store,
        query_store=query_store,
        blobs=blobs,
        reviewer=reviewer,
        trusted_ip_headers=CLOUDFLARE_TRUSTED_IP_HEADERS,
    )


class Default(WorkerEntrypoint):
    """Cloudflare Python Worker entrypoint handling HTTP, MCP, internal API, Email, and Cron."""

    _app: Starlette | None = None

    def _get_app(self) -> Starlette:
        """Lazily initialize the ASGI app after Worker startup with live env bindings."""
        if self._app is None:
            self._app = create_worker_asgi_app(self.env)
        return self._app

    async def fetch(self, request: Any) -> Any:
        """Handle incoming HTTP, internal API, and MCP requests via Cloudflare's ASGI bridge."""
        return await asgi.fetch(self._get_app(), request, self.env)

    async def email(self, message: Any, env: Any, ctx: Any) -> None:
        """Cloudflare Email Routing handler preserving raw email and attachments in pending."""
        _, email_store, _, blobs = _create_worker_stores(env or self.env)
        raw_bytes = await _read_js_stream_bytes(message.raw)
        envelope_from = str(getattr(message, "from_", None) or getattr(message, "from", "") or "")
        envelope_to = str(getattr(message, "to", "") or "")
        await ingest_raw_email(email_store, blobs, raw_bytes, envelope_from, envelope_to)

    async def scheduled(self, controller: Any, env: Any, ctx: Any) -> None:
        """Cloudflare Cron Trigger entrypoint persisting unattended public health scans."""
        storage, _, query_store, _ = _create_worker_stores(env or self.env)
        record = await run_and_record_health_scan(
            storage=storage,
            query_store=query_store,
            principal=ANONYMOUS_PRINCIPAL,
            source_ip=None,
            trigger_source="cron",
            as_of_date=None,
        )
        logger.info(
            "Scheduled health scan %s persisted: scanned=%d past_review=%d broken=%d isolated=%d",
            record.run_id,
            record.scanned_page_count,
            record.past_review_by_count,
            record.broken_inclusion_count,
            record.isolated_page_count,
        )
