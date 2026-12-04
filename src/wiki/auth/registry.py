"""Policy rule storage protocol and pure-Python in-memory implementation.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from wiki.auth.policy import AccessRule, Action, RuleEffect, parse_cidr_network


class PolicyStore(Protocol):
    """Replaceable storage interface for authorization rules (in-memory or D1)."""

    def list_rules(self) -> tuple[AccessRule, ...]:
        """Return all persisted authorization rules in evaluation order."""
        ...

    def upsert_rule(self, rule: AccessRule) -> None:
        """Insert or replace a rule identified by rule.rule_id."""
        ...

    def delete_rule(self, rule_id: str) -> bool:
        """Remove a rule by ID, returning True if it existed."""
        ...


def serialize_rule(rule: AccessRule) -> dict[str, Any]:
    """Convert an AccessRule into a JSON-serializable dictionary for MCP/API responses."""
    return {
        "rule_id": rule.rule_id,
        "effect": rule.effect,
        "actions": sorted(action.value for action in rule.actions),
        "page_ids": sorted(rule.page_ids),
        "categories": sorted(rule.categories),
        "tags": sorted(rule.tags),
        "actor_ids": sorted(rule.actor_ids),
        "roles": sorted(rule.roles),
        "cidrs": list(rule.cidrs),
        "require_authenticated": rule.require_authenticated,
    }


def deserialize_rule(raw: dict[str, Any]) -> AccessRule:
    """Validate and construct an AccessRule from JSON input."""
    rule_id = str(raw["rule_id"]).strip()
    if not rule_id:
        raise ValueError("rule_id must be a non-empty string.")

    effect = raw["effect"]
    if effect not in ("allow", "deny", "restrict_read"):
        raise ValueError(f"Invalid rule effect {effect!r}; expected allow, deny, or restrict_read.")
    typed_effect: RuleEffect = effect

    raw_actions = raw.get("actions", [])
    if typed_effect == "restrict_read" and not raw_actions:
        actions = frozenset({Action.READ})
    else:
        if not raw_actions:
            raise ValueError("actions must contain at least one valid Action.")
        actions = frozenset(Action(str(item)) for item in raw_actions)

    cidrs = tuple(str(parse_cidr_network(str(item))) for item in raw.get("cidrs", []))

    return AccessRule(
        rule_id=rule_id,
        effect=typed_effect,
        actions=actions,
        page_ids=frozenset(str(v).strip() for v in raw.get("page_ids", []) if str(v).strip()),
        categories=frozenset(str(v).strip() for v in raw.get("categories", []) if str(v).strip()),
        tags=frozenset(str(v).strip() for v in raw.get("tags", []) if str(v).strip()),
        actor_ids=frozenset(str(v).strip() for v in raw.get("actor_ids", []) if str(v).strip()),
        roles=frozenset(str(v).strip() for v in raw.get("roles", []) if str(v).strip()),
        cidrs=cidrs,
        require_authenticated=bool(raw.get("require_authenticated", False)),
    )


class InMemoryPolicyStore:
    """In-memory PolicyStore for unit tests and stateless Worker bootstrap."""

    def __init__(self, initial_rules: Sequence[AccessRule]) -> None:
        self._rules: dict[str, AccessRule] = {rule.rule_id: rule for rule in initial_rules}

    def list_rules(self) -> tuple[AccessRule, ...]:
        """Return all stored rules in insertion order."""
        return tuple(self._rules.values())

    def upsert_rule(self, rule: AccessRule) -> None:
        """Create or update a rule by rule_id."""
        self._rules[rule.rule_id] = rule

    def delete_rule(self, rule_id: str) -> bool:
        """Delete a rule by ID."""
        return self._rules.pop(rule_id, None) is not None
