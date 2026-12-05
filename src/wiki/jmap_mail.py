"""Outbound email over JMAP (RFC 8620 core + RFC 8621 mail/submission).

The Worker sends mail by calling a self-hosted JMAP server (Stalwart) over
HTTPS fetch: GET the session object for the API URL and mail account id,
then POST one request that creates the message (Email/set) and submits it
(EmailSubmission/set). No SMTP is involved: Workers cannot open port 25,
and the Python runtime has no SMTP library for ports 465/587 (see
docs/default-en/LIMITED.md section 5).

Outbound mail is a new capability outside docs/default-en/ACCEPTANCE.md
and PLANS.md, which cover inbound email ingestion only; there is no
acceptance text to annotate here. Configuration comes only from Worker
environment variables (JMAP_SESSION_URL, JMAP_USERNAME, JMAP_PASSWORD,
optional JMAP_FROM_EMAIL); no host is hardcoded. Credentials are Worker
secrets, never stored in code or in wrangler.jsonc.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import random
import time
from http import HTTPMethod
from typing import Any, Protocol

logger = logging.getLogger("memit.jmap_mail")

# [FIRST_PRINCIPLES]: Prefer a single flat module over a nested provider tree.
JMAP_TIMEOUT_SECONDS = 10.0
JMAP_MAX_ATTEMPTS = 3
JMAP_RETRY_DELAY_SECONDS = 0.5
JMAP_SESSION_CACHE_TTL_SECONDS = 300.0
JMAP_CAPABILITIES = (
    "urn:ietf:params:jmap:core",
    "urn:ietf:params:jmap:mail",
    "urn:ietf:params:jmap:submission",
)
JMAP_MAIL_CAPABILITY = "urn:ietf:params:jmap:mail"


class JmapMailError(RuntimeError):
    """Raised when a JMAP send fails with a clear, actionable reason."""


class JmapTransport(Protocol):
    """Transport abstraction for authenticated JMAP JSON calls."""

    async def get_json(
        self, url: str, headers: dict[str, str], timeout_seconds: float
    ) -> tuple[int, dict[str, Any]]:
        """GET url with headers and return (status, decoded JSON body)."""
        ...

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> tuple[int, dict[str, Any]]:
        """POST a JSON payload with headers and return (status, decoded JSON body)."""
        ...


def _decode_json_object(text: str) -> dict[str, Any]:
    """Decode a JSON object body; non-JSON bodies surface as raw_text for diagnostics."""
    try:
        body = json.loads(text)
    except ValueError:
        return {"raw_text": text}
    return body if isinstance(body, dict) else {"raw_text": text}


class HttpxJmapTransport:
    """Async httpx transport for local CPython tests and scripts."""

    async def get_json(
        self, url: str, headers: dict[str, str], timeout_seconds: float
    ) -> tuple[int, dict[str, Any]]:
        """Execute an HTTP GET request via httpx and return status and JSON body."""
        import httpx

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.get(url, headers=headers)
            return resp.status_code, _decode_json_object(resp.text)

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> tuple[int, dict[str, Any]]:
        """Execute an HTTP POST request via httpx and return status and JSON body."""
        import httpx

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(url, headers=headers, json=payload)
            return resp.status_code, _decode_json_object(resp.text)


class WorkersFetchJmapTransport:
    """Cloudflare Python Workers native fetch transport."""

    async def get_json(
        self, url: str, headers: dict[str, str], timeout_seconds: float
    ) -> tuple[int, dict[str, Any]]:
        """Execute an outbound HTTP GET via Cloudflare Workers fetch."""
        from workers import fetch

        resp = await asyncio.wait_for(
            fetch(url, method=HTTPMethod.GET, headers=headers), timeout=timeout_seconds
        )
        return int(resp.status), _decode_json_object(await resp.text())

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> tuple[int, dict[str, Any]]:
        """Execute an outbound HTTP POST via Cloudflare Workers fetch."""
        from workers import fetch

        resp = await asyncio.wait_for(
            fetch(
                url,
                method=HTTPMethod.POST,
                headers=headers,
                body=json.dumps(payload, ensure_ascii=False),
            ),
            timeout=timeout_seconds,
        )
        return int(resp.status), _decode_json_object(await resp.text())


def basic_auth_header(username: str, password: str) -> str:
    """Build a Basic Authorization header value from username and app password."""
    raw = f"{username}:{password}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


def parse_jmap_session(session: dict[str, Any]) -> tuple[str, str]:
    """Extract (apiUrl, mail accountId) from a JMAP session object."""
    api_url = session.get("apiUrl")
    if not isinstance(api_url, str) or not api_url:
        raise JmapMailError("JMAP session object has no apiUrl.")
    accounts = session.get("primaryAccounts")
    if not isinstance(accounts, dict):
        raise JmapMailError("JMAP session object has no primaryAccounts.")
    account_id = accounts.get(JMAP_MAIL_CAPABILITY)
    if not isinstance(account_id, str) or not account_id:
        raise JmapMailError("JMAP session object has no mail primary account.")
    return api_url, account_id


def _method_result(body: dict[str, Any], method_name: str, call_id: str) -> dict[str, Any]:
    """Extract one method's result from a JMAP response; method errors become JmapMailError."""
    responses = body.get("methodResponses")
    if not isinstance(responses, list):
        raise JmapMailError("JMAP response has no methodResponses.")
    for entry in responses:
        if not isinstance(entry, list) or len(entry) < 3:
            continue
        name, result, entry_call_id = entry[0], entry[1], entry[2]
        if entry_call_id != call_id:
            continue
        if name == "error":
            error_type = result.get("type", "error") if isinstance(result, dict) else "error"
            description = result.get("description", "") if isinstance(result, dict) else ""
            detail = f": {description}" if description else ""
            raise JmapMailError(f"JMAP {method_name} failed ({error_type}){detail}")
        if name == method_name and isinstance(result, dict):
            return result
    raise JmapMailError(f"JMAP response has no result for {method_name} ({call_id}).")


def _pick_drafts_mailbox(result: dict[str, Any]) -> str:
    """Find the id of the mailbox with role 'drafts' in a Mailbox/get result."""
    mailboxes = result.get("list")
    if not isinstance(mailboxes, list):
        raise JmapMailError("JMAP Mailbox/get returned no mailbox list.")
    for mailbox in mailboxes:
        if (
            isinstance(mailbox, dict)
            and mailbox.get("role") == "drafts"
            and isinstance(mailbox.get("id"), str)
        ):
            return str(mailbox["id"])
    raise JmapMailError("JMAP account has no mailbox with role 'drafts'.")


def _pick_identity(result: dict[str, Any], from_email: str) -> str:
    """Find the sending identity id matching from_email in an Identity/get result."""
    identities = result.get("list")
    if not isinstance(identities, list) or not identities:
        raise JmapMailError("JMAP account has no sending identity.")
    wanted = from_email.strip().lower()
    for identity in identities:
        if (
            isinstance(identity, dict)
            and str(identity.get("email", "")).strip().lower() == wanted
            and isinstance(identity.get("id"), str)
        ):
            return str(identity["id"])
    raise JmapMailError(f"JMAP account has no sending identity for {from_email!r}.")


class JmapMailSender:
    """Send plain-text email through a JMAP server over HTTPS fetch.

    A class is used here because this is a connector to an external
    interface (per AGENTS.md code style); everything else stays pure
    functions. The sender is stateless per send: session, mailbox, and
    identity are discovered fresh on every call, so no stale state can
    survive a server-side change.
    """

    def __init__(
        self,
        session_url: str,
        username: str,
        password: str,
        from_email: str | None = None,
        transport: JmapTransport | None = None,
        timeout_seconds: float = JMAP_TIMEOUT_SECONDS,
        max_attempts: int = JMAP_MAX_ATTEMPTS,
        session_cache_ttl_seconds: float = JMAP_SESSION_CACHE_TTL_SECONDS,
    ) -> None:
        self._session_url = session_url.strip()
        self._username = username.strip()
        self._password = password
        self._from_email = (from_email or "").strip() or self._username
        self._transport = transport if transport is not None else HttpxJmapTransport()
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max(1, max_attempts)
        self._session_cache_ttl_seconds = max(0.0, session_cache_ttl_seconds)
        self._cached_context: tuple[str, str, str, str] | None = None
        self._cached_context_expires_at: float = 0.0

    @property
    def is_configured(self) -> bool:
        """True when session URL, username, and password are all present."""
        return bool(self._session_url and self._username and self._password)

    @property
    def from_email(self) -> str:
        """The sending identity email (explicit JMAP_FROM_EMAIL or the login username)."""
        return self._from_email

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": basic_auth_header(self._username, self._password),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _call(
        self, method: str, url: str, payload: dict[str, Any] | None
    ) -> dict[str, Any]:
        """One authenticated JMAP call, retrying transient failures with warning logs."""
        headers = self._headers()
        last_error: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                if method == "GET":
                    status, body = await self._transport.get_json(
                        url, headers, self._timeout_seconds
                    )
                else:
                    assert payload is not None
                    status, body = await self._transport.post_json(
                        url, headers, payload, self._timeout_seconds
                    )
            except (TimeoutError, ConnectionError, OSError) as exc:
                last_error = exc
                logger.warning(
                    "JMAP %s %s failed (attempt %d/%d): %s",
                    method,
                    url,
                    attempt,
                    self._max_attempts,
                    exc,
                )
            else:
                if status in (401, 403):
                    raise JmapMailError(
                        "JMAP authentication failed; check JMAP_USERNAME and JMAP_PASSWORD."
                    )
                if status == 404:
                    raise JmapMailError(f"JMAP endpoint not found: {url}.")
                if status == 429 or status >= 500:
                    last_error = JmapMailError(f"JMAP request failed with HTTP {status}.")
                    logger.warning(
                        "JMAP %s %s returned HTTP %d (attempt %d/%d)",
                        method,
                        url,
                        status,
                        attempt,
                        self._max_attempts,
                    )
                elif status != 200:
                    raise JmapMailError(f"JMAP request failed with HTTP {status}.")
                else:
                    return body
            if attempt < self._max_attempts:
                await asyncio.sleep(
                    JMAP_RETRY_DELAY_SECONDS * attempt + random.uniform(0.0, 0.15)
                )
        assert last_error is not None
        raise JmapMailError(
            f"JMAP request to {url} failed after {self._max_attempts} attempts: {last_error}"
        )

    async def _discover_mailbox_and_identity(
        self, api_url: str, account_id: str
    ) -> tuple[str, str]:
        """Find the drafts mailbox id and the sending identity id for this account."""
        body = await self._call(
            "POST",
            api_url,
            {
                "using": list(JMAP_CAPABILITIES),
                "methodCalls": [
                    ["Mailbox/get", {"accountId": account_id}, "m0"],
                    ["Identity/get", {"accountId": account_id}, "i0"],
                ],
            },
        )
        mailbox_id = _pick_drafts_mailbox(_method_result(body, "Mailbox/get", "m0"))
        identity_id = _pick_identity(
            _method_result(body, "Identity/get", "i0"), self._from_email
        )
        return mailbox_id, identity_id

    async def _resolve_context(self) -> tuple[tuple[str, str, str, str], bool]:
        """Return ((api_url, account_id, mailbox_id, identity_id), from_cache)."""
        now = time.monotonic()
        if (
            self._cached_context is not None
            and self._session_cache_ttl_seconds > 0
            and now < self._cached_context_expires_at
        ):
            return self._cached_context, True
        session = await self._call("GET", self._session_url, None)
        api_url, account_id = parse_jmap_session(session)
        mailbox_id, identity_id = await self._discover_mailbox_and_identity(api_url, account_id)
        ctx = (api_url, account_id, mailbox_id, identity_id)
        if self._session_cache_ttl_seconds > 0:
            self._cached_context = ctx
            self._cached_context_expires_at = now + self._session_cache_ttl_seconds
        return ctx, False

    async def _post_email_and_submission(
        self,
        ctx: tuple[str, str, str, str],
        recipient: str,
        subject: str,
        text_body: str,
    ) -> None:
        api_url, account_id, mailbox_id, identity_id = ctx
        result = await self._call(
            "POST",
            api_url,
            {
                "using": list(JMAP_CAPABILITIES),
                "methodCalls": [
                    [
                        "Email/set",
                        {
                            "accountId": account_id,
                            "create": {
                                "msg1": {
                                    "mailboxIds": {mailbox_id: True},
                                    "from": [{"email": self._from_email}],
                                    "to": [{"email": recipient}],
                                    "subject": subject,
                                    "textBody": [{"partId": "text", "type": "text/plain"}],
                                    "bodyValues": {"text": {"value": text_body}},
                                }
                            },
                        },
                        "c1",
                    ],
                    [
                        "EmailSubmission/set",
                        {
                            "accountId": account_id,
                            "create": {
                                "sub1": {
                                    "identityId": identity_id,
                                    "emailId": "#msg1",
                                    "envelope": {
                                        "mailFrom": {"email": self._from_email},
                                        "rcptTo": [{"email": recipient}],
                                    },
                                }
                            },
                        },
                        "c2",
                    ],
                ],
            },
        )
        created_email = _method_result(result, "Email/set", "c1").get("created") or {}
        if "msg1" not in created_email:
            raise JmapMailError("JMAP Email/set did not create the draft message.")
        created_submission = _method_result(result, "EmailSubmission/set", "c2").get("created") or {}
        if "sub1" not in created_submission:
            raise JmapMailError("JMAP EmailSubmission/set did not accept the message.")

    async def send_mail(self, to: str, subject: str, text_body: str) -> None:
        """Send one plain-text email; caches session/mailbox/identity with stale-refresh fallback."""
        if not self.is_configured:
            raise JmapMailError(
                "Outbound email is not configured: set JMAP_SESSION_URL, "
                "JMAP_USERNAME, and JMAP_PASSWORD."
            )
        recipient = to.strip()
        if not recipient or "@" not in recipient or not subject or not text_body:
            raise ValueError("send_mail requires a recipient email, subject, and text body.")
        ctx, from_cache = await self._resolve_context()
        try:
            await self._post_email_and_submission(ctx, recipient, subject, text_body)
        except JmapMailError:
            if not from_cache:
                raise
            # Invalidate cached session/mailbox/identity and retry once with fresh discovery.
            self._cached_context = None
            self._cached_context_expires_at = 0.0
            fresh_ctx, _ = await self._resolve_context()
            await self._post_email_and_submission(fresh_ctx, recipient, subject, text_body)


def build_jmap_mail_sender(
    session_url: str,
    username: str,
    password: str,
    from_email: str | None = None,
    transport: JmapTransport | None = None,
) -> JmapMailSender | None:
    """Build a JMAP sender from Worker env values; None when any required value is missing."""
    sender = JmapMailSender(
        session_url=session_url,
        username=username,
        password=password,
        from_email=from_email,
        transport=transport,
    )
    return sender if sender.is_configured else None
