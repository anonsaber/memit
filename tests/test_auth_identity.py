"""TDD tests for decoupled identity adapters and trusted source IP extraction.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import time
from typing import Any

import jwt

from wiki.auth.identity import (
    ANONYMOUS_PRINCIPAL,
    ChainIdentityAdapter,
    OidcJwtIdentityAdapter,
    Principal,
    RequestAuthContext,
    StaticTokenIdentityAdapter,
    extract_trusted_client_ip,
)


def test_static_token_and_chain_fallback_to_anonymous() -> None:
    """Recognized tokens authenticate; missing or unknown tokens fall back to anonymous."""
    agent = Principal(
        actor_id="agent-bg-1",
        authenticated=True,
        roles=frozenset({"maintenance"}),
        provider="static-token",
        claims={},
    )
    chain = ChainIdentityAdapter([StaticTokenIdentityAdapter({"tok-secret": agent})])

    matched = chain.authenticate(
        RequestAuthContext(authorization_header="Bearer tok-secret", source_ip="203.0.113.8", headers={})
    )
    assert matched == agent

    missing = chain.authenticate(
        RequestAuthContext(authorization_header=None, source_ip="203.0.113.8", headers={})
    )
    assert missing == ANONYMOUS_PRINCIPAL

    invalid = chain.authenticate(
        RequestAuthContext(authorization_header="Bearer wrong-token", source_ip="203.0.113.8", headers={})
    )
    assert invalid == ANONYMOUS_PRINCIPAL


def test_oidc_jwt_adapter_verifies_claims_and_rejects_bad_tokens() -> None:
    """OIDC JWT adapter must verify signature, issuer, audience, expiry, and extract roles."""
    signing_secret = "unit-test-hmac-key-32-bytes-minimum!!"
    adapter = OidcJwtIdentityAdapter(
        issuer="https://idp.example.test",
        audience="memit-wiki",
        algorithms=("HS256",),
        key_resolver=lambda header: signing_secret if header.get("kid") == "k1" else None,
        actor_claim="sub",
        roles_claim="roles",
        provider_name="oidc-test",
    )

    now = int(time.time())
    valid_token = jwt.encode(
        {
            "sub": "user-alice",
            "iss": "https://idp.example.test",
            "aud": "memit-wiki",
            "exp": now + 300,
            "roles": ["editor", "reviewer"],
        },
        signing_secret,
        algorithm="HS256",
        headers={"kid": "k1"},
    )
    principal = adapter.authenticate(
        RequestAuthContext(authorization_header=f"Bearer {valid_token}", source_ip=None, headers={})
    )
    assert principal is not None
    assert principal.authenticated is True
    assert principal.actor_id == "user-alice"
    assert principal.roles == frozenset({"editor", "reviewer"})
    assert principal.provider == "oidc-test"

    expired_token = jwt.encode(
        {
            "sub": "user-alice",
            "iss": "https://idp.example.test",
            "aud": "memit-wiki",
            "exp": now - 10,
        },
        signing_secret,
        algorithm="HS256",
        headers={"kid": "k1"},
    )
    assert (
        adapter.authenticate(
            RequestAuthContext(authorization_header=f"Bearer {expired_token}", source_ip=None, headers={})
        )
        is None
    )

    wrong_aud_token = jwt.encode(
        {
            "sub": "user-alice",
            "iss": "https://idp.example.test",
            "aud": "other-service",
            "exp": now + 300,
        },
        signing_secret,
        algorithm="HS256",
        headers={"kid": "k1"},
    )
    assert (
        adapter.authenticate(
            RequestAuthContext(authorization_header=f"Bearer {wrong_aud_token}", source_ip=None, headers={})
        )
        is None
    )


def test_custom_replaceable_identity_adapter() -> None:
    """Any provider implementing IdentityAdapter Protocol plugs into ChainIdentityAdapter."""

    class HeaderAssertionAdapter:
        def authenticate(self, context: RequestAuthContext) -> Principal | None:
            user = context.headers.get("x-external-sso-user")
            if not user:
                return None
            return Principal(
                actor_id=user,
                authenticated=True,
                roles=frozenset({"sso-member"}),
                provider="external-sso",
                claims={"header": "x-external-sso-user"},
            )

    chain = ChainIdentityAdapter([HeaderAssertionAdapter()])
    res = chain.authenticate(
        RequestAuthContext(
            authorization_header=None,
            source_ip="198.51.100.4",
            headers={"x-external-sso-user": "user-bob"},
        )
    )
    assert res.actor_id == "user-bob"
    assert res.provider == "external-sso"


def test_trusted_client_ip_prefers_cloudflare_header_and_ignores_untrusted() -> None:
    """CF-Connecting-IP must win over spoofable X-Forwarded-For when configured as trusted."""
    headers: dict[str, Any] = {
        "CF-Connecting-IP": "203.0.113.8",
        "X-Forwarded-For": "198.51.100.99",
    }
    ip = extract_trusted_client_ip(headers, ("CF-Connecting-IP",), "192.0.2.1")
    assert ip == "203.0.113.8"

    # Untrusted header alone falls back to peer IP when not in trusted_ip_headers.
    ip_fallback = extract_trusted_client_ip(
        {"X-Forwarded-For": "198.51.100.99"}, ("CF-Connecting-IP",), "192.0.2.5"
    )
    assert ip_fallback == "192.0.2.5"
