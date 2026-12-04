"""Decoupled identity and authorization package for Memit Wiki."""

from wiki.auth.identity import (
    ANONYMOUS_PRINCIPAL,
    ChainIdentityAdapter,
    IdentityAdapter,
    OidcJwtIdentityAdapter,
    Principal,
    RequestAuthContext,
    StaticTokenIdentityAdapter,
    extract_trusted_client_ip,
    normalize_ip,
    parse_bearer_token,
)
from wiki.auth.policy import (
    AccessRule,
    Action,
    AuthorizationDecision,
    Authorizer,
    PageAccessContext,
    PolicyEngine,
    evaluate_access,
    is_page_read_restricted,
    parse_cidr_network,
    resolve_page_policy_state,
    visibility_changed_by_metadata,
)
from wiki.auth.registry import (
    InMemoryPolicyStore,
    PolicyStore,
    deserialize_rule,
    serialize_rule,
)
from wiki.auth.runtime import (
    AuthMiddleware,
    RequestSecurityState,
    get_current_security_state,
)

__all__ = [
    "ANONYMOUS_PRINCIPAL",
    "AccessRule",
    "Action",
    "AuthMiddleware",
    "AuthorizationDecision",
    "Authorizer",
    "ChainIdentityAdapter",
    "IdentityAdapter",
    "InMemoryPolicyStore",
    "OidcJwtIdentityAdapter",
    "PageAccessContext",
    "PolicyEngine",
    "PolicyStore",
    "Principal",
    "RequestAuthContext",
    "RequestSecurityState",
    "StaticTokenIdentityAdapter",
    "deserialize_rule",
    "evaluate_access",
    "extract_trusted_client_ip",
    "get_current_security_state",
    "is_page_read_restricted",
    "normalize_ip",
    "parse_bearer_token",
    "parse_cidr_network",
    "resolve_page_policy_state",
    "serialize_rule",
    "visibility_changed_by_metadata",
]
