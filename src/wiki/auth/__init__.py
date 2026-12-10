"""Decoupled identity and authorization package for Memit Wiki."""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "ANONYMOUS_PRINCIPAL": ("wiki.auth.identity", "ANONYMOUS_PRINCIPAL"),
    "AccessRule": ("wiki.auth.policy", "AccessRule"),
    "Action": ("wiki.auth.policy", "Action"),
    "AsyncIdentityAdapter": ("wiki.auth.identity", "AsyncIdentityAdapter"),
    "AuthMiddleware": ("wiki.auth.runtime", "AuthMiddleware"),
    "AuthorizationDecision": ("wiki.auth.policy", "AuthorizationDecision"),
    "Authorizer": ("wiki.auth.policy", "Authorizer"),
    "ChainIdentityAdapter": ("wiki.auth.identity", "ChainIdentityAdapter"),
    "DEFAULT_MIN_PASSWORD_LENGTH": ("wiki.auth.users", "DEFAULT_MIN_PASSWORD_LENGTH"),
    "HttpJsonGetter": ("wiki.auth.identity", "HttpJsonGetter"),
    "HttpxJsonGetter": ("wiki.auth.identity", "HttpxJsonGetter"),
    "IdentityAdapter": ("wiki.auth.identity", "IdentityAdapter"),
    "InMemoryPolicyStore": ("wiki.auth.registry", "InMemoryPolicyStore"),
    "LocalTokenIdentityAdapter": ("wiki.auth.users", "LocalTokenIdentityAdapter"),
    "OidcEmailBindingIdentityAdapter": ("wiki.auth.users", "OidcEmailBindingIdentityAdapter"),
    "OidcJwksIdentityAdapter": ("wiki.auth.identity", "OidcJwksIdentityAdapter"),
    "OidcJwtIdentityAdapter": ("wiki.auth.identity", "OidcJwtIdentityAdapter"),
    "PageAccessContext": ("wiki.auth.policy", "PageAccessContext"),
    "PolicyEngine": ("wiki.auth.policy", "PolicyEngine"),
    "PolicyStore": ("wiki.auth.registry", "PolicyStore"),
    "Principal": ("wiki.auth.identity", "Principal"),
    "RequestAuthContext": ("wiki.auth.identity", "RequestAuthContext"),
    "RequestSecurityState": ("wiki.auth.runtime", "RequestSecurityState"),
    "StaticTokenIdentityAdapter": ("wiki.auth.identity", "StaticTokenIdentityAdapter"),
    "WorkersFetchJsonGetter": ("wiki.auth.identity", "WorkersFetchJsonGetter"),
    "author_access_rule_id": ("wiki.auth.policy", "author_access_rule_id"),
    "build_author_access_rule": ("wiki.auth.policy", "build_author_access_rule"),
    "build_page_readers_rule": ("wiki.auth.policy", "build_page_readers_rule"),
    "deserialize_rule": ("wiki.auth.registry", "deserialize_rule"),
    "evaluate_access": ("wiki.auth.policy", "evaluate_access"),
    "evaluate_visibility_management": ("wiki.auth.policy", "evaluate_visibility_management"),
    "extract_trusted_client_ip": ("wiki.auth.identity", "extract_trusted_client_ip"),
    "find_page_owner_actor_ids": ("wiki.auth.policy", "find_page_owner_actor_ids"),
    "generate_bearer_token": ("wiki.auth.users", "generate_bearer_token"),
    "get_current_security_state": ("wiki.auth.runtime", "get_current_security_state"),
    "hash_password": ("wiki.auth.users", "hash_password"),
    "hash_password_async": ("wiki.auth.users", "hash_password_async"),
    "hash_token": ("wiki.auth.users", "hash_token"),
    "is_admin_principal": ("wiki.auth.users", "is_admin_principal"),
    "is_email_verified_principal": ("wiki.auth.users", "is_email_verified_principal"),
    "is_page_read_restricted": ("wiki.auth.policy", "is_page_read_restricted"),
    "normalize_email": ("wiki.auth.users", "normalize_email"),
    "normalize_ip": ("wiki.auth.identity", "normalize_ip"),
    "page_readers_rule_id": ("wiki.auth.policy", "page_readers_rule_id"),
    "parse_bearer_token": ("wiki.auth.identity", "parse_bearer_token"),
    "parse_cidr_network": ("wiki.auth.policy", "parse_cidr_network"),
    "principal_from_user": ("wiki.auth.users", "principal_from_user"),
    "resolve_min_password_length": ("wiki.auth.users", "resolve_min_password_length"),
    "resolve_page_policy_state": ("wiki.auth.policy", "resolve_page_policy_state"),
    "serialize_rule": ("wiki.auth.registry", "serialize_rule"),
    "unverified_email_message": ("wiki.auth.users", "unverified_email_message"),
    "utc_future_iso": ("wiki.auth.users", "utc_future_iso"),
    "utc_now_iso": ("wiki.auth.users", "utc_now_iso"),
    "validate_password_strength": ("wiki.auth.users", "validate_password_strength"),
    "verify_password": ("wiki.auth.users", "verify_password"),
    "verify_password_async": ("wiki.auth.users", "verify_password_async"),
    "visibility_changed_by_metadata": ("wiki.auth.policy", "visibility_changed_by_metadata"),
}

__all__ = ['ANONYMOUS_PRINCIPAL', 'AccessRule', 'Action', 'AsyncIdentityAdapter', 'AuthMiddleware', 'AuthorizationDecision', 'Authorizer', 'ChainIdentityAdapter', 'DEFAULT_MIN_PASSWORD_LENGTH', 'HttpJsonGetter', 'HttpxJsonGetter', 'IdentityAdapter', 'InMemoryPolicyStore', 'LocalTokenIdentityAdapter', 'OidcEmailBindingIdentityAdapter', 'OidcJwksIdentityAdapter', 'OidcJwtIdentityAdapter', 'PageAccessContext', 'PolicyEngine', 'PolicyStore', 'Principal', 'RequestAuthContext', 'RequestSecurityState', 'StaticTokenIdentityAdapter', 'WorkersFetchJsonGetter', 'author_access_rule_id', 'build_author_access_rule', 'build_page_readers_rule', 'deserialize_rule', 'evaluate_access', 'evaluate_visibility_management', 'extract_trusted_client_ip', 'find_page_owner_actor_ids', 'generate_bearer_token', 'get_current_security_state', 'hash_password', 'hash_password_async', 'hash_token', 'is_admin_principal', 'is_email_verified_principal', 'is_page_read_restricted', 'normalize_email', 'normalize_ip', 'page_readers_rule_id', 'parse_bearer_token', 'parse_cidr_network', 'principal_from_user', 'resolve_min_password_length', 'resolve_page_policy_state', 'serialize_rule', 'unverified_email_message', 'utc_future_iso', 'utc_now_iso', 'validate_password_strength', 'verify_password', 'verify_password_async', 'visibility_changed_by_metadata']


def __getattr__(name: str) -> Any:
    """Lazily load submodules so importing the package stays cheap
    (Worker isolate memory: unused submodules never enter RAM).
    """
    try:
        module_name, attr = _EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = getattr(importlib.import_module(module_name), attr)
    globals()[name] = value
    return value
