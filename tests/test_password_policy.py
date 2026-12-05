"""Tests for the configurable minimum password length (PASSWORD_MIN_LENGTH).

The minimum is configurable through the PASSWORD_MIN_LENGTH Worker variable,
accepts only 12-128, and defaults to 12. Existing passwords are unaffected:
login verifies the stored hash and never re-checks the length rule.
"""

from __future__ import annotations

import base64
import hashlib
import os
import sys
import types
from typing import Any

import httpx
import pytest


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
from tests.test_submission_pipeline import (  # noqa: E402
    ScriptedHttpPoster,
    _approved_openai_body,
)
from wiki.auth import ChainIdentityAdapter, LocalTokenIdentityAdapter  # noqa: E402
from wiki.auth.users import (  # noqa: E402
    DEFAULT_MIN_PASSWORD_LENGTH,
    hash_password,
    resolve_min_password_length,
    validate_password_strength,
    verify_password,
)
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.password_breach import (  # noqa: E402
    PasswordBreachChecker,
    check_hibp_breached,
    check_password_not_breached,
    is_common_password,
    sha1_prefix_suffix,
)
from wiki.review import OpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
    UserRecord,
)


def test_resolve_min_password_length_accepts_only_12_to_128() -> None:
    """Valid 12-128 values pass through; anything else falls back to 12."""
    assert resolve_min_password_length(12) == 12
    assert resolve_min_password_length(15) == 15
    assert resolve_min_password_length(64) == 64
    assert resolve_min_password_length(128) == 128
    assert resolve_min_password_length("20") == 20
    assert resolve_min_password_length(" 15 ") == 15
    assert resolve_min_password_length(None) == 12
    assert resolve_min_password_length("") == 12
    assert resolve_min_password_length("abc") == 12
    assert resolve_min_password_length(8) == 12
    assert resolve_min_password_length(11) == 12
    assert resolve_min_password_length(129) == 12
    assert resolve_min_password_length(200) == 12
    assert resolve_min_password_length(0) == 12
    assert resolve_min_password_length(-1) == 12
    assert resolve_min_password_length(12.5) == 12
    assert DEFAULT_MIN_PASSWORD_LENGTH == 12


def test_validate_password_strength_boundaries() -> None:
    """Default minimum is 12; a configured minimum is honored; out-of-range is normalized."""
    with pytest.raises(ValueError, match="between 12 and 256"):
        validate_password_strength("a" * 11)
    validate_password_strength("a" * 12)
    validate_password_strength("a" * 256)
    with pytest.raises(ValueError, match="between 12 and 256"):
        validate_password_strength("a" * 257)
    with pytest.raises(ValueError, match="between 20 and 256"):
        validate_password_strength("a" * 19, 20)
    validate_password_strength("a" * 20, 20)
    with pytest.raises(ValueError, match="between 12 and 256"):
        validate_password_strength("a" * 11, 8)
    with pytest.raises(ValueError, match="between 12 and 256"):
        validate_password_strength("a" * 11, 200)


def test_existing_short_password_still_verifies_but_new_ones_must_comply() -> None:
    """Login never re-checks length; hashing a new short password is refused."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", b"short1", salt, 50_000)
    stored = (
        f"pbkdf2_sha256$50000$"
        f"{base64.urlsafe_b64encode(salt).decode('ascii')}$"
        f"{base64.urlsafe_b64encode(digest).decode('ascii')}"
    )
    assert verify_password("short1", stored) is True
    assert verify_password("wrong", stored) is False
    with pytest.raises(ValueError, match="between 12 and 256"):
        hash_password("short1")


def _make_app(
    *,
    min_password_length: int = DEFAULT_MIN_PASSWORD_LENGTH,
    breach_checker: PasswordBreachChecker | None = None,
) -> Any:
    """Build the ASGI app with a user store and a configurable password minimum."""
    storage = SqliteWikiStorage.in_memory()
    user_store = SqliteUserStore(storage.connection)
    reviewer = OpenAiContentReviewer(
        base_url="https://llm.example.com/v1",
        model="free-power",
        api_key="test-key",
        poster=ScriptedHttpPoster([_approved_openai_body("Approved for tests.")]),
        max_retries=1,
        timeout_seconds=10.0,
    )
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([LocalTokenIdentityAdapter(user_store)]),
        storage=storage,
        email_store=SqliteEmailAssetStore(storage.connection),
        query_store=SqliteQueryStore(storage.connection),
        blobs=MemoryBlobStore(),
        reviewer=reviewer,
        trusted_ip_headers=("CF-Connecting-IP",),
        user_store=user_store,
        min_password_length=min_password_length,
        breach_checker=breach_checker,
    )
    return app, storage, user_store


@pytest.mark.asyncio
async def test_register_enforces_configured_minimum_and_login_ignores_it() -> None:
    """App with min 20 rejects a 12-char registration; an existing short password still logs in."""
    app, storage, user_store = _make_app(min_password_length=20)
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", b"short1", salt, 50_000)
    short = UserRecord(
        user_id="user-short-1",
        email="short@motofans.club",
        display_name="Short",
        password_hash=(
            f"pbkdf2_sha256$50000$"
            f"{base64.urlsafe_b64encode(salt).decode('ascii')}$"
            f"{base64.urlsafe_b64encode(digest).decode('ascii')}"
        ),
        roles=frozenset({"user"}),
        status="active",
        created_at="2026-12-05T10:00:00Z",
        updated_at="2026-12-05T10:00:00Z",
    )
    await user_store.create_user(short)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # A 12-char password is below the configured 20 minimum.
            rej = await client.post(
                "/api/v1/auth/register",
                json={"email": "new@motofans.club", "password": "Password123!"},
            )
            assert rej.status_code == 422
            assert "between 20 and 256" in rej.text
            # A 20-char password passes.
            ok = await client.post(
                "/api/v1/auth/register",
                json={"email": "new@motofans.club", "password": "Password123!Password12"},
            )
            assert ok.status_code == 200, ok.text
            # The pre-existing 6-char password still logs in.
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "short@motofans.club", "password": "short1"},
            )
            assert login.status_code == 200, login.text


@pytest.mark.asyncio
async def test_register_default_minimum_is_12() -> None:
    """With no PASSWORD_MIN_LENGTH configured, 12 is accepted and 11 is rejected."""
    app, storage, user_store = _make_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            rej = await client.post(
                "/api/v1/auth/register",
                json={"email": "a@motofans.club", "password": "Password123"},
            )
            assert rej.status_code == 422
            assert "between 12 and 256" in rej.text
            ok = await client.post(
                "/api/v1/auth/register",
                json={"email": "a@motofans.club", "password": "Password123!"},
            )
            assert ok.status_code == 200, ok.text


class _FakeGetter:
    """A fake HIBP getter returning a canned body, or raising to simulate downtime."""

    def __init__(
        self,
        body: str | None = None,
        status: int = 200,
        exc: Exception | None = None,
    ) -> None:
        self._body = body
        self._status = status
        self._exc = exc

    async def get_text(self, url: str, timeout_seconds: float) -> tuple[int, str]:
        if self._exc is not None:
            raise self._exc
        return self._status, self._body or ""


def _hibp_body_for(password: str, count: int = 1234) -> str:
    """Build a fake HIBP range body that reports the given password as breached."""
    _, suffix = sha1_prefix_suffix(password)
    return f"{suffix}:{count}\n"


def test_is_common_password_uses_bundled_list() -> None:
    """The bundled list holds the most common passwords and rejects unknown ones."""
    assert is_common_password("password") is True
    assert is_common_password("123456") is True
    assert is_common_password("unbelievable") is True
    assert is_common_password("a-very-unlikely-password-xyz") is False


def test_sha1_prefix_suffix_matches_known_hash() -> None:
    """SHA-1('password') splits into the well-known 5BAA6 prefix and suffix."""
    prefix, suffix = sha1_prefix_suffix("password")
    assert prefix == "5BAA6"
    assert suffix == "1E4C9B93F3F0682250B6CF8331B7EE68FD8"


@pytest.mark.asyncio
async def test_check_hibp_breached_reads_range_body() -> None:
    """A suffix present in the range body means breached; absent means clean."""
    assert await check_hibp_breached("Password123!", _FakeGetter(_hibp_body_for("Password123!"))) is True
    assert await check_hibp_breached("Password123!", _FakeGetter("AABBCCDD0011223344556677889900AABBCCDD:1\n")) is False
    with pytest.raises(RuntimeError, match="HTTP 503"):
        await check_hibp_breached("Password123!", _FakeGetter(status=503))


@pytest.mark.asyncio
async def test_breach_checker_prefers_hibp_and_falls_back_to_local_list() -> None:
    """HIBP is primary; when it fails, the bundled list decides."""
    hibp_says_breached = PasswordBreachChecker(_FakeGetter(_hibp_body_for("Password123!")))
    assert await hibp_says_breached.is_breached("Password123!") is True
    hibp_says_clean = PasswordBreachChecker(_FakeGetter("AABBCCDD0011223344556677889900AABBCCDD:1\n"))
    assert await hibp_says_clean.is_breached("Password123!") is False
    hibp_down = PasswordBreachChecker(_FakeGetter(exc=RuntimeError("connection refused")))
    assert await hibp_down.is_breached("password") is True
    assert await hibp_down.is_breached("a-very-unlikely-password-xyz") is False


@pytest.mark.asyncio
async def test_check_password_not_breached_raises_only_when_breached() -> None:
    """The ValueError helper raises for breached passwords and is a no-op otherwise."""
    checker = PasswordBreachChecker(_FakeGetter(_hibp_body_for("Password123!")))
    with pytest.raises(ValueError, match="data breach"):
        await check_password_not_breached("Password123!", checker)
    clean = PasswordBreachChecker(_FakeGetter("AABBCCDD0011223344556677889900AABBCCDD:1\n"))
    await check_password_not_breached("Password123!", clean)
    await check_password_not_breached("Password123!", None)


@pytest.mark.asyncio
async def test_register_rejects_breached_password_via_hibp() -> None:
    """A password HIBP reports as breached is rejected at registration."""
    checker = PasswordBreachChecker(_FakeGetter(_hibp_body_for("Password123!")))
    app, storage, user_store = _make_app(breach_checker=checker)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            rej = await client.post(
                "/api/v1/auth/register",
                json={"email": "b@motofans.club", "password": "Password123!"},
            )
            assert rej.status_code == 422
            assert "data breach" in rej.text
            ok = await client.post(
                "/api/v1/auth/register",
                json={"email": "b@motofans.club", "password": "Xk9!mQ2$vL8#pR4"},
            )
            assert ok.status_code == 200, ok.text


@pytest.mark.asyncio
async def test_register_falls_back_to_local_list_when_hibp_is_down() -> None:
    """When HIBP is unreachable, the bundled list still blocks common passwords."""
    checker = PasswordBreachChecker(_FakeGetter(exc=RuntimeError("connection refused")))
    app, storage, user_store = _make_app(breach_checker=checker)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            rej = await client.post(
                "/api/v1/auth/register",
                json={"email": "c@motofans.club", "password": "unbelievable"},
            )
            assert rej.status_code == 422
            assert "data breach" in rej.text
            ok = await client.post(
                "/api/v1/auth/register",
                json={"email": "c@motofans.club", "password": "Xk9!mQ2$vL8#pR4"},
            )
            assert ok.status_code == 200, ok.text
