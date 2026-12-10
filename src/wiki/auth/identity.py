"""Decoupled identity adapters (Sync + Async OIDC JWKS) and trusted source IP extraction.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http import HTTPMethod
from typing import Any, Protocol

logger = logging.getLogger("memit.auth.identity")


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
    """Replaceable synchronous authentication adapter interface."""

    def authenticate(self, context: RequestAuthContext) -> Principal | None:
        """Return a Principal if this adapter recognizes the credentials, else None."""
        ...


class AsyncIdentityAdapter(Protocol):
    """Replaceable asynchronous authentication adapter (e.g. OIDC JWKS discovery)."""

    async def authenticate_async(self, context: RequestAuthContext) -> Principal | None:
        """Asynchronously authenticate request credentials and return Principal or None."""
        ...


class HttpJsonGetter(Protocol):
    """Transport abstraction for outbound GET JSON calls (OIDC discovery & JWKS)."""

    async def get_json(self, url: str, timeout_seconds: float) -> dict[str, Any]:
        """Fetch and decode a JSON object from url."""
        ...


class HttpxJsonGetter:
    """Async httpx GET JSON transport for local CPython tests and container scripts."""

    async def get_json(self, url: str, timeout_seconds: float) -> dict[str, Any]:
        """Execute an HTTP GET request via httpx and decode JSON."""
        import httpx

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return dict(resp.json())


class WorkersFetchJsonGetter:
    """Cloudflare Python Workers native fetch GET JSON transport."""

    async def get_json(self, url: str, timeout_seconds: float) -> dict[str, Any]:
        """Execute an outbound HTTP GET via Cloudflare Workers fetch."""
        from workers import fetch

        resp = await asyncio.wait_for(fetch(url, method=HTTPMethod.GET), timeout=timeout_seconds)
        status = int(resp.status)
        if status != 200:
            raise RuntimeError(f"OIDC metadata/JWKS GET {url} failed with HTTP {status}")
        return dict(json.loads(await resp.text()))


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


def _extract_roles_from_claims(decoded: Mapping[str, Any], roles_claim: str) -> frozenset[str]:
    """Extract normalized role/group names from decoded JWT claims."""
    raw_roles = decoded.get(roles_claim)
    if raw_roles is None and roles_claim != "groups":
        raw_roles = decoded.get("groups")
    if isinstance(raw_roles, list | tuple | set):
        return frozenset(str(r).strip() for r in raw_roles if str(r).strip())
    if isinstance(raw_roles, str) and raw_roles.strip():
        return frozenset({raw_roles.strip()})
    return frozenset()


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
    """Synchronous OIDC/JWT Bearer adapter with pluggable signing-key resolution.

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
        # Lazy: PyJWT pulls cryptography (~21MB RSS); only OIDC requests pay.
        import jwt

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

        return Principal(
            actor_id=raw_actor.strip(),
            authenticated=True,
            roles=_extract_roles_from_claims(decoded, self._roles_claim),
            provider=self._provider_name,
            claims=dict(decoded),
        )


class OidcJwksIdentityAdapter:
    """Async OpenID Connect adapter with automatic discovery, JWKS caching, and key rotation.

    Compatible with Dex, Rauthy, Keycloak, Authentik, Authelia, and any OIDC Core 1.0 provider.
    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    def __init__(
        self,
        issuer: str,
        audience: str,
        jwks_url: str | None,
        getter: HttpJsonGetter,
        algorithms: Sequence[str],
        actor_claim: str,
        roles_claim: str,
        provider_name: str,
        cache_ttl_seconds: float,
        timeout_seconds: float,
    ) -> None:
        self._issuer = issuer.rstrip("/")
        self._audience = audience
        self._jwks_url = jwks_url.strip() if jwks_url else None
        self._getter = getter
        self._algorithms = tuple(algorithms)
        self._actor_claim = actor_claim
        self._roles_claim = roles_claim
        self._provider_name = provider_name
        self._cache_ttl_seconds = cache_ttl_seconds
        self._timeout_seconds = timeout_seconds
        self._keys_by_kid: dict[str, Any] = {}
        self._all_keys: list[Any] = []
        self._cache_expires_at: float = 0.0
        self._unknown_kid_cooldown_until: float = 0.0
        self._unknown_kid_cooldown_seconds: float = 30.0

    async def _resolve_jwks_url(self) -> str:
        """Discover jwks_uri via /.well-known/openid-configuration if not explicitly configured."""
        if self._jwks_url:
            return self._jwks_url
        discovery_url = f"{self._issuer}/.well-known/openid-configuration"
        metadata = await self._getter.get_json(discovery_url, self._timeout_seconds)
        uri = str(metadata.get("jwks_uri") or "").strip()
        if not uri:
            raise RuntimeError(f"OIDC discovery document at {discovery_url} missing jwks_uri")
        self._jwks_url = uri
        return uri

    async def _refresh_jwks(self) -> None:
        """Fetch JWKS keys from the OIDC provider and refresh the in-isolate cache."""
        jwks_url = await self._resolve_jwks_url()
        jwks_doc = await self._getter.get_json(jwks_url, self._timeout_seconds)
        raw_keys = jwks_doc.get("keys")
        if not isinstance(raw_keys, list) or not raw_keys:
            raise RuntimeError(f"JWKS endpoint {jwks_url} returned no keys")

        import jwt  # Lazy: see authenticate() — avoids cryptography at startup.

        keys_by_kid: dict[str, Any] = {}
        all_keys: list[Any] = []
        for jwk_dict in raw_keys:
            if not isinstance(jwk_dict, dict):
                continue
            try:
                key_obj = jwt.PyJWK.from_dict(jwk_dict).key
            except Exception as exc:  # noqa: BLE001
                logger.warning("Skipping unsupported JWK entry: %s", exc)
                continue
            all_keys.append(key_obj)
            kid = jwk_dict.get("kid")
            if isinstance(kid, str) and kid:
                keys_by_kid[kid] = key_obj

        self._keys_by_kid = keys_by_kid
        self._all_keys = all_keys
        self._cache_expires_at = time.monotonic() + self._cache_ttl_seconds

    async def _get_candidate_keys(self, kid: str | None) -> list[Any]:
        """Return cached signing keys, refreshing once on expiry or unknown kid (with cooldown on miss)."""
        now = time.monotonic()
        if now >= self._cache_expires_at or not self._all_keys:
            await self._refresh_jwks()
        if kid:
            if kid in self._keys_by_kid:
                return [self._keys_by_kid[kid]]
            # Key rotation: refresh JWKS on unknown kid; if the kid is still absent after
            # refreshing, enforce a cooldown so forged random kids cannot flood JWKS fetches.
            if now >= self._unknown_kid_cooldown_until:
                await self._refresh_jwks()
                if kid in self._keys_by_kid:
                    return [self._keys_by_kid[kid]]
                self._unknown_kid_cooldown_until = time.monotonic() + self._unknown_kid_cooldown_seconds
            return []
        return list(self._all_keys)

    async def authenticate_async(self, context: RequestAuthContext) -> Principal | None:
        """Verify an OIDC Bearer JWT using discovered/cached JWKS keys."""
        token = parse_bearer_token(context.authorization_header)
        if token is None:
            return None
        import jwt  # Lazy: see authenticate() — avoids cryptography at startup.

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            return None

        kid = header.get("kid") if isinstance(header.get("kid"), str) else None
        try:
            candidate_keys = await self._get_candidate_keys(kid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("OIDC JWKS refresh failed (%s): %s", self._issuer, exc)
            return None

        for key_obj in candidate_keys:
            try:
                decoded = jwt.decode(
                    token,
                    key_obj,
                    algorithms=list(self._algorithms),
                    audience=self._audience,
                    issuer=self._issuer,
                    options={"require": ["exp", "iss", "aud", self._actor_claim]},
                )
            except jwt.PyJWTError:
                continue

            raw_actor = decoded.get(self._actor_claim)
            if not isinstance(raw_actor, str) or not raw_actor.strip():
                return None

            return Principal(
                actor_id=raw_actor.strip(),
                authenticated=True,
                roles=_extract_roles_from_claims(decoded, self._roles_claim),
                provider=self._provider_name,
                claims=dict(decoded),
            )
        return None


class ChainIdentityAdapter:
    """Composite adapter evaluating replaceable sync and async identity adapters in order."""

    def __init__(self, adapters: Sequence[IdentityAdapter | AsyncIdentityAdapter]) -> None:
        self._adapters = tuple(adapters)

    def authenticate(self, context: RequestAuthContext) -> Principal:
        """Synchronously evaluate sync adapters (returns ANONYMOUS_PRINCIPAL if none match)."""
        for adapter in self._adapters:
            if hasattr(adapter, "authenticate"):
                principal = adapter.authenticate(context)
                if principal is not None:
                    return principal
        return ANONYMOUS_PRINCIPAL

    async def authenticate_async(self, context: RequestAuthContext) -> Principal:
        """Evaluate both sync and async identity adapters in configured order."""
        for adapter in self._adapters:
            if hasattr(adapter, "authenticate_async"):
                principal = await adapter.authenticate_async(context)
            elif hasattr(adapter, "authenticate"):
                principal = adapter.authenticate(context)
            else:
                principal = None
            if principal is not None:
                return principal
        return ANONYMOUS_PRINCIPAL
