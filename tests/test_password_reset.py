"""End-to-end tests for JMAP-backed password reset and registration verification.

Covers the anti-enumeration rule: password-reset requests and registrations
return the identical response body and status whether or not the email is
registered, and the reset/verification emails carry only English copy.
"""

from __future__ import annotations

import re
import sys
import types
from typing import Any

import httpx
import pytest

_TOKEN_SECRET = "test-email-token-secret-at-least-32-chars"
_RESET_MESSAGE = "If the email address is correct, you will receive a password reset email."
_VERIFY_MESSAGE = "If the email address is correct, you will receive a verification email."


def _install_workers_stub() -> None:
    if "workers" in sys.modules:
        return
    stub = types.ModuleType("workers")

    class _WorkerEntrypoint:
        env: Any = None

    class _Asgi:
        @staticmethod
        async def fetch(app: Any, request: Any, env: Any) -> Any:
            return None

    stub.WorkerEntrypoint = _WorkerEntrypoint  # type: ignore[attr-defined]
    stub.asgi = _Asgi  # type: ignore[attr-defined]
    sys.modules["workers"] = stub


_install_workers_stub()

from entry import build_asgi_app  # noqa: E402
from wiki.auth import ChainIdentityAdapter, LocalTokenIdentityAdapter  # noqa: E402
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.email_tokens import TOKEN_PURPOSE_RESET, TOKEN_PURPOSE_VERIFY, issue_email_token  # noqa: E402
from wiki.password_breach import PasswordBreachChecker  # noqa: E402
from wiki.review import HttpxJsonPoster, OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
)


class FakeMailer:
    """Records sent mail; stands in for JmapMailSender (same send_mail shape)."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send_mail(self, to: str, subject: str, text_body: str) -> None:
        self.sent.append((to, subject, text_body))


class _FailingGetter:
    """A text getter that always fails, forcing the bundled-list fallback."""

    async def get_text(self, url: str) -> str:
        raise RuntimeError("connection refused")


def _make_app(
    mailer: Any = None,
    breach_checker: Any = None,
) -> tuple[Any, SqliteWikiStorage, SqliteUserStore, FakeMailer | None]:
    storage = SqliteWikiStorage.in_memory()
    email_store = SqliteEmailAssetStore(storage.connection)
    query_store = SqliteQueryStore(storage.connection)
    user_store = SqliteUserStore(storage.connection)
    reviewer = OpenAiContentReviewer("", "", "", HttpxJsonPoster(), 1, 5.0)
    adapters: list[Any] = [LocalTokenIdentityAdapter(user_store=user_store)]
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter(adapters),
        storage=storage,
        email_store=email_store,
        query_store=query_store,
        blobs=MemoryBlobStore(),
        reviewer=reviewer,
        trusted_ip_headers=("CF-Connecting-IP",),
        user_store=user_store,
        breach_checker=breach_checker,
        mailer=mailer,
        email_token_secret=_TOKEN_SECRET,
    )
    return app, storage, user_store, mailer


def _token_from_body(body: str) -> str:
    match = re.search(r"token=([A-Za-z0-9_.\-]+)", body)
    assert match is not None, body
    return match.group(1)


async def _register(client: httpx.AsyncClient, email: str) -> None:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!"},
    )
    assert resp.status_code == 200, resp.text


async def _register_and_verify(
    client: httpx.AsyncClient, user_store: Any, email: str
) -> None:
    await _register(client, email)
    rec = await user_store.get_user_by_email(email)
    assert rec is not None
    await user_store.mark_email_verified(rec.user_id)


@pytest.mark.asyncio
async def test_reset_request_returns_identical_response_for_known_and_unknown_email() -> None:
    """Reset requests never reveal whether the email is registered."""
    mailer = FakeMailer()
    app, _storage, user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register_and_verify(client, user_store, "alice@example.com")
            mailer.sent.clear()

            known = await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "alice@example.com"},
            )
            unknown = await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "ghost@example.com"},
            )
            assert known.status_code == 200
            assert unknown.status_code == 200
            assert known.json() == unknown.json()
            assert known.json()["message"] == _RESET_MESSAGE

            # Only the registered address gets mail, with a link to the form page.
            assert len(mailer.sent) == 1
            to, _subject, body = mailer.sent[0]
            assert to == "alice@example.com"
            assert "/api/v1/auth/password-reset/form?token=" in body


@pytest.mark.asyncio
async def test_register_returns_identical_response_for_new_and_existing_email() -> None:
    """Registration never reveals whether the email was already registered."""
    mailer = FakeMailer()
    app, _storage, user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            first = await client.post(
                "/api/v1/auth/register",
                json={"email": "bob@example.com", "password": "Password123!"},
            )
            second = await client.post(
                "/api/v1/auth/register",
                json={"email": "bob@example.com", "password": "Password123!"},
            )
            assert first.status_code == 200
            assert second.status_code == 200
            assert first.json() == second.json()
            assert first.json()["message"] == _VERIFY_MESSAGE

            # The account exists exactly once; unverified duplicate registration
            # re-sends a verification link, whereas a verified account gets a reset link.
            rec = await user_store.get_user_by_email("bob@example.com")
            assert rec is not None
            assert len(mailer.sent) == 2
            assert "verify-email?token=" in mailer.sent[0][2]
            assert "verify-email?token=" in mailer.sent[1][2]

            await user_store.mark_email_verified(rec.user_id)
            third = await client.post(
                "/api/v1/auth/register",
                json={"email": "bob@example.com", "password": "Password123!"},
            )
            assert third.status_code == 200
            assert third.json() == first.json()
            assert len(mailer.sent) == 3
            assert "password-reset/form?token=" in mailer.sent[2][2]


@pytest.mark.asyncio
async def test_reset_confirm_updates_password_and_kills_old_token() -> None:
    """A reset token works once; changing the password kills it via the hash marker."""
    mailer = FakeMailer()
    app, _storage, user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register_and_verify(client, user_store, "alice@example.com")
            mailer.sent.clear()
            await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "alice@example.com"},
            )
            token = _token_from_body(mailer.sent[0][2])

            done = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": token, "new_password": "NewPassword123!"},
            )
            assert done.status_code == 200, done.text
            # Note: to_dict() flattens the serialized user into the body, so
            # "status" is the account status ("active"); the outcome is the message.
            assert done.json()["ok"] is True
            assert done.json()["message"] == "Local password updated."

            old_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "alice@example.com", "password": "Password123!"},
            )
            assert old_login.status_code == 401
            new_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "alice@example.com", "password": "NewPassword123!"},
            )
            assert new_login.status_code == 200

            # The same token is dead now: the password hash it was bound to changed.
            reuse = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": token, "new_password": "AnotherPassword123!"},
            )
            assert reuse.status_code == 401


@pytest.mark.asyncio
async def test_reset_confirm_rejects_expired_and_wrong_purpose_tokens() -> None:
    """Expired tokens and verification-purpose tokens cannot reset a password."""
    mailer = FakeMailer()
    app, _storage, user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register(client, "alice@example.com")
            rec = await user_store.get_user_by_email("alice@example.com")
            assert rec is not None

            expired = issue_email_token(
                _TOKEN_SECRET, rec.email, TOKEN_PURPOSE_RESET, rec.password_hash, ttl_hours=-1
            )
            resp = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": expired, "new_password": "NewPassword123!"},
            )
            assert resp.status_code == 401
            assert "expired" in resp.json()["message"]

            wrong_purpose = issue_email_token(
                _TOKEN_SECRET, rec.email, TOKEN_PURPOSE_VERIFY, rec.password_hash
            )
            resp = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": wrong_purpose, "new_password": "NewPassword123!"},
            )
            assert resp.status_code == 401
            assert "invalid" in resp.json()["message"]


@pytest.mark.asyncio
async def test_reset_confirm_rejects_weak_and_breached_passwords() -> None:
    """Reset applies the same length + breach checks as registration."""
    mailer = FakeMailer()
    checker = PasswordBreachChecker(_FailingGetter())
    app, _storage, user_store, _ = _make_app(mailer=mailer, breach_checker=checker)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register_and_verify(client, user_store, "alice@example.com")
            mailer.sent.clear()
            await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "alice@example.com"},
            )
            token = _token_from_body(mailer.sent[0][2])

            weak = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": token, "new_password": "short"},
            )
            assert weak.status_code == 422
            assert "between 12 and 256" in weak.json()["message"]

            breached = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": token, "new_password": "unbelievable"},
            )
            assert breached.status_code == 422
            assert "data breach" in breached.json()["message"]


@pytest.mark.asyncio
async def test_verify_email_marks_verified_and_renders_pages() -> None:
    """Opening the verification link marks the email verified and renders a plain page."""
    mailer = FakeMailer()
    app, _storage, user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register(client, "carol@example.com")
            assert len(mailer.sent) == 1
            token = _token_from_body(mailer.sent[0][2])

            page = await client.get(f"/api/v1/auth/verify-email?token={token}")
            assert page.status_code == 200
            assert "Your email is verified." in page.text
            assert "Back to memit" in page.text
            rec = await user_store.get_user_by_email("carol@example.com")
            assert rec is not None and rec.email_verified is True

            # Re-opening the same link still renders the verified page.
            again = await client.get(f"/api/v1/auth/verify-email?token={token}")
            assert again.status_code == 200
            assert "Your email is verified." in again.text
            assert '<path d="M2.75 8.5 L6.25 12 L13.25 4.5"/>' in again.text  # check
            assert "✓" not in again.text and "✗" not in again.text

            bad = await client.get("/api/v1/auth/verify-email?token=not-a-token")
            assert bad.status_code == 401
            assert "This link did not work." in bad.text
            assert '<line x1="3.75" y1="3.75" x2="12.25" y2="12.25"/>' in bad.text  # close
            assert "✓" not in bad.text and "✗" not in bad.text


@pytest.mark.asyncio
async def test_reset_form_page_is_bilingual_single_language() -> None:
    """The reset form shows one language at a time, with the landing-page detector + toggle."""
    mailer = FakeMailer()
    app, _storage, _user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            page = await client.get("/api/v1/auth/password-reset/form?token=test-token")
            assert page.status_code == 200
            body = page.text
            assert 'class="icon-btn" id="langToggle"' in body
            assert 'aria-label="Switch language" title="Switch language"' in body
            # Language toggle uses the IconMCP globe icon (16-unit grid).
            assert 'viewBox="0 0 16 16"' in body
            assert '<ellipse cx="8" cy="8" rx="2.5" ry="6"/>' in body
            assert '<path d="M8 4.25 C8.225 5.713 8.787 6.275 10.25 6.5' in body  # ai-knowledge brand
            assert '<link rel="icon" href="data:image/svg+xml,' in body
            assert ">m</span>" not in body
            assert ">中文</button>" not in body
            assert 'localStorage.getItem("memit-lang")' in body
            assert "Asia/Singapore" in body
            assert "Reset your memit password" in body
            assert "重置 memit 密码" in body
            assert "New password / 新密码" not in body
            assert 'data-i18n="pw_label"' in body
            assert 'value="test-token"' in body

            missing = await client.get("/api/v1/auth/password-reset/form")
            assert missing.status_code == 200
            assert "This link is incomplete." in missing.text


@pytest.mark.asyncio
async def test_reset_request_stays_generic_without_mailer() -> None:
    """With outbound mail unconfigured, reset requests still answer identically."""
    app, _storage, _user_store, _ = _make_app(mailer=None)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register(client, "alice@example.com")
            known = await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "alice@example.com"},
            )
            unknown = await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "ghost@example.com"},
            )
            assert known.status_code == 200
            assert known.json() == unknown.json()
            assert known.json()["message"] == _RESET_MESSAGE


@pytest.mark.asyncio
async def test_unverified_user_cannot_reset_or_change_password() -> None:
    """Unverified users cannot request/confirm password resets or change password."""
    mailer = FakeMailer()
    app, _storage, user_store, _ = _make_app(mailer=mailer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await _register(client, "bob@example.com")
            assert len(mailer.sent) == 1
            verify_token = _token_from_body(mailer.sent[0][2])
            mailer.sent.clear()

            # Reset request returns generic 200 but sends no reset email.
            reset_req = await client.post(
                "/api/v1/auth/password-reset/request",
                json={"email": "bob@example.com"},
            )
            assert reset_req.status_code == 200
            assert reset_req.json()["message"] == _RESET_MESSAGE
            assert mailer.sent == []

            # Even with a valid signed reset token, confirm is rejected (403).
            rec = await user_store.get_user_by_email("bob@example.com")
            assert rec is not None and rec.email_verified is False
            reset_tok = issue_email_token(
                _TOKEN_SECRET, rec.email, TOKEN_PURPOSE_RESET, rec.password_hash
            )
            confirm = await client.post(
                "/api/v1/auth/password-reset/confirm",
                json={"token": reset_tok, "new_password": "NewPassword123!"},
            )
            assert confirm.status_code == 403
            assert "Email verification is required" in confirm.json()["message"]

            # Logged-in unverified user cannot change password.
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "bob@example.com", "password": "Password123!"},
            )
            assert login.status_code == 200
            sess = login.json()["access_token"]
            chg = await client.post(
                "/api/v1/users/me/password",
                headers={"Authorization": f"Bearer {sess}"},
                json={"current_password": "Password123!", "new_password": "NewPassword123!"},
            )
            assert chg.status_code == 403
            assert "Email verification is required" in chg.json()["message"]

            # Duplicate registration for unverified user sends verification link, not reset.
            await _register(client, "bob@example.com")
            assert len(mailer.sent) == 1
            assert "/api/v1/auth/verify-email?token=" in mailer.sent[0][2]
            resent_verify_token = _token_from_body(mailer.sent[0][2])

            # The re-sent verification link also works (carries pwd marker) and sets security headers.
            verified = await client.get(f"/api/v1/auth/verify-email?token={resent_verify_token}")
            assert verified.status_code == 200
            assert verified.headers["x-frame-options"] == "DENY"
            assert verified.headers["referrer-policy"] == "no-referrer"
            assert verified.headers["cache-control"] == "no-store"
            assert verified.headers["x-content-type-options"] == "nosniff"
            _ = verify_token

            chg_ok = await client.post(
                "/api/v1/users/me/password",
                headers={"Authorization": f"Bearer {sess}"},
                json={"current_password": "Password123!", "new_password": "NewPassword123!"},
            )
            assert chg_ok.status_code == 200
