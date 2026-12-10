"""MCP tool registration exposing the Horizontal-Vertical Weaving (连横合纵) flat v1 Wiki contract.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [PLANS]: 4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.
# [ACCEPTANCE]: 2. External agents submit over standard HTTPS MCP. Background agents may submit through the internal API. Both paths enforce authorization, structural and version checks, and automated LLM content review before saving. Failure does not create a formal version.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.tools.base import Tool
from mcp.types import Icon, ToolAnnotations

from wiki.auth import (
    Action,
    PageAccessContext,
    Principal,
    build_author_access_rule,
    build_page_readers_rule,
    deserialize_rule,
    evaluate_access,
    evaluate_visibility_management,
    find_page_owner_actor_ids,
    get_current_security_state,
    is_admin_principal,
    is_email_verified_principal,
    normalize_email,
    page_readers_rule_id,
    serialize_rule,
    unverified_email_message,
)
from wiki.blobs import BlobStore
from wiki.contract import (
    API_VERSION,
    FIELD_COUNT,
    MCP_CONTRACT_INSTRUCTIONS,
    PAGE_SCHEMA,
    build_contract_document,
    validate_page,
)
from wiki.email_ingest import (
    claim_pending_email_authorized,
    clear_pending_email_authorized,
    list_pending_emails_authorized,
    retrieve_original_asset_authorized,
    submit_from_pending_email,
)
from wiki.maintenance import backfill_vector_index, inspect_wiki_health, run_maintenance_update
from wiki.page_style import brand_icon_data_uri
from wiki.review import ContentReviewer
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
from wiki.storage.settings_store import RuntimeConfigHolder
from wiki.submission import (
    delete_wiki_page,
    diff_wiki_revisions,
    list_wiki_revisions,
    lock_wiki_page,
    page_access_context,
    read_wiki_page,
    submit_wiki_version,
    unlock_wiki_page,
)
from wiki.vector_index import VectorIndex

POLICY_ADMIN_RESOURCE = PageAccessContext(
    page_id="__policy__",
    policy_ref="policy-system-admin",
    categories=frozenset({"__system__"}),
    tags=frozenset({"__permissions__"}),
    read_restricted=True,
)

_READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
_WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
_WRITE_IDEMPOTENT_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
_DESTRUCTIVE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)

VALIDATE_TOOL_DESCRIPTION = (
    f"{MCP_CONTRACT_INSTRUCTIONS} "
    f"This tool validates a complete {FIELD_COUNT}-field flat {API_VERSION} Wiki version object "
    "against every registered top-level required field, trailing [^source_id] citation, "
    "block anchor, uniqueness, empty-array, and evidence-backed unknown constraint, returning "
    "all discovered paths and reasons together."
)

SUBMIT_TOOL_DESCRIPTION = (
    f"{MCP_CONTRACT_INSTRUCTIONS} "
    f"Submit a formal {FIELD_COUNT}-field flat {API_VERSION} Wiki version over versioned MCP. "
    "Enforces authentication, actor_id match, independent create/modify/manage_permissions "
    "authorization, optimistic concurrency (base_revision), structural and cross-reference "
    "validation, and automated server-side LLM content review before saving. Any failure rejects "
    "the submission without creating a version. Creating a page that strongly resembles an "
    "existing readable page is rejected with status similar_page_exists and the similar pages "
    "listed: read the existing page, merge in what is missing, and submit an update to it "
    "instead of creating a duplicate; pass confirm_new_page=true only for a genuinely "
    "different topic."
)

CONTRACT_TOOL_DESCRIPTION = (
    f"Return the complete active declarative flat {API_VERSION} Wiki contract "
    f"({FIELD_COUNT} registered top-level required fields), including all field specs, enums, "
    "citation syntax, registered relation types, permitted empty arrays, evidence-backed unknown "
    "rules, and rejection consequences."
)


def build_validate_page_input_schema() -> dict[str, Any]:
    """Build the MCP tool inputSchema embedding the complete flat v1 PAGE_SCHEMA."""
    return {
        "type": "object",
        "properties": {
            "page": PAGE_SCHEMA,
        },
        "required": ["page"],
        "additionalProperties": False,
        "description": VALIDATE_TOOL_DESCRIPTION,
    }


def build_submit_page_input_schema() -> dict[str, Any]:
    """Build the MCP submit_wiki_page inputSchema embedding the complete flat v1 PAGE_SCHEMA."""
    return {
        "type": "object",
        "properties": {
            "page": PAGE_SCHEMA,
            "base_revision": {
                "type": ["integer", "null"],
                "minimum": 1,
                "description": "Previous revision for updates; null when creating revision 1.",
            },
            "read_restricted": {
                "type": ["boolean", "null"],
                "description": (
                    "Optional read restriction flag. Omit or pass null to keep default public read "
                    "on new pages or preserve existing restrictions on updates."
                ),
            },
        },
            "confirm_new_page": {
                "type": "boolean",
                "default": False,
                "description": (
                    "Only for creating a genuinely new topic after a "
                    "similar_page_exists rejection. Leave false otherwise: when a "
                    "similar page exists, update that page instead of duplicating it."
                ),
            },
        "required": ["page"],
        "additionalProperties": False,
        "description": SUBMIT_TOOL_DESCRIPTION,
    }


def validate_wiki_page_handler(page: dict[str, Any]) -> dict[str, Any]:
    """Validate a flat v1 Wiki payload and report all paths, reasons, and timing."""
    started = time.perf_counter()
    errors = validate_page(page)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "validation_ms": round(elapsed_ms, 3),
    }


def get_wiki_contract_handler() -> dict[str, Any]:
    """Return the complete versioned contract document."""
    return build_contract_document()


def whoami_handler() -> dict[str, Any]:
    """Return the caller's authenticated identity, admin status, and trusted source IP."""
    sec = get_current_security_state()
    verified = is_email_verified_principal(sec.principal)
    return {
        "actor_id": sec.principal.actor_id,
        "authenticated": sec.principal.authenticated,
        "roles": sorted(sec.principal.roles),
        "is_admin": is_admin_principal(sec.principal),
        "email": sec.principal.claims.get("email"),
        "email_verified": verified,
        "verification_notice": None if verified else unverified_email_message(sec.principal, "writing"),
        "display_name": sec.principal.claims.get("display_name"),
        "provider": sec.principal.provider,
        "source_ip": sec.source_ip,
    }


def _require_verified_email(principal: Principal) -> None:
    """Reject authenticated but unverified callers before any write or policy mutation."""
    if not is_email_verified_principal(principal):
        raise ToolError(f"forbidden: {unverified_email_message(principal, 'writing')}")


async def _require_permission_management(storage: WikiStorage) -> None:
    """Enforce Action.MANAGE_PERMISSIONS for MCP policy-management operations."""
    sec = get_current_security_state()
    rules = await storage.list_access_rules()
    decision = evaluate_access(
        rules,
        sec.principal,
        Action.MANAGE_PERMISSIONS,
        POLICY_ADMIN_RESOURCE,
        sec.source_ip,
    )
    if not decision.allowed:
        raise ToolError(f"Forbidden: {decision.reason}")


def build_submit_pending_input_schema() -> dict[str, Any]:
    """Build the MCP submit_from_pending_email inputSchema embedding PAGE_SCHEMA."""
    return {
        "type": "object",
        "properties": {
            "email_id": {"type": "string", "minLength": 1},
            "idempotency_key": {"type": "string", "minLength": 1},
            "page": PAGE_SCHEMA,
            "base_revision": {"type": ["integer", "null"], "minimum": 1},
            "read_restricted": {"type": ["boolean", "null"]},
            "confirm_new_page": {"type": "boolean", "default": False},
        },
        "required": ["email_id", "idempotency_key", "page"],
        "additionalProperties": False,
        "description": (
            f"{SUBMIT_TOOL_DESCRIPTION} Links the saved version to email_id idempotently "
            "using idempotency_key; failed reviews retain pending data."
        ),
    }


def build_wiki_tools(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    query_store: QueryStore,
    blobs: BlobStore,
    reviewer: ContentReviewer,
    vector_index: VectorIndex | None = None,
    user_store: UserStore | None = None,
    runtime_config_holder: RuntimeConfigHolder | None = None,
    allow_self_registration: bool = True,
) -> list[Tool]:
    """Construct MCP Tool instances for contract discovery, submission, read, and authorization."""

    async def check_registration_status_handler() -> dict[str, Any]:
        """Check whether this Memit instance allows open self-registration."""
        if runtime_config_holder is not None:
            cfg = await runtime_config_holder.get()
            return {
                "allow_self_registration": cfg.allow_self_registration,
                "oidc_configured": bool(cfg.oidc_issuer and cfg.oidc_audience),
                "email_verification_enabled": bool(
                    cfg.memit_email_token_secret
                    and cfg.jmap_session_url
                    and cfg.jmap_username
                    and cfg.jmap_password
                ),
            }
        return {
            "allow_self_registration": allow_self_registration,
            "oidc_configured": False,
            "email_verification_enabled": False,
        }
    validate_tool = Tool.from_function(
        validate_wiki_page_handler,
        name="validate_wiki_page",
        title=f"Validate {FIELD_COUNT}-Field Flat {API_VERSION} Wiki Version",
        description=VALIDATE_TOOL_DESCRIPTION,
        annotations=_READ_ONLY_ANNOTATIONS,
    ).model_copy(update={"parameters": build_validate_page_input_schema()})

    async def submit_wiki_page_handler(
        page: dict[str, Any],
        base_revision: int | None = None,
        read_restricted: bool | None = None,
        confirm_new_page: bool = False,
    ) -> dict[str, Any]:
        """Submit a flat v1 formal Wiki version through the shared authorized pipeline."""
        sec = get_current_security_state()
        result = await submit_wiki_version(
            storage=storage,
            reviewer=reviewer,
            principal=sec.principal,
            source_ip=sec.source_ip,
            page=page,
            base_revision=base_revision,
            requested_read_restricted=read_restricted,
            vector_index=vector_index,
            query_store=query_store,
            confirm_new_page=confirm_new_page,
        )
        return result.to_dict()

    submit_tool = Tool.from_function(
        submit_wiki_page_handler,
        name="submit_wiki_page",
        title=f"Submit {FIELD_COUNT}-Field Flat {API_VERSION} Formal Wiki Version",
        description=SUBMIT_TOOL_DESCRIPTION,
        annotations=_WRITE_ANNOTATIONS,
    ).model_copy(update={"parameters": build_submit_page_input_schema()})

    async def read_wiki_page_handler(
        page_id: str,
        revision: int | None = None,
        fields: list[str] | None = None,
    ) -> dict[str, Any]:
        """Read latest or historical Wiki version with optional flat top-level field projection."""
        sec = get_current_security_state()
        result = await read_wiki_page(
            storage, sec.principal, sec.source_ip, page_id, revision, fields=fields
        )
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def diff_wiki_revisions_handler(
        page_id: str,
        from_revision: int,
        to_revision: int,
    ) -> dict[str, Any]:
        """Compute flat top-level field, tag, and block diffs between two revisions of a page."""
        sec = get_current_security_state()
        result = await diff_wiki_revisions(
            storage, sec.principal, sec.source_ip, page_id, from_revision, to_revision
        )
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def list_wiki_revisions_handler(page_id: str) -> dict[str, Any]:
        """List timeline revisions for a Wiki page with read authorization checks."""
        sec = get_current_security_state()
        result = await list_wiki_revisions(storage, sec.principal, sec.source_ip, page_id)
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def lock_wiki_page_handler(page_id: str) -> dict[str, Any]:
        """Lock a page against modifications (requires independent lock permission)."""
        sec = get_current_security_state()
        result = await lock_wiki_page(storage, sec.principal, sec.source_ip, page_id)
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def unlock_wiki_page_handler(page_id: str) -> dict[str, Any]:
        """Unlock a page (requires independent unlock permission)."""
        sec = get_current_security_state()
        result = await unlock_wiki_page(storage, sec.principal, sec.source_ip, page_id)
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def delete_wiki_page_handler(page_id: str) -> dict[str, Any]:
        """Soft-delete a page while retaining history (requires independent delete permission)."""
        sec = get_current_security_state()
        result = await delete_wiki_page(
            storage, sec.principal, sec.source_ip, page_id, vector_index=vector_index
        )
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def check_access_handler(
        action: str,
        page_id: str,
        categories: list[str],
        tags: list[str],
        read_restricted: bool,
    ) -> dict[str, Any]:
        """Evaluate whether the current caller may perform an independent action on a page."""
        try:
            typed_action = Action(action)
        except ValueError as exc:
            valid = ", ".join(item.value for item in Action)
            raise ToolError(f"Invalid action {action!r}; valid actions: {valid}") from exc

        sec = get_current_security_state()
        resource = PageAccessContext(
            page_id=page_id,
            policy_ref="policy-evaluated",
            categories=frozenset(categories),
            tags=frozenset(tags),
            read_restricted=read_restricted,
        )
        rules = await storage.list_access_rules()
        decision = evaluate_access(rules, sec.principal, typed_action, resource, sec.source_ip)
        if not sec.principal.authenticated:
            return {"allowed": decision.allowed}
        return {
            "allowed": decision.allowed,
            "action": decision.action.value,
            "reason": decision.reason,
            "matched_rule_ids": list(decision.matched_rule_ids),
            "actor_id": sec.principal.actor_id,
            "source_ip": sec.source_ip,
        }

    async def list_access_rules_handler() -> dict[str, Any]:
        """List persisted authorization rules (requires manage_permissions)."""
        await _require_permission_management(storage)
        rules = [serialize_rule(rule) for rule in await storage.list_access_rules()]
        return {"count": len(rules), "rules": rules}

    async def upsert_access_rule_handler(rule: dict[str, Any]) -> dict[str, Any]:
        """Create or update an authorization rule via MCP (requires manage_permissions)."""
        _require_verified_email(get_current_security_state().principal)
        await _require_permission_management(storage)
        try:
            parsed = deserialize_rule(rule)
        except (KeyError, ValueError) as exc:
            raise ToolError(f"Invalid authorization rule: {exc}") from exc
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        await storage.upsert_access_rule(parsed, now_iso)
        return {"status": "saved", "rule": serialize_rule(parsed)}

    async def delete_access_rule_handler(rule_id: str) -> dict[str, Any]:
        """Delete an authorization rule by rule_id (requires manage_permissions)."""
        _require_verified_email(get_current_security_state().principal)
        await _require_permission_management(storage)
        deleted = await storage.delete_access_rule(rule_id)
        return {"deleted": deleted, "rule_id": rule_id}

    async def _resolve_reader_emails(
        reader_emails: list[str],
    ) -> tuple[list[str], list[str], list[str]]:
        """Resolve reader emails to actor ids; return (actor_ids, emails, unknown)."""
        if user_store is None:
            raise ToolError("Unified user store is not configured on this instance.")
        actor_ids: list[str] = []
        emails: list[str] = []
        unknown: list[str] = []
        for raw_email in reader_emails:
            try:
                email = normalize_email(raw_email)
            except ValueError:
                unknown.append(raw_email)
                continue
            user = await user_store.get_user_by_email(email)
            if user is None:
                unknown.append(raw_email)
            else:
                actor_ids.append(user.user_id)
                emails.append(email)
        return actor_ids, emails, unknown

    async def set_page_readers_handler(page_id: str, reader_emails: list[str]) -> dict[str, Any]:
        """Set who may read a page by naming reader emails (owner or manage_permissions).

        An empty reader list deletes the readers rule. An allow rule with an
        empty actor set must never be stored: it would match every caller.
        # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
        """
        sec = get_current_security_state()
        if not sec.principal.authenticated or not sec.principal.actor_id:
            raise ToolError("Unauthenticated callers cannot manage page readers.")
        _require_verified_email(sec.principal)
        state = await storage.get_page_state(page_id)
        if state is None or state.deleted_at is not None:
            raise ToolError(f"Unknown page: {page_id!r}.")
        rules = await storage.list_access_rules()
        owners = find_page_owner_actor_ids(rules, page_id)
        decision = evaluate_visibility_management(
            rules, sec.principal, page_access_context(state), sec.source_ip, owners
        )
        if not decision.allowed:
            raise ToolError(f"Forbidden: {decision.reason}")
        actor_ids, _emails, unknown = await _resolve_reader_emails(reader_emails)
        # Validate syntax only (do not reveal whether valid-format emails are registered).
        normalized_requested: list[str] = []
        invalid_format: list[str] = []
        for raw_email in reader_emails:
            try:
                normalized_requested.append(normalize_email(raw_email))
            except ValueError:
                invalid_format.append(raw_email)
        if invalid_format:
            raise ToolError(f"Invalid reader email format: {', '.join(invalid_format)}.")
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not normalized_requested:
            deleted = await storage.delete_access_rule(page_readers_rule_id(page_id))
            return {"status": "cleared", "page_id": page_id, "deleted": deleted, "readers": []}
        # Always include owner(s) so an empty resolved set never creates a match-all allow rule
        # and never reveals whether unknown addresses exist in user_store.
        _ = unknown
        effective_actors = frozenset(sorted(set(actor_ids) | set(owners) | {sec.principal.actor_id}))
        rule = build_page_readers_rule(page_id, effective_actors)
        await storage.upsert_access_rule(rule, now_iso)
        return {"status": "saved", "page_id": page_id, "readers": sorted(set(normalized_requested))}

    async def set_page_owner_handler(page_id: str, owner_email: str) -> dict[str, Any]:
        """Transfer page ownership to another user by email (requires manage_permissions).

        Ownership is the page's author access rule: replacing it moves read and
        modify access to the new owner. The previous owner loses access unless
        named as a reader; the readers rule is left untouched.
        # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
        """
        _require_verified_email(get_current_security_state().principal)
        await _require_permission_management(storage)
        state = await storage.get_page_state(page_id)
        if state is None or state.deleted_at is not None:
            raise ToolError(f"Unknown page: {page_id!r}.")
        if user_store is None:
            raise ToolError("Unified user store is not configured on this instance.")
        try:
            email = normalize_email(owner_email)
        except ValueError as exc:
            raise ToolError(f"Invalid owner email: {owner_email!r}.") from exc
        user = await user_store.get_user_by_email(email)
        if user is None:
            raise ToolError(f"Unknown user email: {owner_email!r}.")
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        rule = build_author_access_rule(page_id, user.user_id)
        await storage.upsert_access_rule(rule, now_iso)
        return {
            "status": "transferred",
            "page_id": page_id,
            "owner_actor_id": user.user_id,
            "owner_email": user.email,
        }

    async def list_pending_emails_handler(include_cleared: bool = False) -> dict[str, Any]:
        """List pending emails awaiting agent processing."""
        sec = get_current_security_state()
        result = await list_pending_emails_authorized(
            storage, email_store, sec.principal, sec.source_ip, include_cleared
        )
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def claim_pending_email_handler(email_id: str) -> dict[str, Any]:
        """Idempotently claim a pending email for processing."""
        sec = get_current_security_state()
        _require_verified_email(sec.principal)
        result = await claim_pending_email_authorized(
            storage, email_store, sec.principal, sec.source_ip, email_id
        )
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def submit_from_pending_email_handler(
        email_id: str,
        idempotency_key: str,
        page: dict[str, Any],
        base_revision: int | None = None,
        read_restricted: bool | None = None,
        confirm_new_page: bool = False,
    ) -> dict[str, Any]:
        """Submit a formal version from a claimed pending email with idempotent retries."""
        sec = get_current_security_state()
        _require_verified_email(sec.principal)
        result = await submit_from_pending_email(
            storage=storage,
            email_store=email_store,
            reviewer=reviewer,
            principal=sec.principal,
            source_ip=sec.source_ip,
            email_id=email_id,
            page=page,
            base_revision=base_revision,
            requested_read_restricted=read_restricted,
            idempotency_key=idempotency_key,
            vector_index=vector_index,
            user_store=user_store,
            query_store=query_store,
            confirm_new_page=confirm_new_page,
        )
        return result.to_dict()

    submit_pending_tool = Tool.from_function(
        submit_from_pending_email_handler,
        name="submit_from_pending_email",
        title="Submit Formal Version From Pending Email",
        description=(
            f"{SUBMIT_TOOL_DESCRIPTION} Idempotent on idempotency_key; failed reviews retain pending."
        ),
        annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
    ).model_copy(update={"parameters": build_submit_pending_input_schema()})

    async def clear_pending_email_handler(email_id: str) -> dict[str, Any]:
        """Clear a submitted pending email only after confirming cited originals remain retrievable."""
        sec = get_current_security_state()
        _require_verified_email(sec.principal)
        result = await clear_pending_email_authorized(
            storage, email_store, blobs, sec.principal, sec.source_ip, email_id
        )
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def get_original_asset_handler(
        asset_id: str,
        citing_page_id: str | None = None,
        locator: str | None = None,
        extract_page: bool = False,
    ) -> dict[str, Any]:
        """Retrieve a retained original email or PDF attachment (optionally extracting cited PDF page)."""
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
        if not result.ok:
            raise ToolError(f"{result.status}: {result.message}")
        return result.to_dict()

    async def search_wiki_handler(query: str, limit: int = 10) -> dict[str, Any]:
        """Search readable Wiki pages by symptoms, error messages, or task descriptions."""
        sec = get_current_security_state()
        return await search_wiki_pages(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            query,
            limit,
            vector_index=vector_index,
        )

    async def find_similar_pages_handler(
        title: str,
        symptoms: list[str],
        search_phrases: list[str],
        tags: list[str],
        limit: int = 10,
    ) -> dict[str, Any]:
        """Surface similar existing readable pages with reasons before creating a new page."""
        sec = get_current_security_state()
        return await find_similar_wiki_pages(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            title,
            symptoms,
            search_phrases,
            tags,
            limit,
            vector_index=vector_index,
        )

    async def find_pages_by_tags_handler(
        tags: list[str],
        match: str = "all",
        limit: int = 50,
    ) -> dict[str, Any]:
        """Find all readable pages sharing canonical tag(s) (e.g. ['jenkins']) plus co-occurring tags."""
        mode: Literal["all", "any"] = "any" if match.strip().lower() == "any" else "all"
        sec = get_current_security_state()
        return await find_pages_by_tags(
            storage, query_store, sec.principal, sec.source_ip, tags, mode, limit
        )

    async def list_wiki_tags_handler(
        prefix: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """List existing canonical tags and usage counts across readable pages to aid tag reuse."""
        sec = get_current_security_state()
        return await list_wiki_tags(
            storage, query_store, sec.principal, sec.source_ip, prefix, limit
        )

    async def find_pages_by_source_handler(
        source_ref: str,
        locator_prefix: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Reverse-lookup all readable pages citing a given source_ref (PDF asset_id, URL, etc.)."""
        sec = get_current_security_state()
        return await find_pages_by_source(
            storage, query_store, sec.principal, sec.source_ip, source_ref, locator_prefix, limit
        )

    async def analyze_page_impact_handler(page_id: str) -> dict[str, Any]:
        """Analyze 4-dimensional cross-page impact (inclusions, relations, tags, sources) for a page."""
        sec = get_current_security_state()
        impact = await analyze_page_impact(
            storage, query_store, sec.principal, sec.source_ip, page_id
        )
        if impact is None:
            raise ToolError(f"not_found: Page {page_id!r} not found or not readable.")
        return impact

    async def get_wiki_graph_handler(
        root_page_id: str | None = None,
        depth: int = 2,
        include_tag_links: bool = True,
    ) -> dict[str, Any]:
        """Return permission-filtered Wiki knowledge graph nodes, explicit relations, and shared_tag links."""
        sec = get_current_security_state()
        return await query_wiki_graph(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            root_page_id,
            depth,
            include_tag_links=include_tag_links,
        )

    async def inspect_wiki_health_handler(as_of_date: str | None = None) -> dict[str, Any]:
        """Scan readable pages for validity expiry, broken anchors, and graph/tag issues."""
        sec = get_current_security_state()
        return await inspect_wiki_health(
            storage,
            query_store,
            sec.principal,
            sec.source_ip,
            as_of_date,
            vector_index=vector_index,
            repair_vectors=is_admin_principal(sec.principal),
        )

    async def backfill_vector_index_handler(limit: int = 100) -> dict[str, Any]:
        """(Re-)embed active pages into the vector index (initial load, model change)."""
        sec = get_current_security_state()
        _require_verified_email(sec.principal)
        if vector_index is None:
            return {
                "ok": False,
                "status": "vector_index_unavailable",
                "message": "No vector index is configured on this deployment.",
            }
        return await backfill_vector_index(
            storage, query_store, vector_index, sec.principal, sec.source_ip, limit
        )

    async def run_maintenance_update_handler(
        page: dict[str, Any],
        base_revision: int,
        metadata_only: bool = False,
    ) -> dict[str, Any]:
        """Run an unattended maintenance update enforcing evidence and visibility guards."""
        sec = get_current_security_state()
        _require_verified_email(sec.principal)
        result = await run_maintenance_update(
            storage=storage,
            reviewer=reviewer,
            principal=sec.principal,
            source_ip=sec.source_ip,
            page=page,
            base_revision=base_revision,
            metadata_only=metadata_only,
            vector_index=vector_index,
        )
        return result.to_dict()

    async def list_maintenance_runs_handler(limit: int = 10) -> dict[str, Any]:
        """List recent persisted unattended maintenance health-scan records (admin only)."""
        sec = get_current_security_state()
        if not sec.principal.authenticated:
            raise ToolError("unauthenticated: Authentication required.")
        if not is_admin_principal(sec.principal):
            raise ToolError("forbidden: Admin privileges required.")
        runs = await query_store.list_maintenance_runs(limit)
        return {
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
        }

    return [
        validate_tool,
        submit_tool,
        submit_pending_tool,
        Tool.from_function(
            get_wiki_contract_handler,
            name="get_wiki_contract",
            title="Get Complete Wiki Version Contract",
            description=CONTRACT_TOOL_DESCRIPTION,
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            read_wiki_page_handler,
            name="read_wiki_page",
            title="Read Wiki Version",
            description=(
                "Read the latest or specific historical revision of a Wiki page, supporting flat "
                "top-level field projection (fields=['title','summary','tags','review_by']) to save "
                "context tokens while enforcing read permissions and resolving fragment references."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            diff_wiki_revisions_handler,
            name="diff_wiki_revisions",
            title="Diff Two Wiki Revisions",
            description=(
                "Return flat top-level field changes, added/removed tags, and added/modified/removed "
                "block IDs between two revisions of a readable Wiki page."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            list_wiki_revisions_handler,
            name="list_wiki_revisions",
            title="List Wiki Page Revisions",
            description="List timeline revision summaries and change rationales for a page.",
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            search_wiki_handler,
            name="search_wiki",
            title="Search Wiki by Symptoms or Tasks",
            description=(
                "Retrieve readable records by symptoms, error text, or task descriptions and "
                "indicate similar existing pages while enforcing read permissions."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            find_similar_pages_handler,
            name="find_similar_pages",
            title="Find Similar Existing Pages",
            description=(
                "Surface similar readable pages and matching reasons so an agent can decide "
                "whether to amend an existing page or create a new one."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            find_pages_by_tags_handler,
            name="find_pages_by_tags",
            title="Find All Pages Using Canonical Tag(s)",
            description=(
                "Vertical-weaving tag correlation: find every readable page using given canonical "
                "tag(s) (e.g. ['jenkins'] or ['jenkins', 'jdk'], match='all'|'any') and return "
                "co-occurring related_tags while enforcing read permissions."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            list_wiki_tags_handler,
            name="list_wiki_tags",
            title="List Existing Canonical Wiki Tags",
            description=(
                "List canonical tags and usage counts across readable pages so agents can discover "
                "and reuse existing tags before inventing new ones."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            find_pages_by_source_handler,
            name="find_pages_by_source",
            title="Reverse-Lookup Pages by Source Reference",
            description=(
                "Find every readable Wiki page citing a given source_ref (PDF asset_id, URL, etc.) "
                "and optional locator_prefix (e.g. 'page 7') via the indexed page_sources table."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            analyze_page_impact_handler,
            name="analyze_page_impact",
            title="Analyze Cross-Page Change Impact",
            description=(
                "Given a page_id, report all impacted readable pages across four dimensions: "
                "citing inclusion_blocks, inbound relations, shared tags, and shared sources."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            get_wiki_graph_handler,
            name="get_wiki_graph",
            title="Query Permission-Filtered Knowledge Graph",
            description=(
                "Traverse readable Wiki pages via explicit relations and shared_tag links up to a "
                "bounded depth."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            inspect_wiki_health_handler,
            name="inspect_wiki_health",
            title="Inspect Wiki Maintenance Health",
            description=(
                "Identify pages past review_by, broken/conflicting fragment anchors, isolated "
                "nodes, inconsistent tag casings, and open conflicts."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            backfill_vector_index_handler,
            name="backfill_vector_index",
            title="Backfill Vector Index",
            description=(
                "(Re-)embed active pages into the vector index for semantic search. "
                "Use for the initial load or after an embedding-model change. "
                "Requires authentication."
            ),
            annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
        ),
        Tool.from_function(
            list_maintenance_runs_handler,
            name="list_maintenance_runs",
            title="List Scheduled Maintenance Runs",
            description="List persisted unattended health-scan run summaries.",
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            run_maintenance_update_handler,
            name="run_maintenance_update",
            title="Apply Unattended Maintenance Update",
            description=(
                "Update content, tags, or relations unattended. Factual changes require new "
                "evidence and automated LLM review; visibility changes require manage_permissions."
            ),
            annotations=_WRITE_ANNOTATIONS,
        ),
        Tool.from_function(
            lock_wiki_page_handler,
            name="lock_wiki_page",
            title="Lock Wiki Page",
            description="Lock a Wiki page against edits. Requires independent lock permission.",
            annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
        ),
        Tool.from_function(
            unlock_wiki_page_handler,
            name="unlock_wiki_page",
            title="Unlock Wiki Page",
            description="Unlock a Wiki page. Requires independent unlock permission.",
            annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
        ),
        Tool.from_function(
            delete_wiki_page_handler,
            name="delete_wiki_page",
            title="Delete Wiki Page",
            description="Soft-delete a Wiki page while preserving timeline history. Requires delete permission.",
            annotations=_DESTRUCTIVE_ANNOTATIONS,
        ),
        Tool.from_function(
            list_pending_emails_handler,
            name="list_pending_emails",
            title="List Pending Emails",
            description="List raw emails and attachments preserved in pending for authorized agents.",
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            claim_pending_email_handler,
            name="claim_pending_email",
            title="Claim Pending Email",
            description="Idempotently claim a pending email for organization and formal submission.",
            annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
        ),
        Tool.from_function(
            clear_pending_email_handler,
            name="clear_pending_email",
            title="Clear Submitted Pending Email",
            description=(
                "Clear pending email after formal version save and verification that cited "
                "originals remain independently retrievable."
            ),
            annotations=_DESTRUCTIVE_ANNOTATIONS,
        ),
        Tool.from_function(
            get_original_asset_handler,
            name="get_original_asset",
            title="Retrieve Retained Original Asset",
            description=(
                "Retrieve an immutable retained original email or PDF attachment (with locator) "
                "enforcing read permissions on the citing page or pending queue."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            whoami_handler,
            name="whoami",
            title="Inspect Authenticated Caller Context",
            description="Return authenticated actor identity, roles, provider, and trusted source IP.",
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            check_access_handler,
            name="check_access",
            title="Evaluate Authorization Decision",
            description=(
                "Evaluate independent action authorization (read, write, modify, delete, create, "
                "lock, unlock, manage_permissions) for the current caller and trusted source IP."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            list_access_rules_handler,
            name="list_access_rules",
            title="List Authorization Rules",
            description="List persisted authorization rules. Requires manage_permissions.",
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
        Tool.from_function(
            upsert_access_rule_handler,
            name="upsert_access_rule",
            title="Create or Update Authorization Rule",
            description=(
                "Create or update a conditional rule combining page_ids, categories, tags, "
                "actor_ids, roles, IP/CIDRs, and actions. Requires manage_permissions."
            ),
            annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
        ),
        Tool.from_function(
            delete_access_rule_handler,
            name="delete_access_rule",
            title="Delete Authorization Rule",
            description="Delete an authorization rule by ID. Requires manage_permissions.",
            annotations=_DESTRUCTIVE_ANNOTATIONS,
        ),
        Tool.from_function(
            set_page_readers_handler,
            name="set_page_readers",
            title="Set Page Readers",
            description=(
                "Set who may read a page by naming reader emails. "
                "Page owner or manage_permissions. An empty list clears the reader list."
            ),
            annotations=_WRITE_IDEMPOTENT_ANNOTATIONS,
        ),
        Tool.from_function(
            set_page_owner_handler,
            name="set_page_owner",
            title="Transfer Page Ownership",
            description=(
                "Transfer page ownership to another user by email. "
                "Requires manage_permissions. The previous owner loses read and modify "
                "access unless named as a reader."
            ),
            annotations=_DESTRUCTIVE_ANNOTATIONS,
        ),
        Tool.from_function(
            check_registration_status_handler,
            name="check_registration_status",
            title="Check Registration Status",
            description=(
                "Check whether this Memit instance allows open self-registration "
                "(allow_self_registration), OIDC login, or email verification."
            ),
            annotations=_READ_ONLY_ANNOTATIONS,
        ),
    ]


def create_wiki_mcp_server(
    storage: WikiStorage,
    email_store: EmailAssetStore,
    query_store: QueryStore,
    blobs: BlobStore,
    reviewer: ContentReviewer,
    vector_index: VectorIndex | None = None,
    user_store: UserStore | None = None,
    runtime_config_holder: RuntimeConfigHolder | None = None,
    allow_self_registration: bool = True,
) -> MCPServer[Any]:
    """Create the stateless official MCP SDK server with all Wiki tools."""
    return MCPServer(
        name="memit",
        title="Memit",
        description=(
            "AI-agent-oriented structured wiki on Cloudflare Workers with flat v1 contract, "
            "hybrid search, and automated review."
        ),
        website_url="https://memit.motofans.club",
        icons=[Icon(src=brand_icon_data_uri(), mime_type="image/svg+xml")],
        version=API_VERSION,
        instructions=MCP_CONTRACT_INSTRUCTIONS,
        tools=build_wiki_tools(
            storage,
            email_store,
            query_store,
            blobs,
            reviewer,
            vector_index=vector_index,
            user_store=user_store,
            runtime_config_holder=runtime_config_holder,
            allow_self_registration=allow_self_registration,
        ),
    )
