"""Internal HTTP Wiki API connected to shared submission and email ingestion pipelines.

# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [PLANS]: 5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 4. Email ingestion preserves original messages and attachments in pending. An authorized agent can process them through MCP. After a successful formal submission, pending can be cleared while cited originals remain retrievable. Retried processing cannot create duplicate formal versions or discard evidence.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Literal

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from wiki.auth import (
    DEFAULT_MIN_PASSWORD_LENGTH,
    Action,
    evaluate_access,
    get_current_security_state,
    is_admin_principal,
    is_email_verified_principal,
    normalize_email,
    resolve_min_password_length,
    unverified_email_message,
)
from wiki.auth_pages import build_email_verified_html, build_password_reset_form_html
from wiki.blobs import BlobStore
from wiki.email_ingest import (
    MAX_RAW_EMAIL_BYTES,
    PENDING_QUEUE_RESOURCE,
    ingest_raw_email,
    retrieve_original_asset_authorized,
)
from wiki.jmap_mail import JmapMailError, JmapMailSender, JmapTransport, build_jmap_mail_sender
from wiki.maintenance import backfill_vector_index, inspect_wiki_health, run_maintenance_update
from wiki.oauth_service import (
    create_my_oauth_client,
    list_my_oauth_clients,
    revoke_my_oauth_client,
)
from wiki.password_breach import PasswordBreachChecker
from wiki.review import ContentReviewer, HttpJsonPoster, test_openai_connection
from wiki.search_graph import (
    analyze_page_impact,
    find_pages_by_source,
    find_pages_by_tags,
    find_similar_wiki_pages,
    list_wiki_tags,
    query_wiki_graph,
    search_wiki_pages,
)
from wiki.storage import EmailAssetStore, QueryStore, UserStore, WikiStorage
from wiki.storage.settings_store import RuntimeConfigHolder, RuntimeSiteConfig, mask_secret
from wiki.submission import (
    delete_wiki_page,
    diff_wiki_revisions,
    list_wiki_revisions,
    lock_wiki_page,
    read_wiki_page,
    submit_wiki_version,
    unlock_wiki_page,
)
from wiki.user_service import (
    admin_create_user,
    admin_list_users,
    admin_update_user,
    confirm_password_reset,
    create_my_mcp_token,
    get_my_profile,
    list_my_tokens,
    login_local_user,
    register_local_user,
    request_password_reset,
    revoke_my_token,
    set_my_password,
    setup_initial_admin,
    utc_now_iso,
    verify_email_address,
)
from wiki.vector_index import VectorIndex

_MAX_JSON_BODY_BYTES = 2 * 1024 * 1024
_AUTH_HTML_HEADERS: dict[str, str] = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"
    ),
}


def build_internal_api_routes(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    query_store: QueryStore,
    blobs: BlobStore,
    reviewer: ContentReviewer,
    vector_index: VectorIndex | None = None,
    user_store: UserStore | None = None,
    bootstrap_admin_emails: Sequence[str] = (),
    allow_self_registration: bool = True,
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
    mailer: JmapMailSender | None = None,
    email_token_secret: str = "",
    public_base_url: str = "",
    allowed_email_senders: Sequence[str] = (),
    runtime_config_holder: RuntimeConfigHolder | None = None,
    llm_test_poster: HttpJsonPoster | None = None,
    jmap_transport: JmapTransport | None = None,
) -> list[Route]:
    """Create Starlette routes exposing submission, email ingest, and original retrieval."""

    clean_public_base = public_base_url.strip().rstrip("/")

    async def _effective_mailer() -> JmapMailSender | None:
        if runtime_config_holder is not None and jmap_transport is not None:
            cfg = await runtime_config_holder.get()
            dynamic_mailer = build_jmap_mail_sender(
                session_url=cfg.jmap_session_url,
                username=cfg.jmap_username,
                password=cfg.jmap_password,
                from_email=cfg.jmap_from_email or None,
                transport=jmap_transport,
            )
            if dynamic_mailer is not None:
                return dynamic_mailer
        return mailer

    def _serialize_admin_settings(cfg: RuntimeSiteConfig, base: str) -> dict[str, Any]:
        return {
            "ok": True,
            "llm_base_url": cfg.llm_base_url,
            "llm_model": cfg.llm_model,
            "llm_api_key_configured": bool(cfg.llm_api_key),
            "llm_api_key_masked": mask_secret(cfg.llm_api_key),
            "llm_api_key_source": cfg.llm_api_key_source,
            "allow_self_registration": cfg.allow_self_registration,
            "email_allowed_senders": ",".join(cfg.email_allowed_senders),
            "public_base_url": cfg.public_base_url,
            "memit_email_token_secret_configured": bool(cfg.memit_email_token_secret),
            "memit_email_token_secret_masked": mask_secret(cfg.memit_email_token_secret),
            "memit_email_token_secret_source": cfg.memit_email_token_secret_source,
            "jmap_session_url": cfg.jmap_session_url,
            "jmap_username": cfg.jmap_username,
            "jmap_password_configured": bool(cfg.jmap_password),
            "jmap_password_masked": mask_secret(cfg.jmap_password),
            "jmap_password_source": cfg.jmap_password_source,
            "jmap_from_email": cfg.jmap_from_email,
            "password_min_length": cfg.password_min_length,
            "force_https_redirect": cfg.force_https_redirect,
            "oidc_issuer": cfg.oidc_issuer,
            "oidc_audience": cfg.oidc_audience,
            "oidc_jwks_url": cfg.oidc_jwks_url,
            "oidc_algorithms": ",".join(cfg.oidc_algorithms),
            "oidc_actor_claim": cfg.oidc_actor_claim,
            "oidc_roles_claim": cfg.oidc_roles_claim,
            "oidc_provider_name": cfg.oidc_provider_name,
            "mcp_endpoint": f"{base}/mcp",
            "skill_download_url": f"{base}/download/skill.zip",
        }

    def _request_base_url(request: Request) -> str:
        """Public base URL of this deployment (prefers configured PUBLIC_BASE_URL)."""
        live_base = (
            runtime_config_holder.current.public_base_url
            if runtime_config_holder is not None
            else clean_public_base
        )
        if live_base:
            return live_base
        url = request.url
        return f"{url.scheme}://{url.netloc}"

    async def _read_bounded_body(request: Request, max_bytes: int) -> bytes | JSONResponse:
        """Read request body up to max_bytes, rejecting oversized payloads with 413."""
        raw_cl = request.headers.get("content-length", "").strip()
        if raw_cl:
            try:
                if int(raw_cl) > max_bytes:
                    return JSONResponse(
                        {"ok": False, "status": "payload_too_large", "message": "Request body too large."},
                        status_code=413,
                    )
            except ValueError:
                pass
        raw = await request.body()
        if len(raw) > max_bytes:
            return JSONResponse(
                {"ok": False, "status": "payload_too_large", "message": "Request body too large."},
                status_code=413,
            )
        return raw

    async def submit_handler(request: Request) -> JSONResponse:
        """Accept a formal flat v1 submission from a background agent over internal HTTP API."""
        raw = await _read_bounded_body(request, _MAX_JSON_BODY_BYTES)
        if isinstance(raw, JSONResponse):
            return raw
        try:
            body: Any = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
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

        raw_confirm = body.get("confirm_new_page", False)
        if not isinstance(raw_confirm, bool):
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "confirm_new_page must be a boolean.",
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
            vector_index=vector_index,
            query_store=query_store,
            confirm_new_page=raw_confirm,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def read_handler(request: Request) -> JSONResponse:
        """Read latest or historical revision of a Wiki page with optional flat fields projection."""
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
        raw_fields = request.query_params.get("fields")
        fields = [f.strip() for f in raw_fields.split(",") if f.strip()] if raw_fields else None
        sec = get_current_security_state()
        result = await read_wiki_page(
            storage, sec.principal, sec.source_ip, page_id, revision, fields=fields
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def diff_handler(request: Request) -> JSONResponse:
        """Diff two revisions of a readable Wiki page."""
        page_id = request.path_params["page_id"]
        try:
            from_rev = int(request.query_params["from"])
            to_rev = int(request.query_params["to"])
        except (KeyError, ValueError):
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "Integer query parameters 'from' and 'to' are required.",
                },
                status_code=400,
            )
        sec = get_current_security_state()
        result = await diff_wiki_revisions(
            storage, sec.principal, sec.source_ip, page_id, from_rev, to_rev
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def impact_handler(request: Request) -> JSONResponse:
        """Analyze 4-dimensional cross-page impact for a readable Wiki page."""
        page_id = request.path_params["page_id"]
        sec = get_current_security_state()
        impact = await analyze_page_impact(
            storage, query_store, sec.principal, sec.source_ip, page_id
        )
        if impact is None:
            return JSONResponse(
                {"ok": False, "status": "not_found", "message": f"Page {page_id!r} not found."},
                status_code=404,
            )
        return JSONResponse(impact, status_code=200)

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
        result = await delete_wiki_page(
            storage, sec.principal, sec.source_ip, page_id, vector_index=vector_index
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def ingest_email_handler(request: Request) -> JSONResponse:
        """Ingest a raw RFC-5322 email into immutable asset storage and pending queue."""
        sec = get_current_security_state()
        if not sec.principal.authenticated:
            return JSONResponse(
                {"ok": False, "status": "unauthenticated", "message": "Authentication required."},
                status_code=401,
            )
        if not is_email_verified_principal(sec.principal):
            return JSONResponse(
                {
                    "ok": False,
                    "status": "forbidden",
                    "message": unverified_email_message(sec.principal, "writing"),
                },
                status_code=403,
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

        raw_eml = await _read_bounded_body(request, MAX_RAW_EMAIL_BYTES)
        if isinstance(raw_eml, JSONResponse):
            return raw_eml
        if not raw_eml:
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": "Empty raw email payload."},
                status_code=400,
            )
        envelope_from = request.headers.get("x-envelope-from", "")
        envelope_to = request.headers.get("x-envelope-to", "")
        effective_senders: Sequence[str] = (
            (await runtime_config_holder.get()).email_allowed_senders
            if runtime_config_holder is not None
            else allowed_email_senders
        )
        try:
            record = await ingest_raw_email(
                email_store,
                blobs,
                raw_eml,
                envelope_from,
                envelope_to,
                allowed_senders=effective_senders,
            )
        except ValueError as exc:
            return JSONResponse(
                {"ok": False, "status": "forbidden", "message": str(exc)},
                status_code=403,
            )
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
        """Retrieve a retained original asset (or extracted PDF page) after enforcing read perms."""
        asset_id = request.path_params["asset_id"]
        citing_page_id = request.query_params.get("page_id")
        locator = request.query_params.get("locator")
        extract_page = request.query_params.get("extract_page", "false").strip().lower() == "true"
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
            extract_page=extract_page,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def search_handler(request: Request) -> JSONResponse:
        """Search readable Wiki pages by symptoms or task descriptions."""
        query = request.query_params.get("q", "")
        raw_limit = request.query_params.get("limit", "10")
        try:
            limit = int(raw_limit)
        except ValueError:
            limit = 10
        sec = get_current_security_state()
        data = await search_wiki_pages(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            query,
            limit,
            vector_index=vector_index,
        )
        return JSONResponse(data, status_code=200)

    async def similar_handler(request: Request) -> JSONResponse:
        """Find similar existing readable pages before creating a new page."""
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        sec = get_current_security_state()
        try:
            limit = int(body.get("limit", 10))
        except (TypeError, ValueError):
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": "limit must be an integer."},
                status_code=422,
            )
        data = await find_similar_wiki_pages(
            storage=storage,
            query_store=query_store,
            principal=sec.principal,
            source_ip=sec.source_ip,
            title=str(body.get("title", "")),
            symptoms=[str(x) for x in body.get("symptoms", [])],
            search_phrases=[str(x) for x in body.get("search_phrases", [])],
            tags=[str(x) for x in body.get("tags", [])],
            limit=limit,
            vector_index=vector_index,
        )
        return JSONResponse(data, status_code=200)

    async def list_tags_handler(request: Request) -> JSONResponse:
        """List existing canonical tags and usage counts across readable pages."""
        prefix = request.query_params.get("prefix")
        try:
            limit = int(request.query_params.get("limit", "100"))
        except ValueError:
            limit = 100
        sec = get_current_security_state()
        data = await list_wiki_tags(
            storage, query_store, sec.principal, sec.source_ip, prefix, limit
        )
        return JSONResponse(data, status_code=200)

    async def find_pages_by_tags_handler(request: Request) -> JSONResponse:
        """Find all readable pages using canonical tags (plural 'tags' query param)."""
        raw_tags = request.query_params.get("tags") or ""
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
        raw_match = (request.query_params.get("match") or "all").strip().lower()
        match_mode: Literal["all", "any"] = "any" if raw_match == "any" else "all"
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            limit = 50
        sec = get_current_security_state()
        data = await find_pages_by_tags(
            storage, query_store, sec.principal, sec.source_ip, tags, match_mode, limit
        )
        return JSONResponse(data, status_code=200)

    async def find_pages_by_source_handler(request: Request) -> JSONResponse:
        """Reverse-lookup readable pages citing a given source_ref and optional locator prefix."""
        source_ref = request.query_params.get("ref") or ""
        locator_prefix = request.query_params.get("locator")
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            limit = 50
        sec = get_current_security_state()
        data = await find_pages_by_source(
            storage, query_store, sec.principal, sec.source_ip, source_ref, locator_prefix, limit
        )
        return JSONResponse(data, status_code=200)

    async def graph_handler(request: Request) -> JSONResponse:
        """Return permission-filtered knowledge graph nodes, explicit relations, and shared_tag links."""
        root_page_id = request.query_params.get("page_id")
        try:
            depth = int(request.query_params.get("depth", "2"))
        except ValueError:
            depth = 2
        include_tag_links = (
            request.query_params.get("include_tag_links", "true").strip().lower() != "false"
        )
        sec = get_current_security_state()
        data = await query_wiki_graph(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            root_page_id,
            depth,
            include_tag_links=include_tag_links,
        )
        return JSONResponse(data, status_code=200)

    async def maintenance_health_handler(request: Request) -> JSONResponse:
        """Inspect active Wiki pages for review_by expiry, broken anchors, and graph health."""
        as_of = request.query_params.get("as_of_date")
        sec = get_current_security_state()
        data = await inspect_wiki_health(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            as_of,
            vector_index=vector_index,
            repair_vectors=is_admin_principal(sec.principal),
        )
        return JSONResponse(data, status_code=200)

    async def maintenance_backfill_vectors_handler(request: Request) -> JSONResponse:
        """(Re-)embed active pages into the vector index (initial load, model change)."""
        try:
            limit = int(request.query_params.get("limit", "100"))
        except ValueError:
            limit = 100
        sec = get_current_security_state()
        if vector_index is None:
            return JSONResponse(
                {
                    "ok": False,
                    "status": "vector_index_unavailable",
                    "message": "No vector index is configured on this deployment.",
                },
                status_code=503,
            )
        data = await backfill_vector_index(
            storage, query_store, vector_index, sec.principal, sec.source_ip, limit
        )
        if data.get("ok"):
            status = 200
        elif data.get("status") == "unauthenticated":
            status = 401
        else:
            status = 403
        return JSONResponse(data, status_code=status)

    async def maintenance_update_handler(request: Request) -> JSONResponse:
        """Execute an unattended background maintenance update through shared review rules."""
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        if not isinstance(body.get("page"), dict):
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": "Missing 'page' object."},
                status_code=400,
            )
        if not isinstance(body.get("base_revision"), int) or isinstance(body.get("base_revision"), bool):
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "Integer 'base_revision' is required.",
                },
                status_code=400,
            )
        sec = get_current_security_state()
        result = await run_maintenance_update(
            storage=storage,
            reviewer=reviewer,
            principal=sec.principal,
            source_ip=sec.source_ip,
            page=body["page"],
            base_revision=int(body["base_revision"]),
            metadata_only=bool(body.get("metadata_only", False)),
            vector_index=vector_index,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def maintenance_runs_handler(request: Request) -> JSONResponse:
        """List persisted unattended maintenance health-scan runs (admin only)."""
        sec = get_current_security_state()
        if not sec.principal.authenticated:
            return JSONResponse(
                {"ok": False, "status": "unauthenticated", "message": "Authentication required."},
                status_code=401,
            )
        if not is_admin_principal(sec.principal):
            return JSONResponse(
                {"ok": False, "status": "forbidden", "message": "Admin privileges required."},
                status_code=403,
            )
        try:
            limit = int(request.query_params.get("limit", "10"))
        except ValueError:
            limit = 10
        runs = await query_store.list_maintenance_runs(limit)
        return JSONResponse(
            {
                "count": len(runs),
                "runs": [
                    {
                        "run_id": r.run_id,
                        "trigger_source": r.trigger_source,
                        "as_of_date": r.as_of_date,
                        "scanned_page_count": r.scanned_page_count,
                        "past_review_by_count": r.past_review_by_count,
                        "broken_inclusion_count": r.broken_inclusion_count,
                        "isolated_page_count": r.isolated_page_count,
                        "created_at": r.created_at,
                    }
                    for r in runs
                ],
            },
            status_code=200,
        )

    async def _read_json_dict(request: Request) -> dict[str, Any] | JSONResponse:
        raw = await _read_bounded_body(request, _MAX_JSON_BODY_BYTES)
        if isinstance(raw, JSONResponse):
            return raw
        try:
            body: Any = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": f"Invalid JSON: {exc}"},
                status_code=400,
            )
        if not isinstance(body, dict):
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": "Body must be a JSON object."},
                status_code=400,
            )
        return body

    def _no_user_store_resp() -> JSONResponse:
        return JSONResponse(
            {
                "ok": False,
                "status": "user_store_unavailable",
                "message": "Unified user store is not configured on this instance.",
            },
            status_code=503,
        )

    async def auth_status_handler(request: Request) -> JSONResponse:
        """Report public registration & auth capability flags (no credentials required)."""
        if runtime_config_holder is not None:
            cfg = await runtime_config_holder.get()
            return JSONResponse(
                {
                    "ok": True,
                    "allow_self_registration": cfg.allow_self_registration,
                    "oidc_configured": bool(cfg.oidc_issuer and cfg.oidc_audience),
                    "email_verification_enabled": bool(
                        cfg.memit_email_token_secret
                        and cfg.jmap_session_url
                        and cfg.jmap_username
                        and cfg.jmap_password
                    ),
                }
            )
        return JSONResponse(
            {
                "ok": True,
                "allow_self_registration": allow_self_registration,
                "oidc_configured": False,
                "email_verification_enabled": bool(email_token_secret and mailer is not None),
            }
        )

    async def auth_register_handler(request: Request) -> JSONResponse:
        """Register a local email+password user account."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        cfg = await runtime_config_holder.get() if runtime_config_holder is not None else None
        result = await register_local_user(
            storage=storage,
            user_store=user_store,
            email=str(body.get("email") or ""),
            password=str(body.get("password") or ""),
            display_name=str(body.get("display_name") or ""),
            bootstrap_admin_emails=cfg.bootstrap_admin_emails if cfg is not None else bootstrap_admin_emails,
            allow_self_registration=cfg.allow_self_registration if cfg is not None else allow_self_registration,
            min_password_length=cfg.password_min_length if cfg is not None else min_password_length,
            breach_checker=breach_checker,
            mailer=await _effective_mailer(),
            base_url=_request_base_url(request),
            token_secret=cfg.memit_email_token_secret if cfg is not None else email_token_secret,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def auth_password_reset_request_handler(request: Request) -> JSONResponse:
        """Request a password-reset email; always a generic success (never reveals existence)."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        cfg = await runtime_config_holder.get() if runtime_config_holder is not None else None
        result = await request_password_reset(
            user_store=user_store,
            email=str(body.get("email") or ""),
            mailer=await _effective_mailer(),
            base_url=_request_base_url(request),
            token_secret=cfg.memit_email_token_secret if cfg is not None else email_token_secret,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def auth_password_reset_confirm_handler(request: Request) -> JSONResponse:
        """Apply a password reset from a signed token."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        cfg = await runtime_config_holder.get() if runtime_config_holder is not None else None
        result = await confirm_password_reset(
            user_store=user_store,
            token=str(body.get("token") or ""),
            new_password=str(body.get("new_password") or ""),
            token_secret=cfg.memit_email_token_secret if cfg is not None else email_token_secret,
            min_password_length=cfg.password_min_length if cfg is not None else min_password_length,
            breach_checker=breach_checker,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def auth_password_reset_form_handler(request: Request) -> HTMLResponse:
        """Serve the minimal self-contained password-reset form for a signed token."""
        token = request.query_params.get("token", "")
        return HTMLResponse(build_password_reset_form_html(token), headers=_AUTH_HTML_HEADERS)

    async def auth_verify_email_handler(request: Request) -> HTMLResponse:
        """Verify an email address from a signed link and report the outcome as a page."""
        token = request.query_params.get("token", "")
        if user_store is None:
            return HTMLResponse(
                build_email_verified_html(
                    False, "User store is not configured on this instance."
                ),
                status_code=503,
                headers=_AUTH_HTML_HEADERS,
            )
        cfg = await runtime_config_holder.get() if runtime_config_holder is not None else None
        result = await verify_email_address(
            user_store=user_store,
            token=token,
            token_secret=cfg.memit_email_token_secret if cfg is not None else email_token_secret,
        )
        return HTMLResponse(
            build_email_verified_html(result.ok, result.message),
            status_code=result.http_status,
            headers=_AUTH_HTML_HEADERS,
        )

    async def admin_test_email_handler(request: Request) -> JSONResponse:
        """Send a test email through the configured JMAP sender (admin only)."""
        sec = get_current_security_state()
        if not is_admin_principal(sec.principal):
            return JSONResponse(
                {"ok": False, "status": "forbidden", "message": "Admin role is required."},
                status_code=403,
            )
        active_mailer = await _effective_mailer()
        if active_mailer is None:
            return JSONResponse(
                {
                    "ok": False,
                    "status": "email_unavailable",
                    "message": (
                        "Outbound email is not configured: set JMAP_SESSION_URL, "
                        "JMAP_USERNAME, and JMAP_PASSWORD."
                    ),
                },
                status_code=503,
            )
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        try:
            to = normalize_email(str(body.get("to") or ""))
        except ValueError as exc:
            return JSONResponse(
                {"ok": False, "status": "validation_failed", "message": str(exc)},
                status_code=422,
            )
        subject = str(body.get("subject") or "memit test email")
        text_body = str(body.get("body") or "This is a test email from memit.")
        try:
            await active_mailer.send_mail(to, subject, text_body)
        except JmapMailError as exc:
            return JSONResponse(
                {"ok": False, "status": "email_send_failed", "message": str(exc)},
                status_code=502,
            )
        return JSONResponse(
            {"ok": True, "status": "sent", "message": f"Test email sent to {to!r}."},
            status_code=200,
        )

    async def auth_login_handler(request: Request) -> JSONResponse:
        """Authenticate with local email+password and issue a session Bearer token."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        result = await login_local_user(
            user_store=user_store,
            email=str(body.get("email") or ""),
            password=str(body.get("password") or ""),
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_handler(request: Request) -> JSONResponse:
        """Return the authenticated user's unified profile (local or OIDC-bound)."""
        if user_store is None:
            return _no_user_store_resp()
        sec = get_current_security_state()
        result = await get_my_profile(user_store, sec.principal)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_password_handler(request: Request) -> JSONResponse:
        """Set or change the authenticated user's local password."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        sec = get_current_security_state()
        current_pw = body.get("current_password")
        result = await set_my_password(
            user_store=user_store,
            principal=sec.principal,
            new_password=str(body.get("new_password") or ""),
            current_password=str(current_pw) if current_pw is not None else None,
            min_password_length=min_password_length,
            breach_checker=breach_checker,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_create_token_handler(request: Request) -> JSONResponse:
        """Generate a personal MCP Bearer token for the authenticated user."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        raw_days = body.get("expires_in_days")
        if raw_days is not None and (not isinstance(raw_days, int) or isinstance(raw_days, bool)):
            return JSONResponse(
                {
                    "ok": False,
                    "status": "validation_failed",
                    "message": "expires_in_days must be an integer or null.",
                },
                status_code=422,
            )
        sec = get_current_security_state()
        result = await create_my_mcp_token(
            user_store=user_store,
            principal=sec.principal,
            name=str(body.get("name") or "mcp-client"),
            expires_in_days=raw_days,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_list_tokens_handler(request: Request) -> JSONResponse:
        """List personal MCP/session tokens owned by the authenticated user."""
        if user_store is None:
            return _no_user_store_resp()
        include_revoked = request.query_params.get("include_revoked", "false").lower() == "true"
        sec = get_current_security_state()
        result = await list_my_tokens(user_store, sec.principal, include_revoked)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_revoke_token_handler(request: Request) -> JSONResponse:
        """Revoke a personal token by token_id."""
        if user_store is None:
            return _no_user_store_resp()
        token_id = request.path_params["token_id"]
        sec = get_current_security_state()
        result = await revoke_my_token(user_store, sec.principal, token_id)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_create_oauth_client_handler(request: Request) -> JSONResponse:
        """Create an OAuth 2.0 client owned by the authenticated user."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        sec = get_current_security_state()
        result = await create_my_oauth_client(
            user_store=user_store,
            principal=sec.principal,
            client_name=str(body.get("client_name") or "Cloud MCP"),
            redirect_uris_text=str(body.get("redirect_uris_text") or ""),
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_list_oauth_clients_handler(request: Request) -> JSONResponse:
        """List OAuth 2.0 clients owned by the authenticated user."""
        if user_store is None:
            return _no_user_store_resp()
        include_revoked = request.query_params.get("include_revoked", "false").lower() == "true"
        sec = get_current_security_state()
        result = await list_my_oauth_clients(user_store, sec.principal, include_revoked)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def users_me_revoke_oauth_client_handler(request: Request) -> JSONResponse:
        """Revoke an OAuth 2.0 client owned by the authenticated user."""
        if user_store is None:
            return _no_user_store_resp()
        client_id = request.path_params["client_id"]
        sec = get_current_security_state()
        result = await revoke_my_oauth_client(user_store, sec.principal, client_id)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def admin_list_users_handler(request: Request) -> JSONResponse:
        """List all platform users (admin only)."""
        if user_store is None:
            return _no_user_store_resp()
        try:
            limit = int(request.query_params.get("limit", "100"))
        except ValueError:
            limit = 100
        sec = get_current_security_state()
        result = await admin_list_users(user_store, sec.principal, limit)
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def admin_create_user_handler(request: Request) -> JSONResponse:
        """Create/pre-provision a unified user account (admin only)."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        raw_roles = body.get("roles")
        roles = [str(r) for r in raw_roles] if isinstance(raw_roles, list) else ["user"]
        raw_pw = body.get("password")
        sec = get_current_security_state()
        result = await admin_create_user(
            storage=storage,
            user_store=user_store,
            principal=sec.principal,
            email=str(body.get("email") or ""),
            display_name=str(body.get("display_name") or ""),
            password=str(raw_pw) if raw_pw is not None else None,
            roles=roles,
            min_password_length=min_password_length,
            breach_checker=breach_checker,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def admin_update_user_handler(request: Request) -> JSONResponse:
        """Update user roles, active/disabled status, display_name, or password (admin only)."""
        if user_store is None:
            return _no_user_store_resp()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        target_user_id = request.path_params["user_id"]
        raw_roles = body.get("roles")
        roles = [str(r) for r in raw_roles] if isinstance(raw_roles, list) else None
        raw_pw = body.get("password")
        raw_name = body.get("display_name")
        raw_status = body.get("status")
        sec = get_current_security_state()
        result = await admin_update_user(
            storage=storage,
            user_store=user_store,
            principal=sec.principal,
            target_user_id=target_user_id,
            display_name=str(raw_name) if raw_name is not None else None,
            roles=roles,
            status=str(raw_status) if raw_status is not None else None,
            password=str(raw_pw) if raw_pw is not None else None,
            min_password_length=min_password_length,
            breach_checker=breach_checker,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    async def admin_bootstrap_status_handler(request: Request) -> JSONResponse:
        """Report flat setup/bootstrap status for /admin, auto-creating missing tables."""
        if user_store is None:
            return _no_user_store_resp()
        cfg = (
            await runtime_config_holder.get()
            if runtime_config_holder is not None
            else None
        )
        try:
            user_count = await user_store.count_users()
        except Exception:
            if runtime_config_holder is not None:
                cfg = await runtime_config_holder.reload()
            user_count = await user_store.count_users()
        sec = get_current_security_state()
        return JSONResponse(
            {
                "ok": True,
                "schema_ready": True,
                "has_admin": user_count > 0,
                "setup_locked": user_count > 0,
                "llm_configured": bool(
                    cfg is not None and cfg.llm_base_url and cfg.llm_model and cfg.llm_api_key
                ),
                "llm_api_key_source": cfg.llm_api_key_source if cfg is not None else "none",
                "authenticated": sec.principal.authenticated,
                "is_admin": is_admin_principal(sec.principal),
            }
        )

    async def admin_setup_register_handler(request: Request) -> JSONResponse:
        """Create the first verified admin account when setup is unlocked."""
        if user_store is None:
            return _no_user_store_resp()
        if runtime_config_holder is not None:
            await runtime_config_holder.get()
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        result = await setup_initial_admin(
            storage=storage,
            user_store=user_store,
            email=str(body.get("email") or ""),
            password=str(body.get("password") or ""),
            display_name=str(body.get("display_name") or ""),
            min_password_length=min_password_length,
            breach_checker=breach_checker,
            bootstrap_admin_emails=bootstrap_admin_emails,
        )
        return JSONResponse(result.to_dict(), status_code=result.http_status)

    def _require_admin() -> JSONResponse | None:
        sec = get_current_security_state()
        if not sec.principal.authenticated:
            return JSONResponse(
                {"ok": False, "status": "unauthorized", "message": "Authentication required."},
                status_code=401,
            )
        if not is_admin_principal(sec.principal):
            return JSONResponse(
                {"ok": False, "status": "forbidden", "message": "Admin role required."},
                status_code=403,
            )
        return None

    async def admin_get_settings_handler(request: Request) -> JSONResponse:
        """Return flat /admin settings without exposing raw secrets."""
        denied = _require_admin()
        if denied is not None:
            return denied
        if runtime_config_holder is None:
            return JSONResponse(
                {"ok": False, "status": "unavailable", "message": "Site settings store unavailable."},
                status_code=503,
            )
        cfg = await runtime_config_holder.get()
        return JSONResponse(_serialize_admin_settings(cfg, _request_base_url(request)))

    async def admin_put_settings_handler(request: Request) -> JSONResponse:
        """Update flat site settings in D1/SQLite (admin only)."""
        denied = _require_admin()
        if denied is not None:
            return denied
        if runtime_config_holder is None:
            return JSONResponse(
                {"ok": False, "status": "unavailable", "message": "Site settings store unavailable."},
                status_code=503,
            )
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        updates: dict[str, str] = {}
        for url_key in ("llm_base_url", "public_base_url", "jmap_session_url", "oidc_issuer", "oidc_jwks_url"):
            if url_key in body:
                updates[url_key] = str(body[url_key] or "").strip().rstrip("/")
        for str_key in (
            "llm_model",
            "email_allowed_senders",
            "jmap_username",
            "jmap_from_email",
            "oidc_audience",
            "oidc_algorithms",
            "oidc_actor_claim",
            "oidc_roles_claim",
            "oidc_provider_name",
        ):
            if str_key in body:
                updates[str_key] = str(body[str_key] or "").strip()
        for secret_key in ("llm_api_key", "memit_email_token_secret", "jmap_password"):
            if secret_key in body:
                raw_secret = str(body[secret_key] or "").strip()
                if raw_secret:
                    updates[secret_key] = raw_secret
        for bool_key in ("allow_self_registration", "force_https_redirect"):
            if bool_key in body:
                updates[bool_key] = "true" if bool(body[bool_key]) else "false"
        if "password_min_length" in body:
            raw_len = str(body["password_min_length"] or "").strip()
            if raw_len:
                try:
                    updates["password_min_length"] = str(resolve_min_password_length(raw_len))
                except ValueError as exc:
                    return JSONResponse(
                        {"ok": False, "status": "validation_failed", "message": str(exc)},
                        status_code=422,
                    )
        cfg = await runtime_config_holder.update(updates, utc_now_iso())
        return JSONResponse(_serialize_admin_settings(cfg, _request_base_url(request)))

    async def admin_test_llm_handler(request: Request) -> JSONResponse:
        """Test OpenAI-compatible LLM connectivity from /admin (admin only)."""
        denied = _require_admin()
        if denied is not None:
            return denied
        if llm_test_poster is None:
            return JSONResponse(
                {"ok": False, "message": "HTTP poster unavailable for LLM connection test."},
                status_code=503,
            )
        body = await _read_json_dict(request)
        if isinstance(body, JSONResponse):
            return body
        cfg = await runtime_config_holder.get() if runtime_config_holder is not None else None
        base_url = str(body.get("llm_base_url") or (cfg.llm_base_url if cfg else "")).strip()
        model = str(body.get("llm_model") or (cfg.llm_model if cfg else "")).strip()
        api_key = str(body.get("llm_api_key") or "").strip() or (cfg.llm_api_key if cfg else "")
        ok, message = await test_openai_connection(
            base_url=base_url,
            model=model,
            api_key=api_key,
            poster=llm_test_poster,
            timeout_seconds=15.0,
        )
        return JSONResponse({"ok": ok, "message": message}, status_code=200 if ok else 400)

    return [
        Route("/api/v1/auth/status", auth_status_handler, methods=["GET"]),
        Route("/api/v1/auth/register", auth_register_handler, methods=["POST"]),
        Route("/api/v1/auth/login", auth_login_handler, methods=["POST"]),
        Route(
            "/api/v1/auth/password-reset/request",
            auth_password_reset_request_handler,
            methods=["POST"],
        ),
        Route(
            "/api/v1/auth/password-reset/confirm",
            auth_password_reset_confirm_handler,
            methods=["POST"],
        ),
        Route(
            "/api/v1/auth/password-reset/form",
            auth_password_reset_form_handler,
            methods=["GET"],
        ),
        Route("/api/v1/auth/verify-email", auth_verify_email_handler, methods=["GET"]),
        Route("/api/v1/admin/bootstrap-status", admin_bootstrap_status_handler, methods=["GET"]),
        Route("/api/v1/admin/setup/register", admin_setup_register_handler, methods=["POST"]),
        Route("/api/v1/admin/settings", admin_get_settings_handler, methods=["GET"]),
        Route("/api/v1/admin/settings", admin_put_settings_handler, methods=["PUT"]),
        Route("/api/v1/admin/settings/test-llm", admin_test_llm_handler, methods=["POST"]),
        Route("/api/v1/admin/test-email", admin_test_email_handler, methods=["POST"]),
        Route("/api/v1/users/me", users_me_handler, methods=["GET"]),
        Route("/api/v1/users/me/password", users_me_password_handler, methods=["POST"]),
        Route("/api/v1/users/me/tokens", users_me_create_token_handler, methods=["POST"]),
        Route("/api/v1/users/me/tokens", users_me_list_tokens_handler, methods=["GET"]),
        Route("/api/v1/users/me/tokens/{token_id}", users_me_revoke_token_handler, methods=["DELETE"]),
        Route(
            "/api/v1/users/me/oauth-clients",
            users_me_create_oauth_client_handler,
            methods=["POST"],
        ),
        Route(
            "/api/v1/users/me/oauth-clients",
            users_me_list_oauth_clients_handler,
            methods=["GET"],
        ),
        Route(
            "/api/v1/users/me/oauth-clients/{client_id}",
            users_me_revoke_oauth_client_handler,
            methods=["DELETE"],
        ),
        Route("/api/v1/admin/users", admin_list_users_handler, methods=["GET"]),
        Route("/api/v1/admin/users", admin_create_user_handler, methods=["POST"]),
        Route("/api/v1/admin/users/{user_id}", admin_update_user_handler, methods=["PATCH"]),
        Route("/api/v1/pages/submit", submit_handler, methods=["POST"]),
        Route("/api/v1/pages/{page_id}", read_handler, methods=["GET"]),
        Route("/api/v1/pages/{page_id}/revisions", revisions_handler, methods=["GET"]),
        Route("/api/v1/pages/{page_id}/diff", diff_handler, methods=["GET"]),
        Route("/api/v1/pages/{page_id}/impact", impact_handler, methods=["GET"]),
        Route("/api/v1/pages/{page_id}/lock", lock_handler, methods=["POST"]),
        Route("/api/v1/pages/{page_id}/unlock", unlock_handler, methods=["POST"]),
        Route("/api/v1/pages/{page_id}", delete_handler, methods=["DELETE"]),
        Route("/api/v1/emails/ingest", ingest_email_handler, methods=["POST"]),
        Route("/api/v1/assets/{asset_id}", get_asset_handler, methods=["GET"]),
        Route("/api/v1/search", search_handler, methods=["GET"]),
        Route("/api/v1/search/similar", similar_handler, methods=["POST"]),
        Route("/api/v1/tags", list_tags_handler, methods=["GET"]),
        Route("/api/v1/tags/pages", find_pages_by_tags_handler, methods=["GET"]),
        Route("/api/v1/sources/pages", find_pages_by_source_handler, methods=["GET"]),
        Route("/api/v1/graph", graph_handler, methods=["GET"]),
        Route("/api/v1/maintenance/health", maintenance_health_handler, methods=["GET"]),
        Route("/api/v1/maintenance/runs", maintenance_runs_handler, methods=["GET"]),
        Route("/api/v1/maintenance/update", maintenance_update_handler, methods=["POST"]),
        Route(
            "/api/v1/maintenance/backfill-vectors",
            maintenance_backfill_vectors_handler,
            methods=["POST"],
        ),
    ]
