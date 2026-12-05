"""Decoupled extensible authorization engine with independent actions and CIDR rules.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Literal, Protocol

from wiki.auth.identity import ANONYMOUS_PRINCIPAL, Principal, normalize_ip

logger = logging.getLogger(__name__)


class Action(StrEnum):
    """Independently enforceable Wiki operations.

    Write does not grant create or modify; lock does not grant unlock.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    READ = "read"
    WRITE = "write"
    MODIFY = "modify"
    DELETE = "delete"
    CREATE = "create"
    LOCK = "lock"
    UNLOCK = "unlock"
    MANAGE_PERMISSIONS = "manage_permissions"


RuleEffect = Literal["allow", "deny", "restrict_read"]


@dataclass(frozen=True)
class AccessRule:
    """Conditional authorization rule where every non-empty constraint must match.

    - effect='allow': explicitly permits the listed actions when all conditions match.
    - effect='deny': explicitly denies the listed actions when all conditions match.
    - effect='restrict_read': marks matching pages as read-restricted (overriding public-read
      default) so only callers matching an explicit 'allow' rule for Action.READ may read.
    """

    rule_id: str
    effect: RuleEffect
    actions: frozenset[Action]
    page_ids: frozenset[str]
    categories: frozenset[str]
    tags: frozenset[str]
    actor_ids: frozenset[str]
    roles: frozenset[str]
    cidrs: tuple[str, ...]
    require_authenticated: bool


@dataclass(frozen=True)
class PageAccessContext:
    """Resource metadata evaluated by authorization rules."""

    page_id: str
    policy_ref: str
    categories: frozenset[str]
    tags: frozenset[str]
    read_restricted: bool


@dataclass(frozen=True)
class AuthorizationDecision:
    """Auditable authorization outcome with matched rule IDs and reason."""

    allowed: bool
    action: Action
    reason: str
    matched_rule_ids: tuple[str, ...]


class Authorizer(Protocol):
    """Replaceable authorization engine protocol decoupled from HTTP/MCP layers."""

    def authorize(
        self,
        principal: Principal,
        action: Action,
        resource: PageAccessContext,
        source_ip: str | None,
    ) -> AuthorizationDecision:
        """Evaluate whether principal may perform action on resource from source_ip."""
        ...


@lru_cache(maxsize=512)
def parse_cidr_network(
    raw_cidr: str,
) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    """Parse a strict IP or CIDR string (e.g. '203.0.113.8' or '203.0.113.0/24')."""
    candidate = raw_cidr.strip()
    if "/" not in candidate:
        addr = ipaddress.ip_address(candidate)
        prefix = 32 if isinstance(addr, ipaddress.IPv4Address) else 128
        return ipaddress.ip_network(f"{addr}/{prefix}", strict=True)
    return ipaddress.ip_network(candidate, strict=False)


def _ip_matches_cidrs(source_ip: str | None, cidrs: Sequence[str]) -> bool:
    """Return True when source_ip falls within at least one configured IP/CIDR entry."""
    if not cidrs:
        return True
    normalized = normalize_ip(source_ip)
    if normalized is None:
        return False
    ip_obj = ipaddress.ip_address(normalized)
    for cidr in cidrs:
        try:
            network = parse_cidr_network(cidr)
        except ValueError:
            logger.warning("Ignoring malformed CIDR %r in access rule", cidr)
            continue
        if ip_obj.version == network.version and ip_obj in network:
            return True
    return False


def _rule_matches_resource(rule: AccessRule, resource: PageAccessContext) -> bool:
    """Check whether all resource-level conditions on a rule match the target page."""
    if rule.page_ids and resource.page_id not in rule.page_ids:
        return False
    if rule.categories and not (rule.categories & resource.categories):
        return False
    return not (rule.tags and not (rule.tags & resource.tags))


def _rule_matches_request(
    rule: AccessRule,
    principal: Principal,
    action: Action,
    resource: PageAccessContext,
    source_ip: str | None,
) -> bool:
    """Return True only when EVERY specified condition in the rule matches."""
    if action not in rule.actions:
        return False
    if not _rule_matches_resource(rule, resource):
        return False
    if rule.require_authenticated and not principal.authenticated:
        return False
    if rule.actor_ids and (
        not principal.authenticated or principal.actor_id not in rule.actor_ids
    ):
        return False
    if rule.roles and not (rule.roles & principal.roles):
        return False
    return _ip_matches_cidrs(source_ip, rule.cidrs)


def is_page_read_restricted(
    resource: PageAccessContext,
    rules: Sequence[AccessRule],
) -> bool:
    """Return True if the page itself or any restrict_read rule restricts public reading."""
    if resource.read_restricted:
        return True
    return any(
        rule.effect == "restrict_read" and _rule_matches_resource(rule, resource)
        for rule in rules
    )


def author_access_rule_id(page_id: str) -> str:
    """Return the deterministic rule id naming a page's owner access rule."""
    return f"author-access-{page_id}"


def page_readers_rule_id(page_id: str) -> str:
    """Return the deterministic rule id naming a page's named-reader rule."""
    return f"page-readers-{page_id}"


def build_author_access_rule(page_id: str, owner_actor_id: str) -> AccessRule:
    """Build the allow rule granting a page owner read and modify on their page.

    The rule is the ownership record: whoever it names is the page owner.
    Admins keep full access through the bootstrap admin rule; delete, lock,
    and unlock stay admin-only.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    return AccessRule(
        rule_id=author_access_rule_id(page_id),
        effect="allow",
        actions=frozenset({Action.READ, Action.MODIFY}),
        page_ids=frozenset({page_id}),
        categories=frozenset(),
        tags=frozenset(),
        actor_ids=frozenset({owner_actor_id}),
        roles=frozenset(),
        cidrs=(),
        require_authenticated=True,
    )


def build_page_readers_rule(page_id: str, reader_actor_ids: frozenset[str]) -> AccessRule:
    """Build the allow rule granting named readers read access to one page.

    An empty reader set must never be stored: an allow rule with no actor
    constraint matches every caller and would open a restricted page to all.
    Callers delete the rule instead of storing an empty one.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    return AccessRule(
        rule_id=page_readers_rule_id(page_id),
        effect="allow",
        actions=frozenset({Action.READ}),
        page_ids=frozenset({page_id}),
        categories=frozenset(),
        tags=frozenset(),
        actor_ids=reader_actor_ids,
        roles=frozenset(),
        cidrs=(),
        require_authenticated=True,
    )


def find_page_owner_actor_ids(rules: Sequence[AccessRule], page_id: str) -> frozenset[str]:
    """Return the actor ids named by a page's author access rule, if one exists."""
    for rule in rules:
        if rule.rule_id == author_access_rule_id(page_id) and rule.effect == "allow":
            return rule.actor_ids
    return frozenset()


def evaluate_visibility_management(
    rules: Sequence[AccessRule],
    principal: Principal,
    resource: PageAccessContext,
    source_ip: str | None,
    owner_actor_ids: frozenset[str],
) -> AuthorizationDecision:
    """Decide whether the caller may change a page's read visibility.

    A page owner may manage their own page's visibility; anyone else needs
    Action.MANAGE_PERMISSIONS.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    if principal.authenticated and principal.actor_id in owner_actor_ids:
        return AuthorizationDecision(
            allowed=True,
            action=Action.MANAGE_PERMISSIONS,
            reason="Page owner may manage read visibility.",
            matched_rule_ids=(),
        )
    return evaluate_access(rules, principal, Action.MANAGE_PERMISSIONS, resource, source_ip)


def evaluate_access(
    rules: Sequence[AccessRule],
    principal: Principal,
    action: Action,
    resource: PageAccessContext,
    source_ip: str | None,
) -> AuthorizationDecision:
    """Pure authorization evaluation enforcing independent actions and public-read defaults.

    # [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    deny_matches = tuple(
        rule.rule_id
        for rule in rules
        if rule.effect == "deny"
        and _rule_matches_request(rule, principal, action, resource, source_ip)
    )
    if deny_matches:
        return AuthorizationDecision(
            allowed=False,
            action=action,
            reason=f"Explicitly denied by rule(s): {', '.join(deny_matches)}.",
            matched_rule_ids=deny_matches,
        )

    allow_matches = tuple(
        rule.rule_id
        for rule in rules
        if rule.effect == "allow"
        and _rule_matches_request(rule, principal, action, resource, source_ip)
    )
    if allow_matches:
        return AuthorizationDecision(
            allowed=True,
            action=action,
            reason=f"Permitted by rule(s): {', '.join(allow_matches)}.",
            matched_rule_ids=allow_matches,
        )

    # Authenticated users and admins may create pages by default; an explicit
    # deny rule above still wins, so creation can be closed per page or user.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable.
    if (
        action is Action.CREATE
        and principal.authenticated
        and bool(principal.roles & {"admin", "user"})
    ):
        return AuthorizationDecision(
            allowed=True,
            action=action,
            reason="Authenticated users may create pages by default.",
            matched_rule_ids=(),
        )

    # Unrestricted pages are publicly readable by default, including for anonymous users.
    if action is Action.READ:
        if not is_page_read_restricted(resource, rules):
            return AuthorizationDecision(
                allowed=True,
                action=action,
                reason="Publicly readable by default (no applicable read restriction).",
                matched_rule_ids=(),
            )
        restrict_ids = tuple(
            rule.rule_id
            for rule in rules
            if rule.effect == "restrict_read" and _rule_matches_resource(rule, resource)
        )
        return AuthorizationDecision(
            allowed=False,
            action=action,
            reason="Page read access is restricted and no allow rule matched.",
            matched_rule_ids=restrict_ids,
        )

    return AuthorizationDecision(
        allowed=False,
        action=action,
        reason=f"No rule permits action {action.value!r} for this caller, resource, and source IP.",
        matched_rule_ids=(),
    )


def resolve_page_policy_state(
    existing_policy_ref: str | None,
    existing_read_restricted: bool | None,
    requested_policy_ref: str | None,
    requested_read_restricted: bool | None,
    default_policy_ref: str,
) -> tuple[str, bool]:
    """Preserve existing page read restrictions when an update omits permission changes.

    New pages default to publicly readable (read_restricted=False) unless explicitly restricted.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    if existing_policy_ref is not None:
        effective_ref = (
            requested_policy_ref if requested_policy_ref is not None else existing_policy_ref
        )
        effective_restricted = (
            requested_read_restricted
            if requested_read_restricted is not None
            else bool(existing_read_restricted)
        )
        return effective_ref, effective_restricted

    effective_ref = requested_policy_ref if requested_policy_ref is not None else default_policy_ref
    effective_restricted = (
        requested_read_restricted if requested_read_restricted is not None else False
    )
    return effective_ref, effective_restricted


def visibility_changed_by_metadata(
    before: PageAccessContext,
    after: PageAccessContext,
    rules: Sequence[AccessRule],
    probe_principals: Iterable[Principal],
    probe_ips: Iterable[str | None],
) -> bool:
    """Detect whether tag/category/policy metadata changes alter read visibility or read rules.

    Automated tag, category, and graph updates that alter read visibility or strip/add
    matching read-restriction rules require Action.MANAGE_PERMISSIONS so ordinary maintenance
    agents cannot weaken or bypass read restrictions through label edits.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    if is_page_read_restricted(before, rules) != is_page_read_restricted(after, rules):
        return True

    before_read_rules = {
        rule.rule_id
        for rule in rules
        if (rule.effect == "restrict_read" or Action.READ in rule.actions)
        and _rule_matches_resource(rule, before)
    }
    after_read_rules = {
        rule.rule_id
        for rule in rules
        if (rule.effect == "restrict_read" or Action.READ in rule.actions)
        and _rule_matches_resource(rule, after)
    }
    if before_read_rules != after_read_rules:
        return True

    principals = (ANONYMOUS_PRINCIPAL, *probe_principals)
    ips = (None, *probe_ips)
    for principal in principals:
        for ip in ips:
            before_decision = evaluate_access(rules, principal, Action.READ, before, ip)
            after_decision = evaluate_access(rules, principal, Action.READ, after, ip)
            if before_decision.allowed != after_decision.allowed:
                return True
    return False


class PolicyEngine:
    """Default rule-based Authorizer backed by a sequence or callable rule provider."""

    def __init__(self, rules: Sequence[AccessRule]) -> None:
        self._rules = tuple(rules)

    def authorize(
        self,
        principal: Principal,
        action: Action,
        resource: PageAccessContext,
        source_ip: str | None,
    ) -> AuthorizationDecision:
        """Evaluate access against the configured rules."""
        return evaluate_access(self._rules, principal, action, resource, source_ip)
