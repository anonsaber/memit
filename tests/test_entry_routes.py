"""Regression tests for versioned HTTP routes (/, /v1/health), headers, and /v1/mcp endpoints.

# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry (all registered top-level fields required, zero multi-level nested objects, and extensible by adding field specs to the registry). Structural validation reports missing, extra, invalid and dangling citation fields with paths. Agents receive the complete active contract, dynamic field count and rejection consequences through versioned MCP (`/v1/mcp`) before submitting.
"""

from __future__ import annotations

import json
import re
import sys
import types
from typing import Any

import httpx
import pytest


def _install_workers_stub() -> None:
    """Provide a minimal workers module stub for pure-Python ASGI tests outside workerd."""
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

from entry import create_asgi_app, create_worker_asgi_app  # noqa: E402
from wiki.build_info import BUILD_INFO  # noqa: E402
from wiki.contract import API_VERSION, FIELD_COUNT, SCHEMA_VERSION  # noqa: E402
from wiki.landing_page import _LANDING_ZH  # noqa: E402


@pytest.mark.asyncio
async def test_root_exposes_commit_build_info_and_version_headers() -> None:
    """GET / must expose service name, v1 API/schema versions, endpoints, headers, and commit info."""
    app = create_asgi_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.get("/")

    assert response.status_code == 200
    assert response.headers["x-memit-api-version"] == API_VERSION
    assert response.headers["x-memit-schema-version"] == str(SCHEMA_VERSION)
    payload = response.json()
    assert payload["service"] == "memit"
    assert payload["api_version"] == API_VERSION
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["field_count"] == FIELD_COUNT
    assert payload["runtime"] == "cloudflare-python-worker"
    assert payload["build"] == BUILD_INFO
    assert payload["design_philosophy"] == "Horizontal-Vertical Weaving"
    assert payload["endpoints"] == {
        "root": "/",
        "health": "/v1/health",
        "mcp": "/mcp",
        "internal_api": "/api/v1",
        "internal_api_submit": "/api/v1/pages/submit",
        "internal_api_tags": "/api/v1/tags",
        "skill_download": "/download/skill.zip",
    }


@pytest.mark.asyncio
async def test_health_and_mcp_discovery() -> None:
    """GET /v1/health and POST /v1/mcp must expose flat v1 instructions and validation tools."""
    app = create_asgi_app()
    mcp_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            health = await client.get("/v1/health")
            assert health.status_code == 200
            assert health.headers["x-memit-api-version"] == API_VERSION
            assert health.json()["api_version"] == API_VERSION
            assert health.json()["schema_version"] == SCHEMA_VERSION
            assert health.json()["field_count"] == FIELD_COUNT
            assert health.json()["probe_error_count"] == 0
            assert health.json()["probe_expected_error_count"] == FIELD_COUNT
            assert health.json()["contract_self_check"] == "pass"

            init_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "0.1.0"},
                    },
                },
            )
            assert init_resp.status_code == 200
            assert init_resp.headers["x-memit-api-version"] == API_VERSION
            init_data = init_resp.json()
            assert f"{FIELD_COUNT} top-level fields" in init_data["result"]["instructions"]

            tools_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert tools_resp.status_code == 200
            tool_names = {tool["name"] for tool in tools_resp.json()["result"]["tools"]}
            assert {"validate_wiki_page", "get_wiki_contract", "find_pages_by_tags", "list_wiki_tags"} <= tool_names

            call_resp = await client.post(
                "/mcp",
                headers=mcp_headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "validate_wiki_page", "arguments": {"page": {}}},
                },
            )
            assert call_resp.status_code == 200
            result_payload = json.loads(call_resp.json()["result"]["content"][0]["text"])
            assert result_payload["valid"] is False
            assert result_payload["error_count"] == FIELD_COUNT


@pytest.mark.asyncio
async def test_health_serves_html_page_to_browsers_and_json_to_api_clients() -> None:
    """GET /v1/health with a browser Accept header returns a readable health page.

    The page shows the same facts as the JSON diagnostics, plus one
    plain-language line stating what the probe numbers mean, so a bare
    probe_error_count is never mistaken for an outage. Status is text
    plus a mark, never colour alone. API clients (Accept: application/json
    or the default */*) keep receiving the flat JSON, unchanged.
    """
    app = create_asgi_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            html_resp = await client.get(
                "/v1/health",
                headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
            )
            assert html_resp.status_code == 200
            assert "text/html" in html_resp.headers["content-type"]
            assert html_resp.headers["x-memit-api-version"] == API_VERSION
            body = html_resp.text
            assert "Healthy" in body
            assert "The empty-page probe found the expected 36 errors." in body
            assert "Contract self-check" in body
            assert "pass" in body
            assert "Probe errors" in body
            assert "Expected probe errors" in body
            assert str(FIELD_COUNT) in body
            assert 'aria-label="Back to Home" title="Back to Home"' in body
            assert ">Back to Home</a>" not in body
            # Restyled to the shared visual system, facts unchanged.
            assert "--accent:#2f4bd7" in body
            assert "status-card" in body
            assert "facts-card" in body
            # Brand and status marks are IconMCP icons, not text glyphs.
            assert '<circle cx="8" cy="8" r="2.1"' in body  # flat-nodes logo
            assert '<path d="M2.75 8.5 L6.25 12 L13.25 4.5"/>' in body  # check
            assert '<link rel="icon" href="data:image/svg+xml,' in body
            assert ">m</span>" not in body
            assert "✓" not in body and "✗" not in body

            zh_resp = await client.get(
                "/v1/health",
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            assert zh_resp.status_code == 200
            assert "text/html" in zh_resp.headers["content-type"]
            zh_body = zh_resp.text
            assert "正常" in zh_body
            assert "空页面探针找到的 36 个错误都在预期内。" in zh_body
            assert "合约自检" in zh_body
            assert "探针错误数" in zh_body
            assert 'aria-label="返回首页" title="返回首页"' in zh_body
            assert ">返回首页</a>" not in zh_body

            json_resp = await client.get("/v1/health", headers={"Accept": "application/json"})
            assert json_resp.status_code == 200
            assert "application/json" in json_resp.headers["content-type"]
            assert json_resp.json()["probe_error_count"] == 0
            assert json_resp.json()["contract_self_check"] == "pass"


@pytest.mark.asyncio
async def test_root_serves_landing_page_to_browsers_and_json_to_api_clients() -> None:
    """GET / with a browser Accept header returns the bilingual landing page HTML.

    The page is a promo page, not a manual: a complaint headline, a plain
    subheadline, one primary CTA, and footer entry points only
    (explanatory sections removed). It renders no
    build metadata and no code details (no field names, no field count,
    no filenames). API clients (default Accept */*) keep receiving the
    JSON summary, so the deploy verify step and skill clients are
    unaffected.
    """
    app = create_asgi_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            html_resp = await client.get(
                "/",
                headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
            )
            assert html_resp.status_code == 200
            assert "text/html" in html_resp.headers["content-type"]
            assert html_resp.headers["x-memit-api-version"] == API_VERSION
            body = html_resp.text
            assert "memit" in body
            # Landing keeps the two-column shell with the logo and flow
            # panel on the left on PC / large displays; on mobile the
            # panel is hidden entirely (copy-first, no banner).
            assert "page-shell" in body
            assert "side-art" in body
            assert "--accent:#2f4bd7" in body
            assert "grid-template-columns:minmax(0,44%) minmax(0,56%)" in body
            assert ".side-art{display:none}" in body
            assert "Every time I dig through old notes, I can't find the one I want." in body
            assert "每次翻旧笔记，都找不到要找的那篇" in body
            assert "Connect Memit to your AI" in body
            assert "把 Memit 接进你的 AI" in body
            assert "Connect Memit to AI" not in body
            assert "把 Memit 接进 AI" not in body
            assert "Paste something in and Memit keeps it. Three months later, it's still there." in body
            assert "东西粘进来，Memit 记好。三个月后还找得到。" in body
            assert "按当时遇到的问题搜，三个月后" not in body
            assert "和普通 wiki 不一样" not in body
            assert "Unlike a regular wiki" not in body
            assert "连横合纵" not in body
            assert "Horizontal-Vertical Weaving" not in body
            assert "30 多个元素" not in body
            assert "30+ elements" not in body
            assert "Found it, but can't remember why." not in body
            assert "Why Memit" not in body
            assert "为什么用 Memit" not in body
            assert 'data-i18n="ben_h2"' not in body
            assert "That's what Memit is for." not in body
            assert "这就是 Memit 要解决的事。" not in body
            assert 'data-i18n="prob_turn"' not in body
            assert "No matter where you start, you can find it." not in body
            assert "不管从哪儿想起，都能找到。" not in body
            assert "标题想不起来也没关系。" not in body
            assert "按当时遇到的问题搜就行" not in body
            assert "Copy this to your AI." in body
            assert "复制给你的 AI 就行。" in body
            assert "Copy the text below to your AI" not in body
            assert "把下面这段话复制给你的 AI" not in body
            assert "Pull it back anytime" not in body
            assert "随时可以收回" not in body
            assert "Public by default" not in body
            assert "写的东西默认公开" not in body
            assert 'data-i18n="b3_title"' not in body
            assert 'data-i18n="b3_body"' not in body
            assert "不用学什么，粘进来就行。" not in body
            assert "There's nothing to learn. Just paste it in." not in body
            assert 'data-i18n="closing_line"' not in body
            assert "How it works" not in body
            assert "怎么用" not in body
            assert 'class="steps"' not in body
            assert "One Memit page looks like this." not in body
            assert "一页 Memit 长这样。" not in body
            assert "Context is lost" not in body
            assert "记录失去上下文" not in body
            assert "上下文丢失" not in body
            assert "context loss" not in body
            assert "Open it three months later," not in body
            assert "还知道它为什么在那儿" not in body
            assert "and still know why it's there" not in body
            assert 'class="tagline"' not in body
            assert 'id="tagline"' not in body
            assert 'class="final-cta"' not in body
            assert 'class="hero-visual"' not in body
            assert 'class="page-mock"' not in body
            assert "甚至找不到它在哪儿" not in body
            assert "and where it is are all a mystery" not in body
            assert 'id="fabBtn"' not in body
            assert 'class="btn btn-primary fab"' not in body
            assert "updateFab" not in body
            assert "background-clip: text" not in body
            assert "font-size:2.5rem" in body
            assert "/download/skill.zip" in body
            assert "github.com/anonsaber/memit" in body
            assert "/mcp" not in body
            assert "帮我装上 Memit 技能" in body
            assert "细节都在技能包里" in body
            assert "Install the Memit skill (package:" in body
            assert "Details are inside the package." in body
            assert "check_registration_status" in body
            assert "解压后按 SKILL.md 操作" not in body
            assert "服务地址是" not in body
            assert "如果需要认证" not in body
            assert "Ask me for a personal MCP token" not in body
            assert "unzip it, and follow SKILL.md" not in body
            assert "The service is at" not in body
            assert "memit-lang" in body
            assert 'Memit<span class="dot">.</span>' in body
            assert "36 fields" not in body
            assert "36 个字段" not in body
            assert "PAIN_POINTS.md" not in body
            assert "FIRST_PRINCIPLES.md" not in body
            assert "Included from another page" not in body
            assert "引自另一页" not in body
            assert 'class="field-label"' not in body
            assert 'data-i18n="hero_title"' not in body
            assert 'data-i18n="hero_def"' not in body
            assert "One page looks like this" not in body
            assert BUILD_INFO["commit_short"] not in body
            assert "Copy MCP URL" not in body
            assert "复制 MCP 地址" not in body
            assert "<title>Memit</title>" in body
            assert "跑在 Cloudflare" not in body
            assert "personal wiki on Cloudflare" not in body
            assert 'class="page-shell"' in body
            assert 'class="side-art"' in body
            # No background art behind the flow cards; readability first.
            assert "side-art-img" not in body
            # Mobile hides the panel entirely; no banner treatment remains.
            assert ".side-art{display:none}" in body
            assert "38dvh" not in body
            assert 'rel="canonical" href="https://memit.motofans.club/"' in body
            assert 'property="og:image" content="https://memit.motofans.club/og-image.webp"' in body
            assert '"@type":"SoftwareApplication"' in body

            llms = await client.get("/llms.txt")
            assert llms.status_code == 200
            assert "https://memit.motofans.club/mcp" in llms.text
            assert "Notion" in llms.text and "Mem0" in llms.text

            llms_full = await client.get("/llms-full.txt")
            assert llms_full.status_code == 200
            assert "36" in llms_full.text

            robots = await client.get("/robots.txt")
            assert robots.status_code == 200
            assert "Disallow: /api/" in robots.text
            assert "Disallow: /mcp" in robots.text
            assert "Sitemap: https://memit.motofans.club/sitemap.xml" in robots.text
            assert "search: yes" in robots.text
            assert "ai-input: yes" in robots.text
            assert "ai-train:" not in robots.text

            sitemap = await client.get("/sitemap.xml")
            assert sitemap.status_code == 200
            assert "<loc>https://memit.motofans.club/</loc>" in sitemap.text
            assert "<loc>https://memit.motofans.club/llms.txt</loc>" in sitemap.text

            og_img = await client.get("/og-image.webp")
            assert og_img.status_code == 200
            assert og_img.headers["content-type"] == "image/webp"
            assert og_img.content.startswith(b"RIFF")
            assert 'href="/mcp"' not in body
            assert 'id="copyMcpBtn"' not in body
            assert 'data-i18n="foot_mcp"' not in body
            assert 'data-i18n="cta_copy_mcp"' not in body
            # The hero CTA and the modal Copy are the only two btn-primary usages.
            assert body.count('class="btn btn-primary') == 2

            json_resp = await client.get("/")
            assert json_resp.status_code == 200
            assert json_resp.json()["service"] == "memit"
            assert json_resp.json()["field_count"] == FIELD_COUNT
            assert "allow_self_registration" in json_resp.json()


def _js_zh_block(body: str) -> str:
    """Return the client-side I18N `zh` block from the landing page script."""
    start = body.index("zh: {")
    open_brace = body.index("{", start)
    depth = 0
    for pos in range(open_brace, len(body)):
        char = body[pos]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return body[open_brace : pos + 1]
    raise AssertionError("unbalanced zh block")


def _js_zh_value(zh_block: str, key: str) -> str:
    """Return the client-side I18N `zh` value for `key`."""
    match = re.search(rf'{re.escape(key)}: "([^"]*)"', zh_block)
    assert match is not None, key
    return match.group(1)


@pytest.mark.asyncio
async def test_root_serves_chinese_landing_html_for_chinese_accept_language() -> None:
    """GET / with a Chinese Accept-Language returns Chinese initial HTML.

    The page is bilingual with client-side switching, so the server only
    sets the initial HTML: <html lang="zh-CN">, the Chinese strings in the
    data-i18n elements, the toggle showing EN, and a Chinese JSON-LD
    description. Crawlers that do not run JavaScript see the Chinese copy;
    English requests keep the English initial HTML. The server-side Chinese
    strings must match the client-side I18N dictionary, or the two copies
    would drift.
    """
    app = create_asgi_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            zh_resp = await client.get(
                "/",
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                },
            )
            assert zh_resp.status_code == 200
            zh_body = zh_resp.text
            assert '<html lang="zh-CN">' in zh_body
            assert 'data-i18n="hero_headline">每次翻旧笔记，都找不到要找的那篇<' in zh_body
            assert 'data-i18n="hero_headline">Every time I dig' not in zh_body
            assert 'data-i18n="cta_connect">把 Memit 接进你的 AI<' in zh_body
            assert ">EN</button>" not in zh_body
            assert 'aria-label="切换语言" title="切换语言"' in zh_body
            zh_ld_match = re.search(
                r'<script type="application/ld\+json">(.*?)</script>', zh_body, re.DOTALL
            )
            assert zh_ld_match is not None
            zh_ld = json.loads(zh_ld_match.group(1))
            assert zh_ld["@type"] == "SoftwareApplication"
            assert zh_ld["description"] == _LANDING_ZH["hero_sub"]

            en_resp = await client.get(
                "/",
                headers={
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            assert en_resp.status_code == 200
            en_body = en_resp.text
            assert '<html lang="en">' in en_body
            assert 'data-i18n="hero_headline">Every time I dig through old notes' in en_body
            assert ">中文</button>" not in en_body
            assert 'class="icon-btn" id="langToggle"' in en_body
            assert 'aria-label="Switch language" title="Switch language"' in en_body
            # Language toggle uses the IconMCP globe icon (16-unit grid).
            assert 'viewBox="0 0 16 16"' in en_body
            assert '<ellipse cx="8" cy="8" rx="2.5" ry="6"/>' in en_body
            assert '<circle cx="8" cy="8" r="2.1"' in en_body  # flat-nodes logo
            assert '<link rel="icon" href="data:image/svg+xml,' in en_body
            assert ">m</span>" not in en_body
            # Shared toast is a solid, square, full-width bottom bar.
            assert ".toast{\n  position:fixed;left:0;right:0;bottom:0;z-index:60;" in en_body
            assert "border-radius:0;background:var(--text);color:var(--bg);" in en_body
            assert ".icon-btn svg{display:block;width:20px;height:20px}" in en_body
            en_ld_match = re.search(
                r'<script type="application/ld\+json">(.*?)</script>', en_body, re.DOTALL
            )
            assert en_ld_match is not None
            en_ld = json.loads(en_ld_match.group(1))
            assert en_ld["description"] == (
                "Evidence-backed, AI-native structured wiki built for AI agents "
                "first and auditable by humans."
            )

    zh_block = _js_zh_block(en_body)
    for key, value in _LANDING_ZH.items():
        assert _js_zh_value(zh_block, key) == value


@pytest.mark.asyncio
async def test_saved_language_cookie_wins_across_pages() -> None:
    """A manually switched language persists: cookie beats Accept-Language
    on every page, and an explicit ?lang= switch writes the cookie."""
    app = create_asgi_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Saved zh + English browser -> Chinese landing and admin.
            for path in ["/", "/admin", "/dash"]:
                resp = await client.get(
                    path,
                    headers={
                        "Accept": "text/html",
                        "Accept-Language": "en-US,en;q=0.9",
                        "Cookie": "memit-lang=zh",
                    },
                )
                assert resp.status_code == 200, path
                assert 'lang="zh' in resp.text, path
            # Explicit switch on /admin writes the cookie for other pages.
            resp = await client.get(
                "/admin?lang=en", headers={"Accept": "text/html", "Cookie": "memit-lang=zh"}
            )
            assert 'lang="en"' in resp.text
            assert "memit-lang=en" in resp.headers.get("set-cookie", "")
            # Client toggles persist to cookie + localStorage too.
            resp = await client.get("/", headers={"Accept": "text/html"})
            assert 'document.cookie = "memit-lang="' in resp.text
            assert 'localStorage.setItem("memit-lang"' in resp.text


@pytest.mark.asyncio
async def test_force_https_redirect_defaults_on_and_can_be_disabled() -> None:
    """Worker app forces HTTP -> HTTPS (308) by default and honors FORCE_HTTPS_REDIRECT=false."""
    default_app = create_worker_asgi_app(None)
    async with default_app.router.lifespan_context(default_app):
        transport = httpx.ASGITransport(app=default_app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://memit.motofans.club", follow_redirects=False
        ) as client:
            http_resp = await client.get("/v1/health?probe=1")
            assert http_resp.status_code == 308
            assert http_resp.headers["location"] == "https://memit.motofans.club/v1/health?probe=1"

        async with httpx.AsyncClient(
            transport=transport, base_url="https://memit.motofans.club", follow_redirects=False
        ) as https_client:
            https_resp = await https_client.get("/v1/health")
            assert https_resp.status_code == 200

            xfp_http = await https_client.get(
                "/v1/health", headers={"X-Forwarded-Proto": "http"}
            )
            assert xfp_http.status_code == 308
            assert xfp_http.headers["location"] == "https://memit.motofans.club/v1/health"

    import sqlite3

    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from entry import HttpsRedirectMiddleware
    from wiki.storage.settings_store import (
        EnvConfigDefaults,
        RuntimeConfigHolder,
        SqliteSettingsStore,
    )

    conn = sqlite3.connect(":memory:")
    holder = RuntimeConfigHolder(
        EnvConfigDefaults("", "", "", True, (), "", force_https_redirect=True),
        SqliteSettingsStore(conn),
    )
    await holder.update({"force_https_redirect": "false"}, "2026-12-07T00:00:00Z")
    disabled_app = Starlette(
        routes=[Route("/v1/health", lambda _req: JSONResponse({"ok": True}))],
        middleware=[Middleware(HttpsRedirectMiddleware, runtime_config_holder=holder)],
    )
    transport = httpx.ASGITransport(app=disabled_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://memit.motofans.club", follow_redirects=False
    ) as client:
        ok_resp = await client.get("/v1/health")
        assert ok_resp.status_code == 200


def test_every_page_carries_powered_by_memit_footer() -> None:
    """All self-contained HTML pages share the Powered by Memit footer."""
    from wiki.admin_page import build_admin_html
    from wiki.auth_pages import build_email_verified_html, build_password_reset_form_html
    from wiki.dash_page import build_dash_html
    from wiki.health_page import build_health_html
    from wiki.landing_page import build_landing_html
    from wiki.oauth_pages import build_oauth_authorize_html, build_oauth_error_html

    pages = [
        build_landing_html({"commit": "abc"}, 36, "en"),
        build_admin_html("en"),
        build_dash_html("en"),
        build_health_html(
            status="ok", service="memit", api_version="1", schema_version=1,
            commit_short="abc", runtime="py", field_count=36,
            probe_error_count=0, probe_expected_error_count=0,
            contract_self_check="pass", probe_ms=1.0, lang="en",
        ),
        build_password_reset_form_html("token"),
        build_email_verified_html(True, "ok"),
        build_oauth_authorize_html(
            "en", "cid", "Client", "https://example.com/cb", "code", "s",
            "read", "challenge", "S256",
        ),
        build_oauth_error_html("en", "bad"),
    ]
    for page in pages:
        assert page.count("Powered by") == 1
        assert "https://github.com/anonsaber/memit" in page
        # One header title size/weight site-wide, one narrow rule,
        # one 40px brand mark.
        assert "header.top h1,header.top .wordmark,header.top .brand{" in page
        assert "font-size:1.5rem;font-weight:600" in page
        assert "header.top .brand{font-size:1.25rem}" in page
        assert "width:40px;height:40px;border-radius:12px" in page
    # One shared footer on every page, landing included, identical
    # structure and height: skill/health links row, then Powered by
    # Memit with the GitHub icon; same padding and bottom spacing.
    for page in pages:
        assert page.count('class="site-foot"') == 1
        assert page.count("https://github.com/anonsaber/memit") == 1
        assert 'aria-label="GitHub"' in page
        assert 'data-i18n="foot_skill"' in page
        assert 'data-i18n="foot_health"' in page
        assert 'Powered by <span class="foot-name">Memit</span><a class="foot-github"' in page
        assert page.index('class="foot-links"') < page.index('class="foot-powered"')
        assert "margin-top:64px;padding:24px 0 calc(16px + env(safe-area-inset-bottom))" in page
        assert "font-size:.875rem;line-height:1.6" in page
    # No page adds extra space below the footer (the old mobile admin
    # wrap padding put 64px under it, unlike the landing page).
    assert "padding:24px 16px 64px" not in pages[1]
    assert "display:flex;flex-direction:column;min-height:100dvh" in pages[0]
    assert ".wrap main{flex:1}" in pages[0]
    # Wordmark dot hugs the name (flex gap must not split them).
    assert '<span>Memit<span class="dot">.</span></span>' in pages[0]
