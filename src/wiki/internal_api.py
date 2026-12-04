"""Internal HTTP Wiki API connected to shared submission and email ingestion pipelines.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

import json
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from wiki.auth import Action, evaluate_access, get_current_security_state
from wiki.blobs import BlobStore
from wiki.email_ingest import (
    PENDING_QUEUE_RESOURCE,
    ingest_raw_email,
    retrieve_original_asset_authorized,
)
from wiki.review import ContentReviewer
from wiki.storage import EmailAssetStore, WikiStorage
from wiki.submission import (
    delete_wiki_page,
    list_wiki_revisions,
    lock_wiki_page,
    read_wiki_page,
    submit_wiki_version,
    unlock_wiki_page,
)


def build_internal_api_routes(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    blobs: BlobStore,
    reviewer: ContentReviewer,
) -> list[Route]:
    """Create Starlette routes exposing submission, email ingest, and original retrieval."""

    async def submit_handler(request: Request) -> JSONResponse:
        """Accept a formal 46-field submission from a background agent over internal HTTP API."""
        try:
            body: Any = await request.json()
        except json.JSONDecodeError as exc:
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": f"Invalid JSON: {exc}"},
                status_code=400,
            )

        if not isinstance(body, dict) or not isinstance(body.get("page"), dict):
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "Request body must be a JSON object with a 'page' object.",
                },
                status_code=400,
            )

        raw_base = body.get("base_revision")
        if raw_base is None:
            base_revision: int | None = None
        elif isinstance(raw_base, int) and not isinstance(raw_base, bool):
            base_revision = raw_base
        else:
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "base_revision must be an integer or null.",
                },
                status_code=400,
            )

        raw_restricted = body.get("read_restricted")
        if raw_restricted is None:
            requested_restricted: bool | None = None
        elif isinstance(raw_restricted, bool):
            requested_restricted = raw_restricted
        else:
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "read_restricted must be a boolean or null.",
                },
                status_code=400,
            )

        sec = get_current_security_state()
        result = await submit_wiki_version(
            storage=storage,
            reviewer=reviewer,
            principal=sec.principal,
            source_ip=sec.source_ip,
            page=body["page"],
            base_revision=base_revision,
            requested_read_restricted=requested_restricted,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def read_handler(request: Request) -> JSONResponse:
        """Read latest or historical revision of a Wiki page."""
        page_id = request.path_params["page_id"]
        rev_param = request.query_params.get("revision")
        revision: int | None = None
        if rev_param is not None:
            try:
                revision = int(rev_param)
            except ValueError:
                return JSONResponse(
                    {"ok": False, "status": "validation_failed", "message": "revision must be int"},
                    status_code=400,
                )
        sec = get_current_security_state()
        result = await read_wiki_page(storage, sec.principal, sec.source_ip, page_id, revision)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def revisions_handler(request: Request) -> JSONResponse:
        """List timeline revisions for a Wiki page."""
        page_id = request.path_params["page_id"]
        sec = get_current_security_state()
        result = await list_wiki_revisions(storage, sec.principal, sec.source_ip, page_id)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def lock_handler(request: Request) -> JSONResponse:
        """Lock a page against modifications."""
        page_id = request.path_params["page_id"]
        sec = get_current_security_state()
        result = await lock_wiki_page(storage, sec.principal, sec.source_ip, page_id)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def unlock_handler(request: Request) -> JSONResponse:
        """Unlock a locked page."""
        page_id = request.path_params["page_id"]
        sec = get_current_security_state()
        result = await unlock_wiki_page(storage, sec.principal, sec.source_ip, page_id)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def delete_handler(request: Request) -> JSONResponse:
        """Soft-delete a page while retaining timeline history."""
        page_id = request.path_params["page_id"]
        sec = get_current_security_state()
        result = await delete_wiki_page(storage, sec.principal, sec.source_ip, page_id)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def ingest_email_handler(request: Request) -> JSONResponse:
        """Ingest a raw RFC-5322 email into immutable asset storage and pending queue."""
        sec = get_current_security_state()
        if not sec.principal.authenticated:
            return JSONResponse(
                {"ok": False, "status": "unauthenticated", "message": "Authentication required."},
                status_code=401,
            )
        rules = await storage.list_access_rules()
        decision = evaluate_access(
            rules, sec.principal, Action.WRITE, PENDING_QUEUE_RESOURCE, sec.source_ip
        )
        if not decision.allowed:
            return JSONResponse(
                {"ok": False, "status": "forbidden", "message": f"Forbidden: {decision.reason}"},
                status_code=403,
            )

        raw_eml = await request.body()
        if not raw_eml:
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": "Empty raw email payload."},
                status_code=400,
            )
        envelope_from = request.headers.get("x-envelope-from", "")
        envelope_to = request.headers.get("x-envelope-to", "")
        record = await ingest_raw_email(email_store, blobs, raw_eml, envelope_from, envelope_to)
        return JSONResponse(
            {
                "ok": True,
                "status": record.status,
                "email_id": record.email_id,
                "message_id": record.message_id,
                "raw_asset_id": record.raw_asset_id,
                "attachments": list(record.attachments),
            },
            status_code=201,
        )

    async def get_asset_handler(request: Request) -> JSONResponse:
        """Retrieve a retained original asset after enforcing read permissions."""
        asset_id = request.path_params["asset_id"]
        citing_page_id = request.query_params.get("page_id")
        locator = request.query_params.get("locator")
        sec = get_current_security_state()
        result = await retrieve_original_asset_authorized(
            storage=storage,
            email_store=email_store,
            blobs=blobs,
            principal=sec.principal,
            source_ip=sec.source_ip,
            asset_id=asset_id,
            citing_page_id=citing_page_id,
            locator=locator,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    return [
        Route("/api/v1/pages/submit", submit_handler, methods=["POST"]),
        Route("/api/v1/pages/{page_id}", read_handler, methods=["GET"]),
        Route("/api/v1/pages/{page_id}/revisions", revisions_handler, methods=["GET"]),
        Route("/api/v1/pages/{page_id}/lock", lock_handler, methods=["POST"]),
        Route("/api/v1/pages/{page_id}/unlock", unlock_handler, methods=["POST"]),
        Route("/api/v1/pages/{page_id}", delete_handler, methods=["DELETE"]),
        Route("/api/v1/emails/ingest", ingest_email_handler, methods=["POST"]),
        Route("/api/v1/assets/{asset_id}", get_asset_handler, methods=["GET"]),
    ]
