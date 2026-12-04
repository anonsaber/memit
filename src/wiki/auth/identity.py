"""Decoupled identity adapters and trusted source IP extraction.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import jwt


@dataclass(frozen=True)
class Principal:
    """Authenticated or anonymous caller identity established at an entry point."""

    actor_id: str | None
    authenticated: bool
    roles: frozenset[str]
    provider: str
    claims: Mapping[str, Any]


ANONYMOUS_PRINCIPAL = Principal(
    actor_id=None,
    authenticated=False,
    roles=frozenset(),
    provider="anonymous",
    claims={},
)


@dataclass(frozen=True)
class RequestAuthContext:
    """Normalized request authentication inputs passed to identity adapters."""

    authorization_header: str | None
    source_ip: str | None
    headers: Mapping[str, str]


class IdentityAdapter(Protocol):
    """Replaceable authentication adapter interface decoupled from core Wiki logic.

    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    def authenticate(self, context: RequestAuthContext) -> Principal | None:
        """Return a Principal if this adapter recognizes the credentials, else None."""
        ...


def parse_bearer_token(authorization_header: str | None) -> str | None:
    """Extract a Bearer token from an Authorization header without mutating inputs."""
    if not authorization_header:
        return None
    parts = authorization_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def normalize_ip(raw_ip: str | None) -> str | None:
    """Validate and canonicalize an IPv4/IPv6 address, returning None if invalid."""
    if not raw_ip:
        return None
    candidate = raw_ip.strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def extract_trusted_client_ip(
    headers: Mapping[str, str],
    trusted_ip_headers: Sequence[str],
    fallback_peer_ip: str | None,
) -> str | None:
    """Extract the client source IP from trusted entry-point headers only.

    On Cloudflare Workers, CF-Connecting-IP is populated by the trusted edge entry point.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """
    lowered = {key.lower(): value for key, value in headers.items()}
    for header_name in trusted_ip_headers:
        raw_val = lowered.get(header_name.lower())
        if raw_val:
            first_hop = raw_val.split(",", 1)[0].strip()
            normalized = normalize_ip(first_hop)
            if normalized is not None:
                return normalized
    return normalize_ip(fallback_peer_ip)


class StaticTokenIdentityAdapter:
    """Simple replaceable adapter mapping bearer tokens to preconfigured Principals.

    Intended for internal background agents, service accounts, and isolated tests.
    """

    def __init__(self, tokens: Mapping[str, Principal]) -> None:
        self._tokens: dict[str, Principal] = dict(tokens)

    def authenticate(self, context: RequestAuthContext) -> Principal | None:
        """Authenticate a Bearer token against the configured token table."""
        token = parse_bearer_token(context.authorization_header)
        if token is None:
            return None
        return self._tokens.get(token)


class OidcJwtIdentityAdapter:
    """OIDC/JWT Bearer adapter with pluggable signing-key resolution.

    Provider-specific JWKS fetching stays outside this module via `key_resolver`.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    def __init__(
        self,
        issuer: str,
        audience: str,
        algorithms: Sequence[str],
        key_resolver: Callable[[dict[str, Any]], Any],
        actor_claim: str,
        roles_claim: str,
        provider_name: str,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        self._algorithms = tuple(algorithms)
        self._key_resolver = key_resolver
        self._actor_claim = actor_claim
        self._roles_claim = roles_claim
        self._provider_name = provider_name

    def authenticate(self, context: RequestAuthContext) -> Principal | None:
        """Verify an OIDC JWT Bearer token and map claims to a Principal."""
        token = parse_bearer_token(context.authorization_header)
        if token is None:
            return None
        try:
            header = jwt.get_unverified_header(token)
            signing_key = self._key_resolver(header)
            if signing_key is None:
                return None
            decoded = jwt.decode(
                token,
                signing_key,
                algorithms=list(self._algorithms),
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", self._actor_claim]},
            )
        except jwt.PyJWTError:
            return None

        raw_actor = decoded.get(self._actor_claim)
        if not isinstance(raw_actor, str) or not raw_actor.strip():
            return None

        raw_roles = decoded.get(self._roles_claim, ())
        roles = (
            frozenset(str(r) for r in raw_roles if str(r).strip())
            if isinstance(raw_roles, list | tuple | set)
            else frozenset()
        )
        return Principal(
            actor_id=raw_actor.strip(),
            authenticated=True,
            roles=roles,
            provider=self._provider_name,
            claims=dict(decoded),
        )


class ChainIdentityAdapter:
    """Composite adapter evaluating replaceable identity adapters in order."""

    def __init__(self, adapters: Sequence[IdentityAdapter]) -> None:
        self._adapters = tuple(adapters)

    def authenticate(self, context: RequestAuthContext) -> Principal:
        """Return the first matched Principal or ANONYMOUS_PRINCIPAL."""
        for adapter in self._adapters:
            principal = adapter.authenticate(context)
            if principal is not None:
                return principal
        return ANONYMOUS_PRINCIPAL
