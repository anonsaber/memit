"""ASGI request-scoped authentication context and middleware.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass

from starlette.types import ASGIApp, Receive, Scope, Send

from wiki.auth.identity import (
    ANONYMOUS_PRINCIPAL,
    ChainIdentityAdapter,
    Principal,
    RequestAuthContext,
    extract_trusted_client_ip,
)


@dataclass(frozen=True)
class RequestSecurityState:
    """Per-request authenticated principal and trusted entry-point client IP."""

    principal: Principal
    source_ip: str | None


_DEFAULT_SECURITY_STATE = RequestSecurityState(
    principal=ANONYMOUS_PRINCIPAL,
    source_ip=None,
)

_SECURITY_STATE: ContextVar[RequestSecurityState] = ContextVar(
    "memit_request_security_state",
    default=_DEFAULT_SECURITY_STATE,
)


def get_current_security_state() -> RequestSecurityState:
    """Return the immutable security state bound to the current async request."""
    return _SECURITY_STATE.get()


def _decode_scope_headers(scope: Scope) -> dict[str, str]:
    """Decode raw ASGI header byte tuples into a lowercase-keyed dictionary."""
    headers: dict[str, str] = {}
    for raw_key, raw_val in scope.get("headers", ()):
        key = raw_key.decode("latin-1").lower()
        val = raw_val.decode("latin-1")
        if key in headers:
            headers[key] = f"{headers[key]}, {val}"
        else:
            headers[key] = val
    return headers


class AuthMiddleware:
    """Pure ASGI middleware establishing per-request Principal and trusted source IP.

    # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
    """

    def __init__(
        self,
        app: ASGIApp,
        identity_adapter: ChainIdentityAdapter,
        trusted_ip_headers: Sequence[str],
    ) -> None:
        self._app = app
        self._identity_adapter = identity_adapter
        self._trusted_ip_headers = tuple(trusted_ip_headers)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Authenticate incoming HTTP requests and reset context strictly on exit."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        headers = _decode_scope_headers(scope)
        client = scope.get("client")
        peer_ip = str(client[0]) if client and len(client) >= 1 else None
        source_ip = extract_trusted_client_ip(headers, self._trusted_ip_headers, peer_ip)
        auth_ctx = RequestAuthContext(
            authorization_header=headers.get("authorization"),
            source_ip=source_ip,
            headers=headers,
        )
        principal = await self._identity_adapter.authenticate_async(auth_ctx)
        token = _SECURITY_STATE.set(RequestSecurityState(principal=principal, source_ip=source_ip))
        try:
            await self._app(scope, receive, send)
        finally:
            _SECURITY_STATE.reset(token)
