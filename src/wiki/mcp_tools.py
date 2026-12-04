"""MCP tool registration exposing the full 46-field Wiki contract and policy management.

# [PLANS]: 2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 1. A Wiki version contains all 46 specified fields and required nested keys. Structural validation reports missing, extra and invalid fields with paths. Agents receive the complete contract and rejection consequences through MCP before submitting.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import time
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.tools.base import Tool

from wiki.auth import (
    Action,
    PageAccessContext,
    PolicyStore,
    deserialize_rule,
    evaluate_access,
    get_current_security_state,
    serialize_rule,
)
from wiki.contract import (
    MCP_CONTRACT_INSTRUCTIONS,
    PAGE_SCHEMA,
    build_contract_document,
    validate_page,
)

POLICY_ADMIN_RESOURCE = PageAccessContext(
    page_id="__policy__",
    policy_ref="policy-system-admin",
    categories=frozenset({"__system__"}),
    tags=frozenset({"__permissions__"}),
    read_restricted=True,
)

VALIDATE_TOOL_DESCRIPTION = (
    f"{MCP_CONTRACT_INSTRUCTIONS} "
    "This tool validates a complete 46-field Wiki version object against every top-level "
    "and nested required key, enum, cross-reference, uniqueness, empty-array, and "
    "applicability-only unknown constraint, returning all discovered paths and reasons together."
)

CONTRACT_TOOL_DESCRIPTION = (
    "Return the complete versioned 46-field Wiki contract, including all top-level and nested "
    "required keys, enums, registered relation types, permitted empty arrays, applicability-only "
    "unknown rules, read-output distinctions (original/summary/observation/inference), and "
    "rejection consequences."
)


def build_validate_page_input_schema() -> dict[str, Any]:
    """Build the MCP tool inputSchema embedding the complete 46-field PAGE_SCHEMA."""
    return {
        "type": "object",
        "properties": {
            "page": PAGE_SCHEMA,
        },
        "required": ["page"],
        "additionalProperties": False,
        "description": VALIDATE_TOOL_DESCRIPTION,
    }


def validate_wiki_page_handler(page: dict[str, Any]) -> dict[str, Any]:
    """Validate a 46-field Wiki payload and report all paths, reasons, and timing."""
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
    """Return the caller's authenticated identity and trusted entry-point source IP."""
    sec = get_current_security_state()
    return {
        "actor_id": sec.principal.actor_id,
        "authenticated": sec.principal.authenticated,
        "roles": sorted(sec.principal.roles),
        "provider": sec.principal.provider,
        "source_ip": sec.source_ip,
    }


def _require_permission_management(policy_store: PolicyStore) -> None:
    """Enforce Action.MANAGE_PERMISSIONS for MCP policy-management operations."""
    sec = get_current_security_state()
    decision = evaluate_access(
        policy_store.list_rules(),
        sec.principal,
        Action.MANAGE_PERMISSIONS,
        POLICY_ADMIN_RESOURCE,
        sec.source_ip,
    )
    if not decision.allowed:
        raise ToolError(f"Forbidden: {decision.reason}")


def build_wiki_tools(policy_store: PolicyStore) -> list[Tool]:
    """Construct MCP Tool instances for contract discovery and authorization controls."""
    validate_tool = Tool.from_function(
        validate_wiki_page_handler,
        name="validate_wiki_page",
        title="Validate 46-Field Wiki Version",
        description=VALIDATE_TOOL_DESCRIPTION,
    ).model_copy(update={"parameters": build_validate_page_input_schema()})

    contract_tool = Tool.from_function(
        get_wiki_contract_handler,
        name="get_wiki_contract",
        title="Get Complete Wiki Version Contract",
        description=CONTRACT_TOOL_DESCRIPTION,
    )

    whoami_tool = Tool.from_function(
        whoami_handler,
        name="whoami",
        title="Inspect Authenticated Caller Context",
        description="Return authenticated actor identity, roles, provider, and trusted source IP.",
    )

    def check_access_handler(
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
        decision = evaluate_access(
            policy_store.list_rules(),
            sec.principal,
            typed_action,
            resource,
            sec.source_ip,
        )
        return {
            "allowed": decision.allowed,
            "action": decision.action.value,
            "reason": decision.reason,
            "matched_rule_ids": list(decision.matched_rule_ids),
            "actor_id": sec.principal.actor_id,
            "source_ip": sec.source_ip,
        }

    def list_access_rules_handler() -> dict[str, Any]:
        """List configured authorization rules (requires manage_permissions)."""
        _require_permission_management(policy_store)
        rules = [serialize_rule(rule) for rule in policy_store.list_rules()]
        return {"count": len(rules), "rules": rules}

    def upsert_access_rule_handler(rule: dict[str, Any]) -> dict[str, Any]:
        """Create or update an authorization rule via MCP (requires manage_permissions)."""
        _require_permission_management(policy_store)
        try:
            parsed = deserialize_rule(rule)
        except (KeyError, ValueError) as exc:
            raise ToolError(f"Invalid authorization rule: {exc}") from exc
        policy_store.upsert_rule(parsed)
        return {"status": "saved", "rule": serialize_rule(parsed)}

    def delete_access_rule_handler(rule_id: str) -> dict[str, Any]:
        """Delete an authorization rule by rule_id (requires manage_permissions)."""
        _require_permission_management(policy_store)
        deleted = policy_store.delete_rule(rule_id)
        return {"deleted": deleted, "rule_id": rule_id}

    return [
        validate_tool,
        contract_tool,
        whoami_tool,
        Tool.from_function(
            check_access_handler,
            name="check_access",
            title="Evaluate Authorization Decision",
            description=(
                "Evaluate independent action authorization (read, write, modify, delete, create, "
                "lock, unlock, manage_permissions) for the current caller and trusted source IP."
            ),
        ),
        Tool.from_function(
            list_access_rules_handler,
            name="list_access_rules",
            title="List Authorization Rules",
            description="List persisted authorization rules. Requires manage_permissions.",
        ),
        Tool.from_function(
            upsert_access_rule_handler,
            name="upsert_access_rule",
            title="Create or Update Authorization Rule",
            description=(
                "Create or update a conditional rule combining page_ids, categories, tags, "
                "actor_ids, roles, IP/CIDRs, and actions. Requires manage_permissions."
            ),
        ),
        Tool.from_function(
            delete_access_rule_handler,
            name="delete_access_rule",
            title="Delete Authorization Rule",
            description="Delete an authorization rule by ID. Requires manage_permissions.",
        ),
    ]


def create_wiki_mcp_server(policy_store: PolicyStore) -> MCPServer[Any]:
    """Create the stateless official MCP SDK server with contract and policy tools."""
    return MCPServer(
        name="memit",
        instructions=MCP_CONTRACT_INSTRUCTIONS,
        tools=build_wiki_tools(policy_store),
    )
