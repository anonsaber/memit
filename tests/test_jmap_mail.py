"""Tests for the JMAP outbound-mail transport (src/wiki/jmap_mail.py).

All network behavior runs against a scripted fake transport; no live
server is involved. The sender must never hardcode a host: the session
URL, username, and password all come from configuration.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from wiki.jmap_mail import (
    JmapMailError,
    JmapMailSender,
    JmapTransport,
    basic_auth_header,
    build_jmap_mail_sender,
    parse_jmap_session,
)

_SESSION_URL = "https://jmap.test/jmap/session"
_API_URL = "https://jmap.test/jmap/"
_USERNAME = "memit@example.com"
_PASSWORD = "app-password-for-tests"

_SESSION_BODY = {
    "capabilities": {
        "urn:ietf:params:jmap:core": {},
        "urn:ietf:params:jmap:mail": {},
        "urn:ietf:params:jmap:submission": {},
    },
    "accounts": {"acc1": {"name": "memit", "isPersonal": True, "isReadOnly": False}},
    "primaryAccounts": {"urn:ietf:params:jmap:mail": "acc1"},
    "username": _USERNAME,
    "apiUrl": _API_URL,
}

_DISCOVERY_BODY = {
    "methodResponses": [
        [
            "Mailbox/get",
            {
                "accountId": "acc1",
                "list": [
                    {"id": "mb-inbox", "role": "inbox"},
                    {"id": "mb-drafts", "role": "drafts"},
                ],
            },
            "m0",
        ],
        [
            "Identity/get",
            {
                "accountId": "acc1",
                "list": [{"id": "id-1", "email": _USERNAME}],
            },
            "i0",
        ],
    ]
}

_SEND_OK_BODY = {
    "methodResponses": [
        ["Email/set", {"accountId": "acc1", "created": {"msg1": {"id": "em-1"}}}, "c1"],
        ["EmailSubmission/set", {"accountId": "acc1", "created": {"sub1": {"id": "sub-1"}}}, "c2"],
    ]
}


class FakeJmapTransport:
    """Scripted JMAP transport recording every call and its Authorization header."""

    def __init__(self, responses: list[tuple[int, dict[str, Any]]]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []
        self.headers_seen: list[dict[str, str]] = []

    async def get_json(
        self, url: str, headers: dict[str, str], timeout_seconds: float
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append(("GET", url, None))
        self.headers_seen.append(dict(headers))
        return self._next()

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append(("POST", url, payload))
        self.headers_seen.append(dict(headers))
        return self._next()

    def _next(self) -> tuple[int, dict[str, Any]]:
        if not self._responses:
            raise AssertionError("FakeJmapTransport ran out of scripted responses")
        return self._responses.pop(0)


def _sender(
    transport: JmapTransport, *, max_attempts: int = 1, **kwargs: Any
) -> JmapMailSender:
    return JmapMailSender(
        session_url=kwargs.get("session_url", _SESSION_URL),
        username=kwargs.get("username", _USERNAME),
        password=kwargs.get("password", _PASSWORD),
        from_email=kwargs.get("from_email"),
        transport=transport,
        timeout_seconds=5.0,
        max_attempts=max_attempts,
    )


def test_basic_auth_header_encodes_username_and_password() -> None:
    """Basic auth is base64(username:password)."""
    assert basic_auth_header("user@example.com", "s3cret") == "Basic dXNlckBleGFtcGxlLmNvbTpzM2NyZXQ="


def test_parse_jmap_session_extracts_api_url_and_account() -> None:
    """A valid session object yields (apiUrl, mail accountId)."""
    assert parse_jmap_session(_SESSION_BODY) == (_API_URL, "acc1")


def test_parse_jmap_session_rejects_missing_fields() -> None:
    """Missing apiUrl, primaryAccounts, or mail account is a clear error."""
    with pytest.raises(JmapMailError, match="no apiUrl"):
        parse_jmap_session({})
    with pytest.raises(JmapMailError, match="no primaryAccounts"):
        parse_jmap_session({"apiUrl": _API_URL})
    with pytest.raises(JmapMailError, match="no mail primary account"):
        parse_jmap_session({"apiUrl": _API_URL, "primaryAccounts": {}})


@pytest.mark.asyncio
async def test_send_mail_happy_path_posts_discovery_then_create_and_submit() -> None:
    """One send is session GET + discovery POST + create/submit POST with back-reference."""
    transport = FakeJmapTransport(
        [(200, _SESSION_BODY), (200, _DISCOVERY_BODY), (200, _SEND_OK_BODY)]
    )
    sender = _sender(transport)
    await sender.send_mail("user@example.com", "Subject here", "Hello body.")

    assert [call[0] for call in transport.calls] == ["GET", "POST", "POST"]
    assert transport.calls[0][1] == _SESSION_URL
    assert transport.calls[1][1] == _API_URL
    assert transport.calls[2][1] == _API_URL
    for headers in transport.headers_seen:
        assert headers["Authorization"] == basic_auth_header(_USERNAME, _PASSWORD)

    discovery = transport.calls[1][2]
    assert discovery is not None
    assert [call[0] for call in discovery["methodCalls"]] == ["Mailbox/get", "Identity/get"]

    send = transport.calls[2][2]
    assert send is not None
    assert send["using"] == [
        "urn:ietf:params:jmap:core",
        "urn:ietf:params:jmap:mail",
        "urn:ietf:params:jmap:submission",
    ]
    email_set = send["methodCalls"][0]
    assert email_set[0] == "Email/set"
    created = email_set[1]["create"]["msg1"]
    assert created["mailboxIds"] == {"mb-drafts": True}
    assert created["from"] == [{"email": _USERNAME}]
    assert created["to"] == [{"email": "user@example.com"}]
    assert created["subject"] == "Subject here"
    assert created["bodyValues"]["text"]["value"] == "Hello body."
    submission = send["methodCalls"][1]
    assert submission[0] == "EmailSubmission/set"
    assert submission[1]["create"]["sub1"]["identityId"] == "id-1"
    assert submission[1]["create"]["sub1"]["emailId"] == "#msg1"
    assert submission[1]["create"]["sub1"]["envelope"] == {
        "mailFrom": {"email": _USERNAME},
        "rcptTo": [{"email": "user@example.com"}],
    }


@pytest.mark.asyncio
async def test_send_mail_uses_configured_from_email_identity() -> None:
    """An explicit from_email selects the matching identity instead of the username."""
    discovery = {
        "methodResponses": [
            [
                "Mailbox/get",
                {"accountId": "acc1", "list": [{"id": "mb-drafts", "role": "drafts"}]},
                "m0",
            ],
            [
                "Identity/get",
                {
                    "accountId": "acc1",
                    "list": [
                        {"id": "id-1", "email": _USERNAME},
                        {"id": "id-2", "email": "noreply@example.com"},
                    ],
                },
                "i0",
            ],
        ]
    }
    transport = FakeJmapTransport([(200, _SESSION_BODY), (200, discovery), (200, _SEND_OK_BODY)])
    sender = _sender(transport, from_email="noreply@example.com")
    assert sender.from_email == "noreply@example.com"
    await sender.send_mail("user@example.com", "Hi", "Body.")
    send = transport.calls[2][2]
    assert send is not None
    assert send["methodCalls"][1][1]["create"]["sub1"]["identityId"] == "id-2"
    assert send["methodCalls"][0][1]["create"]["msg1"]["from"] == [
        {"email": "noreply@example.com"}
    ]


def test_sender_disabled_when_any_required_value_missing() -> None:
    """Unset session URL, username, or password disables sending (build returns None)."""
    assert build_jmap_mail_sender("", _USERNAME, _PASSWORD) is None
    assert build_jmap_mail_sender(_SESSION_URL, "", _PASSWORD) is None
    assert build_jmap_mail_sender(_SESSION_URL, _USERNAME, "") is None
    assert build_jmap_mail_sender(_SESSION_URL, _USERNAME, _PASSWORD) is not None


@pytest.mark.asyncio
async def test_send_mail_disabled_sender_raises_clear_error() -> None:
    """An unconfigured sender refuses to send instead of failing obscurely."""
    transport = FakeJmapTransport([])
    sender = _sender(transport, session_url="")
    assert sender.is_configured is False
    with pytest.raises(JmapMailError, match="not configured"):
        await sender.send_mail("user@example.com", "Hi", "Body.")
    assert transport.calls == []


@pytest.mark.asyncio
async def test_send_mail_bad_credentials_fail_fast_without_retry() -> None:
    """401 is a configuration error, not a transient failure: one call, no retry."""
    transport = FakeJmapTransport([(401, {"error": "unauthorized"})])
    sender = _sender(transport, max_attempts=3)
    with pytest.raises(JmapMailError, match="authentication failed"):
        await sender.send_mail("user@example.com", "Hi", "Body.")
    assert len(transport.calls) == 1


@pytest.mark.asyncio
async def test_send_mail_retries_transient_failure_then_succeeds() -> None:
    """Two 500s then a 200 still deliver the mail (retry with warning logs)."""
    transport = FakeJmapTransport(
        [
            (500, {"error": "boom"}),
            (500, {"error": "boom"}),
            (200, _SESSION_BODY),
            (200, _DISCOVERY_BODY),
            (200, _SEND_OK_BODY),
        ]
    )
    sender = _sender(transport, max_attempts=3)
    await sender.send_mail("user@example.com", "Hi", "Body.")
    get_calls = [call for call in transport.calls if call[0] == "GET"]
    assert len(get_calls) == 3


@pytest.mark.asyncio
async def test_send_mail_gives_up_after_retries_exhausted() -> None:
    """Persistent 500s surface as a clear error after the configured attempts."""
    transport = FakeJmapTransport([(500, {"error": "boom"}), (500, {"error": "boom"})])
    sender = _sender(transport, max_attempts=2)
    with pytest.raises(JmapMailError, match="failed after 2 attempts"):
        await sender.send_mail("user@example.com", "Hi", "Body.")
    assert len(transport.calls) == 2


@pytest.mark.asyncio
async def test_send_mail_submission_method_error_is_reported() -> None:
    """A JMAP method-level error (e.g. invalid mailbox) is a clear JmapMailError."""
    error_body = {
        "methodResponses": [
            ["Email/set", {"accountId": "acc1", "created": {"msg1": {"id": "em-1"}}}, "c1"],
            [
                "error",
                {"type": "invalidArguments", "description": "unknown identity"},
                "c2",
            ],
        ]
    }
    transport = FakeJmapTransport(
        [(200, _SESSION_BODY), (200, _DISCOVERY_BODY), (200, error_body)]
    )
    sender = _sender(transport)
    with pytest.raises(JmapMailError, match="invalidArguments"):
        await sender.send_mail("user@example.com", "Hi", "Body.")


@pytest.mark.asyncio
async def test_send_mail_missing_drafts_mailbox_is_reported() -> None:
    """No drafts-role mailbox on the account is a clear configuration error."""
    discovery = {
        "methodResponses": [
            ["Mailbox/get", {"accountId": "acc1", "list": [{"id": "mb-inbox", "role": "inbox"}]}, "m0"],
            ["Identity/get", {"accountId": "acc1", "list": [{"id": "id-1", "email": _USERNAME}]}, "i0"],
        ]
    }
    transport = FakeJmapTransport([(200, _SESSION_BODY), (200, discovery)])
    sender = _sender(transport)
    with pytest.raises(JmapMailError, match="no mailbox with role 'drafts'"):
        await sender.send_mail("user@example.com", "Hi", "Body.")


@pytest.mark.asyncio
async def test_send_mail_missing_identity_is_reported() -> None:
    """No identity matching the sender address is a clear configuration error."""
    discovery = {
        "methodResponses": [
            ["Mailbox/get", {"accountId": "acc1", "list": [{"id": "mb-drafts", "role": "drafts"}]}, "m0"],
            ["Identity/get", {"accountId": "acc1", "list": [{"id": "id-9", "email": "other@example.com"}]}, "i0"],
        ]
    }
    transport = FakeJmapTransport([(200, _SESSION_BODY), (200, discovery)])
    sender = _sender(transport)
    with pytest.raises(JmapMailError, match="no sending identity"):
        await sender.send_mail("user@example.com", "Hi", "Body.")


def test_jmap_module_hardcodes_no_host() -> None:
    """The shipped module must not contain a host: all endpoints come from config."""
    source = Path(__file__).resolve().parents[1].joinpath("src/wiki/jmap_mail.py").read_text()
    assert "motofans" not in source
    assert "https://" not in source
    assert "http://" not in source


@pytest.mark.asyncio
async def test_send_mail_reuses_cached_session_and_discovery() -> None:
    """Second send within TTL skips GET session + discovery POST and uses 1 POST."""
    transport = FakeJmapTransport(
        [
            (200, _SESSION_BODY),
            (200, _DISCOVERY_BODY),
            (200, _SEND_OK_BODY),
            (200, _SEND_OK_BODY),
        ]
    )
    sender = _sender(transport)
    await sender.send_mail("user1@example.com", "Sub 1", "Body 1.")
    await sender.send_mail("user2@example.com", "Sub 2", "Body 2.")
    assert [call[0] for call in transport.calls] == ["GET", "POST", "POST", "POST"]


@pytest.mark.asyncio
async def test_send_mail_invalidates_stale_cache_on_error_and_retries() -> None:
    """When a cached send fails, cache is invalidated and discovery runs fresh once."""
    transport = FakeJmapTransport(
        [
            (200, _SESSION_BODY),
            (200, _DISCOVERY_BODY),
            (200, _SEND_OK_BODY),
            (404, {}),
            (200, _SESSION_BODY),
            (200, _DISCOVERY_BODY),
            (200, _SEND_OK_BODY),
        ]
    )
    sender = _sender(transport)
    await sender.send_mail("user1@example.com", "Sub 1", "Body 1.")
    await sender.send_mail("user2@example.com", "Sub 2", "Body 2.")
    assert [call[0] for call in transport.calls] == [
        "GET",
        "POST",
        "POST",
        "POST",
        "GET",
        "POST",
        "POST",
    ]
