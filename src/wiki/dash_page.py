"""Lightweight zero-build user self-service dashboard (/dash).

Shares the exact visual system, layout, and card components of /admin without
the admin-only setup/server sections and without a sidebar.

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
"""

from __future__ import annotations

import html
import json
from typing import Literal

from wiki.admin_page import (
    ADMIN_CSS,
    OAUTH_CLIENTS_JS,
    render_field,
    render_input,
    render_oauth_clients_section,
    render_section,
)
from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, page_footer, svg_icon

Lang = Literal["en", "zh"]

_STRINGS: dict[Lang, dict[str, str]] = {
    "en": {
        "title": "Memit Dashboard",
        "welcome": "Welcome, ",
        "lang_switch": "Switch language",
        "back_home": "Back to Home",
        "admin_link": "Admin",
        "sign_out": "Sign Out",
        "login_title": "Sign In",
        "register_title": "Create Account",
        "email": "Email",
        "display_name": "Display Name",
        "password": "Password",
        "password_hint": "At least 12 characters.",
        "sign_in": "Sign In",
        "register_btn": "Register",
        "account_title": "Account & Password",
        "verified": "Email verified — MCP writes enabled.",
        "unverified": "Email not verified — MCP writes are blocked until verified.",
        "cur_pw": "Current Password",
        "new_pw": "New Password",
        "change_pw": "Update Password",
        "connect_title": "Connect AI (MCP Tokens)",
        "connect_desc": "Generate a personal MCP token and paste the config into Claude, Cursor, or Codex.",
        "mcp_url": "MCP Endpoint",
        "skill_url": "Agent Skill Package",
        "token_name": "Token Name",
        "gen_token": "Generate Personal MCP Token",
        "copy_cfg": "Copy MCP Client Config",
        "copy": "Copy",
        "copied": "Copied",
        "revoke": "Revoke",
        "no_tokens": "No active MCP tokens.",
        "oauth_title": "Cloud MCP OAuth Clients",
        "oauth_desc": "Create Client ID & Client Secret for Cloud MCP clients such as Gemini.",
        "client_name": "Client Name",
        "redirect_uris": "Redirect URI(s)",
        "redirect_hint": "Paste the Redirect URI from Gemini / Cloud MCP (one per line or comma-separated).",
        "create_oauth": "Create OAuth Client",
        "client_id": "Client ID",
        "client_secret": "Client Secret (shown once)",
        "no_oauth": "No active OAuth clients.",
    },
    "zh": {
        "title": "Memit 用户中心",
        "welcome": "欢迎你，",
        "lang_switch": "切换语言",
        "back_home": "返回首页",
        "admin_link": "管理后台",
        "sign_out": "退出登录",
        "login_title": "账号登录",
        "register_title": "注册账号",
        "email": "邮箱",
        "display_name": "显示名称",
        "password": "密码",
        "password_hint": "至少 12 位。",
        "sign_in": "登录",
        "register_btn": "注册",
        "account_title": "账号与密码",
        "verified": "邮箱已验证，可正常通过 MCP 写入。",
        "unverified": "邮箱未验证（验证前仅可读取，无法通过 MCP 写入）。",
        "cur_pw": "当前密码",
        "new_pw": "新密码",
        "change_pw": "修改密码",
        "connect_title": "接入 AI（个人 MCP Token）",
        "connect_desc": "生成一个个人 MCP Token，把配置粘贴到 Claude / Cursor / Codex 就能用。",
        "mcp_url": "MCP 接入地址",
        "skill_url": "Agent Skill 下载",
        "token_name": "Token 名称",
        "gen_token": "生成个人 MCP Token",
        "copy_cfg": "复制 MCP 客户端配置",
        "copy": "复制",
        "copied": "已复制！",
        "revoke": "吊销",
        "no_tokens": "暂无有效 Token。",
        "oauth_title": "Cloud MCP OAuth 客户端",
        "oauth_desc": "为 Gemini 等支持 OAuth 的 Cloud MCP 客户端生成独立的 Client ID 与 Client Secret。",
        "client_name": "客户端名称",
        "redirect_uris": "重定向网址（Redirect URI）",
        "redirect_hint": "粘贴 Gemini 等客户端复制出来的重定向网址（支持换行或逗号分隔多个）。",
        "create_oauth": "创建 OAuth 客户端",
        "client_id": "客户端 ID（Client ID）",
        "client_secret": "客户端密钥（Client Secret，仅展示一次）",
        "no_oauth": "暂无有效 OAuth 客户端。",
    },
}

_DASH_JS = """
const T = __STRINGS_JSON__;
const TOKEN_KEY = "memit_dash_token";
function val(id) { return (document.getElementById(id).value || "").trim(); }
function getToken() { return localStorage.getItem(TOKEN_KEY) || ""; }
function setToken(v) { if (v) localStorage.setItem(TOKEN_KEY, v); else localStorage.removeItem(TOKEN_KEY); }
function showMsg(id, ok, text) {
  const el = document.getElementById(id);
  el.className = "msg " + (ok ? "ok" : "err");
  el.textContent = text;
}
async function api(path, opts = {}) {
  const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
  const tok = getToken();
  if (tok) headers["Authorization"] = "Bearer " + tok;
  const res = await fetch(path, Object.assign({}, opts, { headers }));
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || data.detail || data.error || ("HTTP " + res.status));
  return data;
}
__OAUTH_JS__
async function refreshDash() {
  const tok = getToken();
  if (!tok) {
    document.getElementById("section-login").classList.remove("hidden");
    document.getElementById("dashSections").classList.add("hidden");
    document.getElementById("layout").classList.add("solo");
    document.getElementById("btnSignOut").classList.add("hidden");
    document.getElementById("adminLink").classList.add("hidden");
    document.getElementById("welcomeLine").classList.add("hidden");
    try {
      const st = await api("/api/v1/auth/status");
      document.getElementById("section-register").classList.toggle("hidden", !st.allow_self_registration);
    } catch (_) {}
    return;
  }
  try {
    const me = await api("/api/v1/users/me");
    document.getElementById("section-login").classList.add("hidden");
    document.getElementById("section-register").classList.add("hidden");
    document.getElementById("dashSections").classList.remove("hidden");
    document.getElementById("layout").classList.remove("solo");
    document.getElementById("btnSignOut").classList.remove("hidden");
    document.getElementById("adminLink").classList.toggle("hidden", !me.is_admin);
    const label = me.display_name && me.display_name !== me.email
      ? me.display_name + " (" + me.email + ")"
      : me.email;
    const welcome = document.getElementById("welcomeLine");
    welcome.textContent = T.welcome + label;
    welcome.classList.remove("hidden");
    const badge = document.getElementById("verifiedStatus");
    badge.textContent = me.email_verified ? T.verified : T.unverified;
    badge.className = "hint status-note " + (me.email_verified ? "ok" : "warn");
    document.getElementById("mcpUrl").textContent = location.origin + "/mcp";
    await Promise.all([loadTokens(), loadOauthClients()]);
  } catch (err) {
    setToken("");
    showMsg("msg-login", false, err.message);
    await refreshDash();
  }
}
async function loadTokens() {
  const res = await api("/api/v1/users/me/tokens");
  const box = document.getElementById("tokenList");
  const items = (res.tokens || []).filter(x => x.token_kind === "mcp" && !x.revoked_at);
  if (!items.length) { box.innerHTML = '<p class="hint">' + escHtml(T.no_tokens) + '</p>'; return; }
  box.innerHTML = "";
  for (const item of items) {
    const row = document.createElement("div");
    row.className = "item-row";
    const info = document.createElement("div");
    info.className = "item-meta";
    info.innerHTML = "<strong>" + escHtml(item.name) + "</strong><br><span class='hint'>" + escHtml(item.token_prefix) + "… · " + escHtml(item.created_at) + "</span>";
    const btn = document.createElement("button");
    btn.className = "btn-danger";
    btn.type = "button";
    btn.textContent = T.revoke;
    btn.onclick = async () => {
      await api("/api/v1/users/me/tokens/" + encodeURIComponent(item.token_id), { method: "DELETE" });
      await loadTokens();
    };
    row.append(info, btn);
    box.appendChild(row);
  }
}
document.getElementById("formLogin").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/v1/auth/login", { method: "POST", body: JSON.stringify({
      email: val("loginEmail"), password: document.getElementById("loginPassword").value
    }) });
    setToken(r.access_token);
    document.getElementById("loginPassword").value = "";
    await refreshDash();
  } catch (err) { showMsg("msg-login", false, err.message); }
});
document.getElementById("formRegister").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/v1/auth/register", { method: "POST", body: JSON.stringify({
      email: val("regEmail"), display_name: val("regName"), password: document.getElementById("regPassword").value
    }) });
    document.getElementById("regPassword").value = "";
    showMsg("msg-register", true, r.message || "OK");
  } catch (err) { showMsg("msg-register", false, err.message); }
});
document.getElementById("formPassword").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/v1/users/me/password", { method: "POST", body: JSON.stringify({
      current_password: document.getElementById("curPassword").value,
      new_password: document.getElementById("newPassword").value
    }) });
    document.getElementById("curPassword").value = "";
    document.getElementById("newPassword").value = "";
    showMsg("msg-account", true, r.message || "OK");
  } catch (err) { showMsg("msg-account", false, err.message); }
});
document.getElementById("btnGenToken").addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/users/me/tokens", { method: "POST", body: JSON.stringify({
      name: val("tokenName") || "mcp-client"
    }) });
    const mcpUrl = document.getElementById("mcpUrl").textContent || (location.origin + "/mcp");
    const cfg = JSON.stringify({ mcpServers: { memit: { url: mcpUrl, headers: { Authorization: "Bearer " + r.token } } } }, null, 2);
    const pre = document.getElementById("mcpSnippet");
    pre.textContent = cfg;
    pre.classList.remove("hidden");
    document.getElementById("btnCopyCfg").classList.remove("hidden");
    document.getElementById("tokenName").value = "";
    showMsg("msg-connect", true, "Token: " + r.token);
    await loadTokens();
  } catch (err) { showMsg("msg-connect", false, err.message); }
});
document.getElementById("btnCopyCfg").addEventListener("click", async () => {
  await navigator.clipboard.writeText(document.getElementById("mcpSnippet").textContent);
  document.getElementById("btnCopyCfg").textContent = T.copied;
  setTimeout(() => { document.getElementById("btnCopyCfg").textContent = T.copy_cfg; }, 1500);
});
document.getElementById("btnSignOut").addEventListener("click", () => { setToken(""); refreshDash(); });
refreshDash();
"""


_DASH_HTML_CACHE: dict[str, str] = {}


def build_dash_html(lang: Lang) -> str:
    """Render /dash, cached per language (static per deploy)."""
    cached = _DASH_HTML_CACHE.get(lang)
    if cached is None:
        cached = _render_dash_html(lang)
        _DASH_HTML_CACHE.clear()  # single-entry: keep only the latest language resident
        _DASH_HTML_CACHE[lang] = cached
    return cached


def _render_dash_html(lang: Lang) -> str:
    """Render the self-contained /dash user dashboard matching /admin's frontend."""
    t = _STRINGS[lang]
    alt_lang = "zh" if lang == "en" else "en"
    js = _DASH_JS.replace("__OAUTH_JS__", OAUTH_CLIENTS_JS).replace(
        "__STRINGS_JSON__", json.dumps(t, ensure_ascii=False)
    )
    js = (
        'try{localStorage.setItem("memit-lang","' + lang + '");}catch(e){}'
        'document.cookie="memit-lang=' + lang + '; Path=/; Max-Age=31536000; SameSite=Lax"'
        '+(location.protocol==="https:"?"; Secure":"");'
    ) + js
    esc = html.escape

    login_body = (
        '<form id="formLogin">'
        + render_field("loginEmail", t["email"], render_input("loginEmail", "email", extra=" required"))
        + render_field(
            "loginPassword",
            t["password"],
            render_input("loginPassword", "password", extra=" required"),
        )
        + "</form>"
    )
    login_sec = render_section(
        "section-login",
        "lock",
        t["login_title"],
        "",
        login_body,
        f'<button class="btn" type="submit" form="formLogin">{esc(t["sign_in"])}</button>',
        "msg-login",
        hidden=True,
    )

    reg_body = (
        '<form id="formRegister">'
        + render_field("regEmail", t["email"], render_input("regEmail", "email", extra=" required"))
        + render_field("regName", t["display_name"], render_input("regName"))
        + render_field(
            "regPassword",
            t["password"],
            render_input("regPassword", "password", extra=' required minlength="12"'),
            hint=t["password_hint"],
        )
        + "</form>"
    )
    reg_sec = render_section(
        "section-register",
        "user",
        t["register_title"],
        "",
        reg_body,
        f'<button class="btn" type="submit" form="formRegister">{esc(t["register_btn"])}</button>',
        "msg-register",
        hidden=True,
    )

    account_body = (
        '<p id="verifiedStatus" class="hint status-note" role="status"></p>'
        '<form id="formPassword">'
        + render_field(
            "curPassword", t["cur_pw"], render_input("curPassword", "password", extra=" required")
        )
        + render_field(
            "newPassword",
            t["new_pw"],
            render_input("newPassword", "password", extra=' required minlength="12"'),
            hint=t["password_hint"],
        )
        + "</form>"
    )
    account_sec = render_section(
        "section-account",
        "user",
        t["account_title"],
        "",
        account_body,
        f'<button class="btn" type="submit" form="formPassword">{esc(t["change_pw"])}</button>',
        "msg-account",
    )

    connect_body = (
        f'<div class="endpoint"><span class="ep-label">{esc(t["mcp_url"])}</span>'
        '<code id="mcpUrl"></code></div>'
        f'<div class="endpoint"><span class="ep-label">{esc(t["skill_url"])}</span>'
        '<code><a href="/download/skill.zip">/download/skill.zip</a></code></div>'
        + render_field("tokenName", t["token_name"], render_input("tokenName", ph="cursor / claude"))
        + '<pre id="mcpSnippet" class="hidden"></pre>'
        + '<div id="tokenList" class="item-list"></div>'
    )
    connect_sec = render_section(
        "section-connect",
        "plug",
        t["connect_title"],
        t["connect_desc"],
        connect_body,
        f'<button id="btnCopyCfg" class="btn-sec hidden" type="button">{esc(t["copy_cfg"])}</button>'
        f'<button id="btnGenToken" class="btn" type="button">{esc(t["gen_token"])}</button>',
        "msg-connect",
    )

    oauth_sec = render_oauth_clients_section(t)

    return f"""<!doctype html>
<html lang="{esc(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(t["title"])}</title>
{favicon_link()}
<style>{PAGE_STYLE}{ADMIN_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div class="brand">
      {brand_mark()}
      <h1>{esc(t["title"])}</h1>
    </div>
    <div class="top-actions">
      <a id="adminLink" class="icon-btn hidden" href="/admin?lang={esc(lang)}" aria-label="{esc(t["admin_link"])}" title="{esc(t["admin_link"])}">{svg_icon("shield")}</a>
      <a class="icon-btn" href="/" aria-label="{esc(t["back_home"])}" title="{esc(t["back_home"])}">{svg_icon("home")}</a>
      <a class="icon-btn" href="/dash?lang={alt_lang}" aria-label="{esc(t["lang_switch"])}" title="{esc(t["lang_switch"])}">{svg_icon("globe")}</a>
      <button id="btnSignOut" class="icon-btn hidden" type="button" aria-label="{esc(t["sign_out"])}" title="{esc(t["sign_out"])}">{svg_icon("logout")}</button>
    </div>
  </header>
  <p id="welcomeLine" class="welcome hidden" role="status"></p>
  <div id="layout" class="layout solo">
    <main class="content">
      {login_sec}
      {reg_sec}
      <div id="dashSections" class="hidden" style="display:contents">
        {account_sec}
        {connect_sec}
        {oauth_sec}
      </div>
    </main>
  </div>
  {page_footer(lang)}
</div>
<script>{js}</script>
</body>
</html>"""
