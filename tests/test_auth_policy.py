"""TDD tests for decoupled authorization rules, independent actions, and visibility guards.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

from wiki.auth.identity import ANONYMOUS_PRINCIPAL, Principal
from wiki.auth.policy import (
    AccessRule,
    Action,
    PageAccessContext,
    PolicyEngine,
    build_author_access_rule,
    evaluate_access,
    evaluate_visibility_management,
    find_page_owner_actor_ids,
    resolve_page_policy_state,
    visibility_changed_by_metadata,
)
from wiki.auth.registry import InMemoryPolicyStore, deserialize_rule, serialize_rule


def _user(actor_id: str, roles: set[str]) -> Principal:
    return Principal(
        actor_id=actor_id,
        authenticated=True,
        roles=frozenset(roles),
        provider="test",
        claims={},
    )


def _page(
    page_id: str,
    categories: set[str],
    tags: set[str],
    read_restricted: bool,
) -> PageAccessContext:
    return PageAccessContext(
        page_id=page_id,
        policy_ref="policy-default",
        categories=frozenset(categories),
        tags=frozenset(tags),
        read_restricted=read_restricted,
    )


def test_unrestricted_new_page_is_publicly_readable_by_default() -> None:
    """Without explicit read restrictions, anonymous users can read but cannot write/modify."""
    page = _page("page-new-guide", {"linux"}, {"epel"}, False)
    engine = PolicyEngine([])

    read_decision = engine.authorize(ANONYMOUS_PRINCIPAL, Action.READ, page, "198.51.100.12")
    assert read_decision.allowed is True

    for non_read in (
        Action.WRITE,
        Action.MODIFY,
        Action.DELETE,
        Action.CREATE,
        Action.LOCK,
        Action.UNLOCK,
        Action.MANAGE_PERMISSIONS,
    ):
        decision = engine.authorize(ANONYMOUS_PRINCIPAL, non_read, page, "198.51.100.12")
        assert decision.allowed is False


def test_conditional_rule_combines_page_user_ip_and_single_action() -> None:
    """User A may modify EPEL page from 203.0.113.8; other users/IPs/pages/actions are denied."""
    rule = AccessRule(
        rule_id="allow-user-a-modify-epel",
        effect="allow",
        actions=frozenset({Action.MODIFY}),
        page_ids=frozenset({"page-epel-install"}),
        categories=frozenset(),
        tags=frozenset(),
        actor_ids=frozenset({"user-a"}),
        roles=frozenset(),
        cidrs=("203.0.113.8",),
        require_authenticated=True,
    )
    engine = PolicyEngine([rule])
    user_a = _user("user-a", set())
    user_b = _user("user-b", set())
    epel_page = _page("page-epel-install", {"linux"}, {"epel"}, False)
    other_page = _page("page-nginx-install", {"linux"}, {"nginx"}, False)

    # Exact match passes.
    assert engine.authorize(user_a, Action.MODIFY, epel_page, "203.0.113.8").allowed is True

    # Other user denied.
    assert engine.authorize(user_b, Action.MODIFY, epel_page, "203.0.113.8").allowed is False

    # Other source IP denied.
    assert engine.authorize(user_a, Action.MODIFY, epel_page, "203.0.113.9").allowed is False

    # Other page denied.
    assert engine.authorize(user_a, Action.MODIFY, other_page, "203.0.113.8").allowed is False

    # Delete (and write/create/lock/unlock) denied.
    for other_action in (Action.DELETE, Action.WRITE, Action.CREATE, Action.LOCK, Action.UNLOCK):
        assert engine.authorize(user_a, other_action, epel_page, "203.0.113.8").allowed is False


def test_write_does_not_grant_create_or_modify_and_lock_does_not_grant_unlock() -> None:
    """Each of the 7 core actions is strictly independent."""
    rules = [
        AccessRule(
            rule_id="only-write",
            effect="allow",
            actions=frozenset({Action.WRITE}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"writer"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
        AccessRule(
            rule_id="only-lock",
            effect="allow",
            actions=frozenset({Action.LOCK}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset(),
            actor_ids=frozenset({"locker"}),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=True,
        ),
    ]
    page = _page("page-1", set(), set(), False)
    writer = _user("writer", set())
    locker = _user("locker", set())

    assert evaluate_access(rules, writer, Action.WRITE, page, None).allowed is True
    assert evaluate_access(rules, writer, Action.CREATE, page, None).allowed is False
    assert evaluate_access(rules, writer, Action.MODIFY, page, None).allowed is False

    assert evaluate_access(rules, locker, Action.LOCK, page, None).allowed is True
    assert evaluate_access(rules, locker, Action.UNLOCK, page, None).allowed is False


def test_cidr_ipv4_and_ipv6_and_explicit_read_restrictions() -> None:
    """Explicit restrict_read overrides public default; CIDR allow rule grants scoped read."""
    rules = [
        AccessRule(
            rule_id="restrict-internal-tag",
            effect="restrict_read",
            actions=frozenset({Action.READ}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset({"internal-only"}),
            actor_ids=frozenset(),
            roles=frozenset(),
            cidrs=(),
            require_authenticated=False,
        ),
        AccessRule(
            rule_id="allow-corp-cidr-read",
            effect="allow",
            actions=frozenset({Action.READ}),
            page_ids=frozenset(),
            categories=frozenset(),
            tags=frozenset({"internal-only"}),
            actor_ids=frozenset(),
            roles=frozenset({"staff"}),
            cidrs=("198.51.100.0/24", "2001:db8:1::/48"),
            require_authenticated=True,
        ),
    ]
    internal_page = _page("page-secret-ops", {"ops"}, {"internal-only"}, False)
    staff = _user("user-staff", {"staff"})

    # Anonymous and off-network staff are denied.
    assert evaluate_access(rules, ANONYMOUS_PRINCIPAL, Action.READ, internal_page, "198.51.100.5").allowed is False
    assert evaluate_access(rules, staff, Action.READ, internal_page, "203.0.113.50").allowed is False

    # Staff from allowed IPv4 or IPv6 CIDR succeeds.
    assert evaluate_access(rules, staff, Action.READ, internal_page, "198.51.100.42").allowed is True
    assert evaluate_access(rules, staff, Action.READ, internal_page, "2001:db8:1::abcd").allowed is True


def test_existing_restrictions_preserved_and_tag_visibility_escalation_detected() -> None:
    """Updates omitting permissions keep restrictions; removing restricting tags flags escalation."""
    # Update does not mention permissions -> existing restricted policy remains intact.
    ref, restricted = resolve_page_policy_state(
        existing_policy_ref="policy-restricted-ops",
        existing_read_restricted=True,
        requested_policy_ref=None,
        requested_read_restricted=None,
        default_policy_ref="policy-public-read-default",
    )
    assert ref == "policy-restricted-ops"
    assert restricted is True

    # New page with no permission specified -> defaults to publicly readable.
    new_ref, new_restricted = resolve_page_policy_state(
        existing_policy_ref=None,
        existing_read_restricted=None,
        requested_policy_ref=None,
        requested_read_restricted=None,
        default_policy_ref="policy-public-read-default",
    )
    assert new_ref == "policy-public-read-default"
    assert new_restricted is False

    # Removing a restricting tag would expose the page to anonymous readers -> detected!
    restrict_rule = AccessRule(
        rule_id="restrict-secret-tag",
        effect="restrict_read",
        actions=frozenset({Action.READ}),
        page_ids=frozenset(),
        categories=frozenset(),
        tags=frozenset({"confidential"}),
        actor_ids=frozenset(),
        roles=frozenset(),
        cidrs=(),
        require_authenticated=False,
    )
    before = _page("page-sec", {"security"}, {"confidential"}, False)
    after_removed = _page("page-sec", {"security"}, {"general"}, False)
    after_safe = _page("page-sec", {"security"}, {"confidential", "audit"}, False)

    assert visibility_changed_by_metadata(before, after_removed, [restrict_rule], (), ()) is True
    assert visibility_changed_by_metadata(before, after_safe, [restrict_rule], (), ()) is False


def test_policy_store_serialization_roundtrip() -> None:
    """Rules deserialize cleanly from MCP JSON payloads and persist in PolicyStore."""
    raw = {
        "rule_id": "rule-cat-ops",
        "effect": "allow",
        "actions": ["modify", "lock"],
        "categories": ["ops"],
        "actor_ids": ["agent-1"],
        "cidrs": ["203.0.113.8"],
        "require_authenticated": True,
    }
    rule = deserialize_rule(raw)
    store = InMemoryPolicyStore([])
    store.upsert_rule(rule)
    listed = store.list_rules()
    assert len(listed) == 1
    serialized = serialize_rule(listed[0])
    assert serialized["actions"] == ["lock", "modify"]
    assert serialized["cidrs"] == ["203.0.113.8/32"]
    assert store.delete_rule("rule-cat-ops") is True
    assert store.list_rules() == ()


def test_authenticated_users_may_create_pages_by_default() -> None:
    """Authenticated users and admins may create pages; anonymous and role-less callers may not."""
    page = _page("page-new", set(), set(), False)
    assert evaluate_access([], _user("user-a", {"user"}), Action.CREATE, page, None).allowed is True
    assert (
        evaluate_access([], _user("admin-a", {"admin"}), Action.CREATE, page, None).allowed is True
    )
    assert evaluate_access([], ANONYMOUS_PRINCIPAL, Action.CREATE, page, None).allowed is False
    assert (
        evaluate_access([], _user("token-only", set()), Action.CREATE, page, None).allowed is False
    )


def test_explicit_deny_still_blocks_default_create() -> None:
    """An explicit deny rule beats the authenticated-create default."""
    deny = AccessRule(
        rule_id="deny-create",
        effect="deny",
        actions=frozenset({Action.CREATE}),
        page_ids=frozenset(),
        categories=frozenset(),
        tags=frozenset(),
        actor_ids=frozenset({"user-a"}),
        roles=frozenset(),
        cidrs=(),
        require_authenticated=True,
    )
    page = _page("page-new", set(), set(), False)
    assert (
        evaluate_access([deny], _user("user-a", {"user"}), Action.CREATE, page, None).allowed
        is False
    )
    assert (
        evaluate_access([deny], _user("user-b", {"user"}), Action.CREATE, page, None).allowed
        is True
    )


def test_author_rule_names_owner_and_visibility_management() -> None:
    """The author rule grants the owner read+modify; only the owner or manage_permissions may change visibility."""
    page = _page("page-own", {"linux"}, {"epel"}, True)
    owner = _user("user-owner", {"user"})
    other = _user("user-other", {"user"})
    admin = _user("user-admin", {"admin"})
    rule = build_author_access_rule("page-own", "user-owner")
    assert rule.rule_id == "author-access-page-own"
    assert rule.actions == frozenset({Action.READ, Action.MODIFY})
    assert find_page_owner_actor_ids([rule], "page-own") == frozenset({"user-owner"})
    assert find_page_owner_actor_ids([rule], "page-other") == frozenset()

    rules = [rule]
    assert evaluate_access(rules, owner, Action.MODIFY, page, None).allowed is True
    assert evaluate_access(rules, other, Action.MODIFY, page, None).allowed is False
    assert evaluate_access(rules, owner, Action.READ, page, None).allowed is True
    assert evaluate_access(rules, other, Action.READ, page, None).allowed is False

    assert (
        evaluate_visibility_management(rules, owner, page, None, frozenset({"user-owner"})).allowed
        is True
    )
    assert (
        evaluate_visibility_management(rules, other, page, None, frozenset({"user-owner"})).allowed
        is False
    )

    admin_rule = AccessRule(
        rule_id="bootstrap-role-admin-all",
        effect="allow",
        actions=frozenset({Action.MANAGE_PERMISSIONS}),
        page_ids=frozenset(),
        categories=frozenset(),
        tags=frozenset(),
        actor_ids=frozenset(),
        roles=frozenset({"admin"}),
        cidrs=(),
        require_authenticated=True,
    )
    assert evaluate_visibility_management(
        [rule, admin_rule], admin, page, None, frozenset({"user-owner"})
    ).allowed is True
