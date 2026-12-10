"""Tests for /admin setup wizard, schema bootstrap fallback, and runtime settings.

# [PLANS]: 8. Support runtime site settings managed through the /admin setup wizard.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The LLM endpoint and model are configurable through an OpenAI-compatible interface.
"""

from __future__ import annotations

import sqlite3
import sys
import types
from collections.abc import Mapping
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
from wiki.auth import ChainIdentityAdapter, LocalTokenIdentityAdapter  # noqa: E402
from wiki.blobs import MemoryBlobStore  # noqa: E402
from wiki.review import DynamicOpenAiContentReviewer  # noqa: E402
from wiki.storage import (  # noqa: E402
    SqliteEmailAssetStore,
    SqliteQueryStore,
    SqliteUserStore,
    SqliteWikiStorage,
)
from wiki.storage.settings_store import (  # noqa: E402
    EnvConfigDefaults,
    RuntimeConfigHolder,
    SqliteSettingsStore,
    resolve_runtime_config,
)


class _StubPoster:
    def __init__(self, reply: str = "OK") -> None:
        self.calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        self._reply = reply

    async def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout_seconds: float,
    ) -> tuple[int, dict[str, Any]]:
        self.calls.append((url, dict(headers), dict(payload)))
        return 200, {"choices": [{"message": {"content": self._reply}}]}


def test_settings_precedence_db_beats_env_and_secret() -> None:
    env_defaults = EnvConfigDefaults(
        llm_base_url="https://api.openai.com/v1",
        llm_model="gpt-4o-mini",
        llm_api_key="sk-secret-env-1234",
        allow_self_registration=True,
        email_allowed_senders=(),
        public_base_url="",
        bootstrap_admin_emails=("env-owner@example.com",),
    )
    db_settings = {
        "llm_base_url": "https://api.deepseek.com/v1",
        "llm_model": "deepseek-chat",
        "llm_api_key": "sk-db-9999",
        "allow_self_registration": "false",
        "email_allowed_senders": "@motofans.club, admin@example.com",
        "public_base_url": "https://wiki.example.com/",
        # Legacy/web-saved bootstrap admins must never override the operator.
        "bootstrap_admin_emails": "attacker@example.com",
    }
    resolved = resolve_runtime_config(env_defaults, db_settings)
    assert resolved.llm_api_key == "sk-db-9999"
    assert resolved.llm_api_key_source == "database"
    assert resolved.llm_base_url == "https://api.deepseek.com/v1"
    assert resolved.llm_model == "deepseek-chat"
    assert resolved.allow_self_registration is False
    assert resolved.email_allowed_senders == ("@motofans.club", "admin@example.com")
    assert resolved.public_base_url == "https://wiki.example.com"
    assert resolved.bootstrap_admin_emails == ("env-owner@example.com",)


def test_settings_precedence_falls_back_to_secret_when_db_empty() -> None:
    env_defaults = EnvConfigDefaults(
        llm_base_url="",
        llm_model="",
        llm_api_key="sk-secret-only-5678",
        allow_self_registration=True,
        email_allowed_senders=(),
        public_base_url="",
    )
    resolved = resolve_runtime_config(env_defaults, {})
    assert resolved.llm_api_key == "sk-secret-only-5678"
    assert resolved.llm_api_key_source == "secret"


@pytest.mark.asyncio
async def test_admin_setup_wizard_bootstrap_lock_and_live_settings() -> None:
    # Start with a completely empty SQLite DB (no migrations pre-run) to test bootstrap fallback.
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    storage = SqliteWikiStorage(conn)
    email_store = SqliteEmailAssetStore(conn)
    query_store = SqliteQueryStore(conn)
    user_store = SqliteUserStore(conn)
    settings_store = SqliteSettingsStore(conn)

    env_defaults = EnvConfigDefaults(
        llm_base_url="",
        llm_model="",
        llm_api_key="",
        allow_self_registration=True,
        email_allowed_senders=(),
        public_base_url="",
        bootstrap_admin_emails=("env-owner@example.com",),
    )
    holder = RuntimeConfigHolder(env_defaults, settings_store)
    poster = _StubPoster()

    async def _resolve_llm() -> tuple[str, str, str]:
        cfg = await holder.get()
        return cfg.llm_base_url, cfg.llm_model, cfg.llm_api_key

    reviewer = DynamicOpenAiContentReviewer(
        config_provider=_resolve_llm,
        poster=poster,
        max_retries=1,
        timeout_seconds=5.0,
    )
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([LocalTokenIdentityAdapter(user_store)]),
        storage=storage,
        email_store=email_store,
        query_store=query_store,
        blobs=MemoryBlobStore(),
        reviewer=reviewer,
        trusted_ip_headers=(),
        user_store=user_store,
        runtime_config_holder=holder,
        llm_test_poster=poster,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://memit.test") as client:
        page_en = await client.get("/admin?lang=en")
        assert page_en.status_code == 200
        assert "Memit Admin" in page_en.text
        # First-user guidance: no email verification needed, and the lock
        # warning states why (so nobody else can take over the instance).
        assert "No email verification needed" in page_en.text
        assert "take over this instance" in page_en.text

        # ?lang=en above saved the choice in a cookie; clear it so the
        # browser-language fallback is what decides here.
        client.cookies.clear()
        page_zh = await client.get("/admin", headers={"Accept-Language": "zh-CN,zh;q=0.9"})
        assert page_zh.status_code == 200
        assert "Memit 管理" in page_zh.text
        assert "不用验证邮箱" in page_zh.text
        assert "防止别人抢注" in page_zh.text
        # Filler copy stays out: no subtitle or descriptions restating headings.
        for filler in (
            "在浏览器里完成 memit 的初始化，不用改配置文件。",
            "当前实例已完成初始化，请使用管理员账号登录后修改配置。",
            "谁能注册，哪些发件人能把内容发进来。",
            "密码规则和传输安全。",
        ):
            assert filler not in page_zh.text
        for filler in (
            "Set up this Memit instance in the browser, no config files to edit.",
            "This instance is already initialized.",
            "Who can register, and which senders can mail content in.",
            "Password rules and transport.",
        ):
            assert filler not in page_en.text

        # Redesign: no numbered steps, finer sections, optional markers.
        for numbered in ("1. 管理员账号", "2. 审核模型", "3. 站点与权限", "4. 接入 AI"):
            assert numbered not in page_zh.text
        for numbered in ("1. Admin Account", "2. LLM Reviewer", "3. Site & Access", "4. Connect AI"):
            assert numbered not in page_en.text
        assert "data-step" not in page_zh.text
        assert "Save & Continue" not in page_en.text
        for section in ("审核模型", "注册与访问", "邮件发信", "密码与安全", "登录（OIDC）", "接入 AI"):
            assert section in page_zh.text
        for section in (
            "LLM Reviewer",
            "Registration & Access",
            "Outbound Email",
            "Password & Security",
            "Sign-in (OIDC)",
            "Connect AI",
        ):
            assert section in page_en.text
        # Optional fields are marked on the label, not only in the placeholder.
        assert page_zh.text.count("可选") >= 10
        assert page_en.text.count("Optional") >= 10
        # Required-for-function secrets are not optional: blank only keeps
        # the current value, which the placeholder/status already say.
        for label in ("JMAP 密码", "API Key", "邮件链接签名密钥"):
            assert f"{label}</label><span class=\"opt\">" not in page_zh.text
        for label in ("JMAP Password", "API Key", "Email Token Signing Secret"):
            assert f"{label}</label><span class=\"opt\">" not in page_en.text
        # The whole OIDC block is optional as a feature and says so.
        assert "整个留空" in page_zh.text
        assert "leave this whole section alone" in page_en.text
        # Section descriptions are separate lines under the heading,
        # above the first field, not squeezed inside the form.
        assert '<p class="sec-desc">只有用身份提供方登录时才需要，不用就可以整个留空。</p>' in page_zh.text
        assert page_zh.text.index("登录（OIDC）") < page_zh.text.index("只有用身份提供方登录时才需要")
        assert page_zh.text.index("只有用身份提供方登录时才需要") < page_zh.text.index('id="oidcIssuer"')
        assert page_zh.text.index("用来发验证邮件和密码重置邮件。") < page_zh.text.index('id="jmapUrl"')
        assert ".sec-head{display:flex;gap:16px;align-items:center" in page_zh.text
        assert ".sec-desc{margin:0 0 24px" in page_zh.text
        # Sidebar is omitted on both desktop and mobile.
        assert 'id="sideNav"' not in page_zh.text
        assert "nav.side" not in page_zh.text
        assert 'id="btnSignOut" class="icon-btn hidden"' in page_zh.text
        assert "!(state.isAdmin && getToken())" in page_zh.text
        # Secret status is a plain sentence, not a cryptic badge pill.
        assert "当前使用 Cloudflare Secret 中配置的，可填写覆盖" in page_zh.text
        assert "当前使用这里保存的，可填写新的覆盖。" in page_zh.text
        assert "Currently using the Cloudflare Secret value. Fill in to override." in page_en.text
        assert "Currently using the value saved here." in page_en.text
        # Status sentence sits between the label and its input, not below it.
        for status_id, input_id in (
            ("keyStatus", "llmApiKey"),
            ("jmapPassStatus", "jmapPass"),
            ("emailSecretStatus", "emailTokenSecret"),
        ):
            assert page_zh.text.index(f'id="{status_id}"') < page_zh.text.index(
                f'id="{input_id}"'
            )
        assert ".status-note{margin:0 0 8px}" in page_zh.text
        assert 'class="badge' not in page_zh.text
        assert "已通过 Cloudflare Secret 配置（D1 未覆盖时生效）" not in page_zh.text
        assert "接口地址 (LLM_BASE_URL)" not in page_zh.text
        # One name per field: human labels only, no env-var helper text.
        for env_name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "MEMIT_EMAIL_TOKEN_SECRET"):
            assert env_name not in page_zh.text
            assert env_name not in page_en.text
        assert "邮件链接签名密钥" in page_zh.text
        assert "Email Token Signing Secret" in page_en.text
        assert "--accent:#2f4bd7" in page_zh.text
        # Force HTTPS: description restored; turning it off needs typed confirmation.
        assert "用 http 访问时自动跳到 https。" in page_zh.text
        assert "Send http visits to https." in page_en.text
        assert 'id="confirmModal"' in page_zh.text
        assert "关闭强制 HTTPS 重定向？" in page_zh.text
        assert "关闭后，用 http 访问时不会再自动跳到 https。" in page_zh.text
        assert "打开自助注册？" in page_zh.text
        assert "打开后，任何人都能在这个实例上注册账号。个人私有实例一般应该关着。" in page_zh.text
        assert "输入“确认”后继续。" in page_zh.text
        assert '"confirm_word": "确认"' in page_zh.text
        assert 'guardToggle("forceHttps", false' in page_zh.text
        assert 'guardToggle("allowReg", true' in page_zh.text
        assert 'placeholder="确认"' in page_zh.text
        assert "Turn off Force HTTPS Redirect?" in page_en.text
        assert "HTTP visits will no longer be redirected to HTTPS." in page_en.text
        assert "Turn on self-registration?" in page_en.text
        assert "Anyone will be able to register an account on this instance." in page_en.text
        assert "Type yes to confirm." in page_en.text
        assert '"confirm_word": "yes"' in page_en.text
        assert 'placeholder="yes"' in page_en.text
        assert 'id="btnConfirmAction" class="btn" type="submit" disabled' in page_en.text
        assert "confirmInput.value !== T.confirm_word" in page_en.text
        assert "toggle.checked = !guardedValue" in page_en.text
        # Header actions are icon buttons with accessible names, not text buttons.
        assert 'aria-label="返回首页" title="返回首页"' in page_zh.text
        assert 'aria-label="切换语言" title="切换语言"' in page_zh.text
        assert 'aria-label="退出登录" title="退出登录"' in page_zh.text
        assert 'aria-label="Back to Home" title="Back to Home"' in page_en.text
        assert 'aria-label="Switch language" title="Switch language"' in page_en.text
        assert 'aria-label="Sign Out" title="Sign Out"' in page_en.text
        assert ">返回首页</a>" not in page_zh.text
        assert ">退出登录</button>" not in page_zh.text
        assert page_zh.text.count('class="icon-btn') >= 3
        # Header action glyphs read smaller than the 22px brand mark,
        # while their 44px touch targets stay unchanged.
        assert ".brand-mark svg{display:block;width:24px;height:24px}" in page_zh.text
        assert ".icon-btn svg{display:block;width:20px;height:20px}" in page_zh.text
        assert "width:44px;height:44px" in page_zh.text
        # Toast is a solid, square, full-width bottom bar, not a floating pill.
        assert ".toast{\n  position:fixed;left:0;right:0;bottom:0;z-index:60;" in page_zh.text
        assert "border-radius:0;background:var(--text);color:var(--bg);" in page_zh.text
        assert ".toast.ok{background:var(--ok-solid);color:#fff}" in page_zh.text
        assert ".toast.err{background:var(--err-solid);color:#fff}" in page_zh.text
        assert "--ok-solid:#14663a" in page_zh.text
        assert "--err-solid:#9c1c1c" in page_zh.text
        assert "env(safe-area-inset-bottom)" in page_zh.text
        assert 'id="adminToast" class="toast" role="status" aria-live="polite"' in page_zh.text
        # Header actions stay in the top-right on the title row on mobile,
        # rather than dropping onto a row of their own.
        assert "header.top{flex-direction:column" not in page_zh.text
        assert ".top-actions{flex-wrap:nowrap}" in page_zh.text
        assert ".top-actions{display:flex;gap:8px;align-items:center;flex-shrink:0;margin-left:auto}" in page_zh.text
        # Narrow screens shrink the title and let it wrap; no ellipsis eating it.
        assert "text-overflow:ellipsis" not in page_zh.text
        assert "header.top .brand{font-size:1.25rem}" in page_zh.text
        # Header and section icons are IconMCP outline icons (16-unit
        # grid), not the old hand-drawn 24-unit set.
        assert 'viewBox="0 0 16 16"' in page_zh.text
        assert 'viewBox="0 0 24 24"' not in page_zh.text
        assert "M3.234 6.15" in page_zh.text  # home
        assert '<ellipse cx="8" cy="8" rx="2.5" ry="6"/>' in page_zh.text  # globe
        assert '<line x1="6.75" y1="8" x2="13.5" y2="8"/>' in page_zh.text  # log-out
        assert '<rect x="2" y="3.25" width="12" height="9.5" rx="2"/>' in page_zh.text  # mail
        # memit logo is the flat linked-nodes mark, also the favicon.
        assert '<circle cx="8" cy="8" r="2.1"' in page_zh.text
        assert '<circle cx="8" cy="8" r="1.75"/>' not in page_zh.text
        assert '<link rel="icon" href="data:image/svg+xml,' in page_zh.text
        assert '>m</span>' not in page_zh.text
        # Signed-in identity welcome line, fed by the existing profile endpoint.
        assert 'id="welcomeLine" class="welcome hidden"' in page_zh.text
        assert '"welcome": "欢迎你，"' in page_zh.text
        assert '"welcome": "Welcome, "' in page_en.text
        assert 'api("/api/v1/users/me")' in page_zh.text
        assert "state.isAdmin && state.identity" in page_zh.text
        # Bootstrap admins are operator-only: no web field in either language.
        assert "预设管理员邮箱" not in page_zh.text
        assert "Bootstrap Admin Emails" not in page_en.text
        assert 'id="bootstrapAdmins"' not in page_zh.text
        assert "bootstrap_admin_emails" not in page_zh.text

        boot = await client.get("/api/v1/admin/bootstrap-status")
        assert boot.status_code == 200
        boot_json = boot.json()
        assert boot_json["schema_ready"] is True
        assert boot_json["setup_locked"] is False
        assert boot_json["has_admin"] is False

        unauth_settings = await client.get("/api/v1/admin/settings")
        assert unauth_settings.status_code == 401

        setup_resp = await client.post(
            "/api/v1/admin/setup/register",
            json={
                "email": "owner@example.com",
                "display_name": "Site Owner",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert setup_resp.status_code == 200
        admin_token = setup_resp.json()["access_token"]

        second_setup = await client.post(
            "/api/v1/admin/setup/register",
            json={
                "email": "attacker@example.com",
                "display_name": "Attacker",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert second_setup.status_code == 403

        admin_headers = {"Authorization": f"Bearer {admin_token}"}
        me_resp = await client.get("/api/v1/users/me", headers=admin_headers)
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == "owner@example.com"
        assert me_resp.json()["display_name"] == "Site Owner"
        test_llm = await client.post(
            "/api/v1/admin/settings/test-llm",
            headers=admin_headers,
            json={
                "llm_base_url": "https://api.deepseek.com/v1",
                "llm_model": "deepseek-chat",
                "llm_api_key": "sk-deepseek-test-123456",
            },
        )
        assert test_llm.status_code == 200
        assert test_llm.json()["ok"] is True

        put_resp = await client.put(
            "/api/v1/admin/settings",
            headers=admin_headers,
            json={
                "llm_base_url": "https://api.deepseek.com/v1",
                "llm_model": "deepseek-chat",
                "llm_api_key": "sk-deepseek-test-123456",
                "allow_self_registration": False,
                "email_allowed_senders": "@example.com",
                "public_base_url": "https://wiki.example.com",
            },
        )
        assert put_resp.status_code == 200
        put_json = put_resp.json()
        assert put_json["llm_api_key_source"] == "database"
        assert "123456" not in str(put_json)

        get_resp = await client.get("/api/v1/admin/settings", headers=admin_headers)
        assert get_resp.status_code == 200
        get_json = get_resp.json()
        assert get_json["llm_base_url"] == "https://api.deepseek.com/v1"
        assert get_json["allow_self_registration"] is False
        assert "sk-deepseek-test-123456" not in str(get_json)

        # Self-registration is now disabled dynamically without restarting the app.
        reg_disabled = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "newbie@example.com",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert reg_disabled.status_code == 403

        # Live reviewer now uses the updated DB settings.
        live_creds = await _resolve_llm()
        assert live_creds == (
            "https://api.deepseek.com/v1",
            "deepseek-chat",
            "sk-deepseek-test-123456",
        )

        # First admin user has email_verified=True without outbound mail and can issue MCP tokens.
        tok_resp = await client.post(
            "/api/v1/users/me/tokens",
            headers=admin_headers,
            json={"name": "bootstrap-mcp"},
        )
        assert tok_resp.status_code == 201

        # Public auth status reflects allow_self_registration=False without auth.
        auth_status_off = await client.get("/api/v1/auth/status")
        assert auth_status_off.status_code == 200
        assert auth_status_off.json()["allow_self_registration"] is False

        # Re-enable self-registration and confirm the 2nd user is unverified, non-admin, and blocked from /admin.
        await client.put(
            "/api/v1/admin/settings",
            headers=admin_headers,
            json={"allow_self_registration": True},
        )
        auth_status_on = await client.get("/api/v1/auth/status")
        assert auth_status_on.status_code == 200
        assert auth_status_on.json()["allow_self_registration"] is True
        reg2 = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "second@example.com",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert reg2.status_code == 200
        login2 = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "second@example.com",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert login2.status_code == 200
        login2_json = login2.json()
        assert login2_json["is_admin"] is False
        assert login2_json["email_verified"] is False
        second_headers = {"Authorization": f"Bearer {login2_json['access_token']}"}
        assert (await client.get("/api/v1/admin/settings", headers=second_headers)).status_code == 403
        assert (await client.put("/api/v1/admin/settings", headers=second_headers, json={})).status_code == 403

        # Advanced infrastructure settings (JMAP, MEMIT_EMAIL_TOKEN_SECRET, OIDC, password policy).
        adv_put = await client.put(
            "/api/v1/admin/settings",
            headers=admin_headers,
            json={
                "memit_email_token_secret": "email-signing-secret-xyz987",
                "jmap_session_url": "https://api.fastmail.com/jmap/session",
                "jmap_username": "bot@example.com",
                "jmap_password": "jmap-app-password-secret",
                "jmap_from_email": "noreply@example.com",
                "password_min_length": "16",
                "bootstrap_admin_emails": "attacker@example.com",
                "force_https_redirect": False,
                "oidc_issuer": "https://dex.example.com",
                "oidc_audience": "memit-cli",
            },
        )
        assert adv_put.status_code == 200
        adv_json = adv_put.json()
        assert adv_json["memit_email_token_secret_configured"] is True
        assert adv_json["memit_email_token_secret_source"] == "database"
        assert adv_json["jmap_password_configured"] is True
        assert adv_json["password_min_length"] == 16
        assert adv_json["force_https_redirect"] is False
        assert adv_json["oidc_issuer"] == "https://dex.example.com"
        assert "xyz987" not in str(adv_json)
        assert "jmap-app-password-secret" not in str(adv_json)
        # Crafted bootstrap-admin writes are ignored and never exposed back.
        assert "bootstrap_admin_emails" not in adv_json
        assert "attacker@example.com" not in str(adv_json)
        assert (await holder.get()).bootstrap_admin_emails == ("env-owner@example.com",)

        # The env bootstrap list still grants admin; the web-planted one does not.
        for email, expected_admin in (
            ("env-owner@example.com", True),
            ("attacker@example.com", False),
        ):
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "CorrectHorseBatteryStaple99!"},
            )
            assert reg.status_code == 200
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "CorrectHorseBatteryStaple99!"},
            )
            assert login.status_code == 200
            assert login.json()["is_admin"] is expected_admin


@pytest.mark.asyncio
async def test_admin_setup_enforces_bootstrap_admin_emails_when_set() -> None:
    from wiki.review import OpenAiContentReviewer

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    storage = SqliteWikiStorage(conn)
    email_store = SqliteEmailAssetStore(conn)
    query_store = SqliteQueryStore(conn)
    user_store = SqliteUserStore(conn)
    settings_store = SqliteSettingsStore(conn)
    holder = RuntimeConfigHolder(
        EnvConfigDefaults("", "", "", True, (), ""),
        settings_store,
    )
    app = build_asgi_app(
        identity_adapter=ChainIdentityAdapter([LocalTokenIdentityAdapter(user_store)]),
        storage=storage,
        email_store=email_store,
        query_store=query_store,
        blobs=MemoryBlobStore(),
        reviewer=OpenAiContentReviewer("", "", "", _StubPoster(), 1, 5.0),
        trusted_ip_headers=(),
        user_store=user_store,
        bootstrap_admin_emails=("owner@company.com",),
        runtime_config_holder=holder,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://memit.test") as client:
        assert (await client.get("/api/v1/admin/bootstrap-status")).status_code == 200
        denied = await client.post(
            "/api/v1/admin/setup/register",
            json={
                "email": "stranger@evil.com",
                "display_name": "Stranger",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert denied.status_code == 403
        allowed = await client.post(
            "/api/v1/admin/setup/register",
            json={
                "email": "owner@company.com",
                "display_name": "Owner",
                "password": "CorrectHorseBatteryStaple99!",
            },
        )
        assert allowed.status_code == 200
        assert allowed.json()["is_admin"] is True
