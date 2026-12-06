"""Lightweight zero-build /admin settings page.

Served at GET /admin. A single scrolling page of small, clearly-headed
sections (no numbered wizard). New deployments create the first admin
(atomic bootstrap, no email verification); signed-in admins manage all
runtime settings in D1.

# [PLANS]: 8. Provide a WordPress-style /admin setup wizard and settings SPA.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The LLM endpoint and model are configurable through an OpenAI-compatible interface.
"""

from __future__ import annotations

import html
import json
from typing import Literal

Lang = Literal["en", "zh"]

_STRINGS: dict[Lang, dict[str, str]] = {
    "en": {
        "title": "Memit Admin",
        "subtitle": "Set up this Memit instance in the browser, no config files to edit.",
        "lang_switch": "中文",
        "optional": "Optional",
        "saved": "Saved.",
        "login_title": "Admin Sign In",
        "login_desc": "This instance is already initialized. Sign in with an admin account to manage settings.",
        "setup_title": "Admin Account",
        "setup_desc": "Create the first administrator account. No email verification needed; it works right away. Once created, public setup locks automatically, so no one else can take over this instance.",
        "email": "Email",
        "display_name": "Display Name",
        "password": "Password (min 12 chars)",
        "create_admin": "Create Admin",
        "sign_in": "Sign In",
        "sign_out": "Sign Out",
        "llm_title": "LLM Reviewer",
        "llm_desc": "Enter your OpenAI-compatible base URL, model, and API key.",
        "base_url": "LLM Base URL",
        "model": "LLM Model",
        "api_key": "LLM API Key",
        "api_key_ph": "Enter new key (leave blank to keep existing)",
        "secret_badge": "Cloudflare Secret active (fallback until overridden in D1)",
        "db_badge": "Saved in D1 database",
        "none_badge": "Not configured yet",
        "test_conn": "Test Connection",
        "save": "Save",
        "access_title": "Registration & Access",
        "access_desc": "Who can register, and which senders can mail content in.",
        "allow_reg": "Allow self-registration (recommended off for a private instance)",
        "public_url": "Public Base URL",
        "email_senders": "Allowed Email Senders (comma-separated, e.g. @example.com)",
        "email_title": "Outbound Email",
        "email_desc": "Sends verification and password reset emails.",
        "email_token_secret": "Email Token Signing Secret (MEMIT_EMAIL_TOKEN_SECRET)",
        "jmap_url": "JMAP Session URL",
        "jmap_user": "JMAP Username",
        "jmap_pass": "JMAP Password",
        "jmap_from": "JMAP From Email",
        "security_title": "Password & Security",
        "security_desc": "Password rules and transport.",
        "pw_min_len": "Min Password Length (12-128)",
        "bootstrap_admins": "Bootstrap Admin Emails (comma-separated)",
        "force_https": "Force HTTPS Redirect",
        "oidc_title": "Sign-in (OIDC)",
        "oidc_desc": "Only needed if you sign in with an identity provider. Otherwise leave this whole section alone.",
        "oidc_issuer": "OIDC Issuer URL",
        "oidc_audience": "OIDC Audience",
        "oidc_jwks": "OIDC JWKS URL",
        "oidc_algs": "OIDC Algorithms (comma-separated)",
        "oidc_actor_claim": "OIDC Actor Claim",
        "oidc_roles_claim": "OIDC Roles Claim",
        "oidc_provider": "OIDC Provider Name",
        "connect_title": "Connect AI",
        "connect_desc": "Generate a personal MCP token and paste the config into your AI client.",
        "mcp_url": "MCP Endpoint",
        "skill_url": "Agent Skill Package",
        "token_name": "Token Name",
        "gen_token": "Generate Personal MCP Token",
        "copy_cfg": "Copy MCP Client Config",
        "copied": "Copied!",
        "back_home": "Back to Home",
    },
    "zh": {
        "title": "Memit 管理",
        "subtitle": "在浏览器里完成 memit 的初始化，不用改配置文件。",
        "lang_switch": "English",
        "optional": "可选",
        "saved": "已保存。",
        "login_title": "管理员登录",
        "login_desc": "当前实例已完成初始化，请使用管理员账号登录后修改配置。",
        "setup_title": "管理员账号",
        "setup_desc": "创建首个管理员账号。不用验证邮箱，建好就能用；创建完成后公开安装向导自动锁定，防止别人抢注。",
        "email": "邮箱",
        "display_name": "显示名称",
        "password": "密码（至少 12 位）",
        "create_admin": "创建管理员",
        "sign_in": "登录",
        "sign_out": "退出登录",
        "llm_title": "审核模型",
        "llm_desc": "填写任意兼容 OpenAI 接口的地址、模型与 Key。",
        "base_url": "接口地址 (LLM_BASE_URL)",
        "model": "模型名称 (LLM_MODEL)",
        "api_key": "API Key (LLM_API_KEY)",
        "api_key_ph": "输入新 Key（留空则保持当前已配置值）",
        "secret_badge": "已通过 Cloudflare Secret 配置（D1 未覆盖时生效）",
        "db_badge": "已保存至 D1 数据库",
        "none_badge": "尚未配置",
        "test_conn": "测试连通性",
        "save": "保存",
        "access_title": "注册与访问",
        "access_desc": "谁能注册，哪些发件人能把内容发进来。",
        "allow_reg": "允许自助注册（建议个人私有实例关闭此项）",
        "public_url": "公开访问域名",
        "email_senders": "允许入库的发件人/域名（英文逗号分隔，如 @motofans.club）",
        "email_title": "邮件发信",
        "email_desc": "用来发验证邮件和密码重置邮件。",
        "email_token_secret": "邮件链接签名密钥 (MEMIT_EMAIL_TOKEN_SECRET)",
        "jmap_url": "JMAP Session 地址",
        "jmap_user": "JMAP 用户名",
        "jmap_pass": "JMAP 密码",
        "jmap_from": "JMAP 发件人邮箱",
        "security_title": "密码与安全",
        "security_desc": "密码规则和传输安全。",
        "pw_min_len": "最小密码长度 (12-128)",
        "bootstrap_admins": "预设管理员邮箱（英文逗号分隔）",
        "force_https": "强制 HTTPS 重定向",
        "oidc_title": "登录（OIDC）",
        "oidc_desc": "只有用身份提供方登录时才需要，不用就可以整个留空。",
        "oidc_issuer": "OIDC Issuer 地址",
        "oidc_audience": "OIDC Audience",
        "oidc_jwks": "OIDC JWKS 地址",
        "oidc_algs": "OIDC 签名算法（英文逗号分隔）",
        "oidc_actor_claim": "OIDC Actor Claim",
        "oidc_roles_claim": "OIDC Roles Claim",
        "oidc_provider": "OIDC Provider 名称",
        "connect_title": "接入 AI",
        "connect_desc": "生成一个个人 MCP Token，把配置粘贴到 Claude / Cursor / Codex 就能用。",
        "mcp_url": "MCP 接入地址",
        "skill_url": "Agent Skill 下载",
        "token_name": "Token 名称",
        "gen_token": "生成个人 MCP Token",
        "copy_cfg": "复制 MCP 客户端配置",
        "copied": "已复制！",
        "back_home": "返回首页",
    },
}

_ADMIN_CSS = """
:root {
  --paper: #fafaf7; --surface: #ffffff; --line: #e7e5e0;
  --ink: #17171a; --muted: #71717a;
  --accent: #2f4bd7; --accent-hover: #2740b8; --accent-soft: #e9edfd;
  --ok: #15803d; --err: #b91c1c; --warn: #b45309;
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #121214; --surface: #1c1c1f; --line: #2c2c31;
    --ink: #f4f4f2; --muted: #9a9a94;
    --accent: #8ea2f8; --accent-hover: #a9b8fa; --accent-soft: #232946;
    --ok: #4ade80; --err: #f87171; --warn: #fbbf24;
  }
}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;background:var(--paper);color:var(--ink);line-height:1.6;font-size:1rem}
.wrap{max-width:780px;margin:32px auto;padding:0 16px 48px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:24px}
.head-text{min-width:0}
h1{margin:0;font-size:1.5rem;line-height:1.33;letter-spacing:-.02em;text-wrap:balance}
.sub{margin:4px 0 0;color:var(--muted);font-size:.875rem;line-height:1.43;text-wrap:pretty}
.top-actions{display:flex;gap:8px;align-items:center;flex-shrink:0}
.btn-ghost{background:transparent;border:1px solid var(--line);color:var(--ink);padding:8px 12px;border-radius:8px;cursor:pointer;text-decoration:none;font-size:.875rem;line-height:1.43}
.btn-ghost:hover{border-color:var(--ink)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:24px;box-shadow:0 2px 10px rgba(0,0,0,.03);margin-bottom:16px}
.card h2{margin:0 0 6px;font-size:1.125rem;line-height:1.56;text-wrap:balance}
.card p.desc{margin:0 0 16px;color:var(--muted);font-size:.875rem;line-height:1.43;text-wrap:pretty}
label{display:block;font-size:.875rem;line-height:1.43;font-weight:600;margin:16px 0 8px}
.opt{display:inline-block;padding:2px 8px;border:1px solid var(--line);border-radius:999px;font-size:.75rem;line-height:1.33;font-weight:500;color:var(--muted);margin-left:6px;vertical-align:1px}
input[type=text],input[type=email],input[type=password],input[type=url],input[type=number],select{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;font-size:1rem;line-height:1.5;background:var(--surface);color:var(--ink)}
input:focus,select:focus{outline:none;border-color:var(--accent)}
input:focus-visible,select:focus-visible,button:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.switch-row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:16px 0;font-size:1rem;line-height:1.5;font-weight:500;cursor:pointer}
.switch-row>span:first-child{flex:1;min-width:0}
.switch{position:relative;display:inline-block;width:44px;height:24px;flex-shrink:0}
.switch input{opacity:0;width:0;height:0}
.slider{position:absolute;inset:0;background:#d1d5db;border-radius:999px;transition:.2s}
.slider:before{content:"";position:absolute;height:18px;width:18px;left:3px;bottom:3px;background:#fff;border-radius:50%;transition:.2s}
.switch input:checked+.slider{background:var(--accent)}
.switch input:checked+.slider:before{transform:translateX(20px)}
.row-actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:24px;align-items:center}
.btn{background:var(--accent);color:#fff;border:none;padding:8px 12px;border-radius:8px;font-size:1rem;line-height:1.5;font-weight:600;cursor:pointer}
.btn:hover{background:var(--accent-hover)}
.btn-sec{background:var(--surface);color:var(--ink);border:1px solid var(--line);padding:8px 12px;border-radius:8px;font-size:.875rem;line-height:1.43;cursor:pointer}
.btn-sec:hover{border-color:var(--ink)}
.badge{display:inline-block;padding:3px 9px;border-radius:999px;font-size:.75rem;line-height:1.33;margin-left:6px;background:#f3f4f6;color:var(--muted)}
.badge.ok{background:#dcfce7;color:var(--ok)}
.badge.warn{background:#fef3c7;color:var(--warn)}
.msg{margin-top:16px;padding:10px 12px;border-radius:8px;font-size:.875rem;line-height:1.43;display:none}
.msg.ok{display:block;background:#dcfce7;color:var(--ok)}
.msg.err{display:block;background:#fee2e2;color:var(--err)}
pre{background:var(--surface);color:var(--ink);border:1px solid var(--line);padding:14px;border-radius:10px;overflow-x:auto;font-size:.875rem;line-height:1.43}
.hidden{display:none}
@media(max-width:640px){
  header{flex-direction:column;align-items:stretch;gap:12px}
  .top-actions{flex-wrap:wrap}
  .card{padding:16px}
  .wrap{margin:24px auto;padding:0 16px 40px}
}
@media (prefers-reduced-motion: reduce) {
  .slider,.slider:before{transition:none}
}
"""

_ADMIN_JS = """
const T = __STRINGS_JSON__;
const TOKEN_KEY = "memit_admin_session_token";
let state = { setupLocked: false, isAdmin: false, settings: null };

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
  if (!res.ok) throw new Error(data.detail || data.error || ("HTTP " + res.status));
  return data;
}
function renderSections() {
  const showSetup = !state.setupLocked && !state.isAdmin;
  const showLogin = state.setupLocked && !state.isAdmin;
  document.getElementById("section-setup").classList.toggle("hidden", !showSetup);
  document.getElementById("section-login").classList.toggle("hidden", !showLogin);
  document.getElementById("settings").classList.toggle("hidden", !state.isAdmin);
  document.getElementById("btnSignOut").classList.toggle("hidden", !getToken());
}
async function loadSettings() {
  const s = await api("/api/v1/admin/settings");
  state.settings = s;
  document.getElementById("llmBaseUrl").value = s.llm_base_url || "";
  document.getElementById("llmModel").value = s.llm_model || "";
  document.getElementById("allowReg").checked = Boolean(s.allow_self_registration);
  document.getElementById("publicBaseUrl").value = s.public_base_url || "";
  document.getElementById("emailSenders").value = s.email_allowed_senders || "";
  document.getElementById("jmapUrl").value = s.jmap_session_url || "";
  document.getElementById("jmapUser").value = s.jmap_username || "";
  document.getElementById("jmapFrom").value = s.jmap_from_email || "";
  document.getElementById("pwMinLen").value = String(s.password_min_length || 12);
  document.getElementById("bootstrapAdmins").value = s.bootstrap_admin_emails || "";
  document.getElementById("forceHttps").checked = Boolean(s.force_https_redirect);
  document.getElementById("oidcIssuer").value = s.oidc_issuer || "";
  document.getElementById("oidcAudience").value = s.oidc_audience || "";
  document.getElementById("oidcJwks").value = s.oidc_jwks_url || "";
  document.getElementById("oidcAlgs").value = s.oidc_algorithms || "RS256,ES256,PS256";
  document.getElementById("oidcActorClaim").value = s.oidc_actor_claim || "sub";
  document.getElementById("oidcRolesClaim").value = s.oidc_roles_claim || "groups";
  document.getElementById("oidcProvider").value = s.oidc_provider_name || "oidc";
  document.getElementById("mcpUrl").textContent = s.mcp_endpoint || (location.origin + "/mcp");
  const setBadge = (elId, src, masked) => {
    const b = document.getElementById(elId);
    if (src === "secret") { b.className = "badge ok"; b.textContent = T.secret_badge; }
    else if (src === "database") { b.className = "badge ok"; b.textContent = T.db_badge + " (" + masked + ")"; }
    else { b.className = "badge warn"; b.textContent = T.none_badge; }
  };
  setBadge("keyBadge", s.llm_api_key_source, s.llm_api_key_masked);
  setBadge("emailSecretBadge", s.memit_email_token_secret_source, s.memit_email_token_secret_masked);
  setBadge("jmapPassBadge", s.jmap_password_source, s.jmap_password_masked);
}
async function refresh() {
  const boot = await api("/api/v1/admin/bootstrap-status");
  state.setupLocked = Boolean(boot.setup_locked);
  state.isAdmin = Boolean(boot.is_admin);
  if (state.isAdmin) {
    await loadSettings();
  }
  renderSections();
}
async function saveSection(msgId, body, clearIds) {
  try {
    await api("/api/v1/admin/settings", { method: "PUT", body: JSON.stringify(body) });
    (clearIds || []).forEach(id => { document.getElementById(id).value = ""; });
    await refresh();
    showMsg(msgId, true, T.saved);
  } catch (err) { showMsg(msgId, false, err.message); }
}
document.getElementById("btnSignOut").addEventListener("click", () => { setToken(""); state.isAdmin = false; state.settings = null; refresh(); });
document.getElementById("formLogin").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/v1/auth/login", { method: "POST", body: JSON.stringify({
      email: val("loginEmail"),
      password: document.getElementById("loginPassword").value
    }) });
    setToken(r.access_token);
    await refresh();
  } catch (err) { showMsg("msg-login", false, err.message); }
});
document.getElementById("formSetupAdmin").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/v1/admin/setup/register", { method: "POST", body: JSON.stringify({
      email: val("setupEmail"),
      display_name: val("setupName"),
      password: document.getElementById("setupPassword").value
    }) });
    setToken(r.access_token);
    await refresh();
  } catch (err) { showMsg("msg-setup", false, err.message); }
});
document.getElementById("btnTestLlm").addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/admin/settings/test-llm", { method: "POST", body: JSON.stringify({
      llm_base_url: val("llmBaseUrl"),
      llm_model: val("llmModel"),
      llm_api_key: val("llmApiKey")
    }) });
    showMsg("msg-llm", Boolean(r.ok), r.message || (r.ok ? "OK" : "Failed"));
  } catch (err) { showMsg("msg-llm", false, err.message); }
});
document.getElementById("btnSaveLlm").addEventListener("click", async () => {
  const body = { llm_base_url: val("llmBaseUrl"), llm_model: val("llmModel") };
  const k = val("llmApiKey");
  if (k) body.llm_api_key = k;
  await saveSection("msg-llm", body, ["llmApiKey"]);
});
document.getElementById("btnSaveAccess").addEventListener("click", async () => {
  await saveSection("msg-access", {
    allow_self_registration: document.getElementById("allowReg").checked,
    public_base_url: val("publicBaseUrl"),
    email_allowed_senders: val("emailSenders")
  });
});
document.getElementById("btnSaveEmail").addEventListener("click", async () => {
  const body = {
    jmap_session_url: val("jmapUrl"),
    jmap_username: val("jmapUser"),
    jmap_from_email: val("jmapFrom")
  };
  const es = val("emailTokenSecret");
  if (es) body.memit_email_token_secret = es;
  const jp = val("jmapPass");
  if (jp) body.jmap_password = jp;
  await saveSection("msg-email", body, ["emailTokenSecret", "jmapPass"]);
});
document.getElementById("btnSaveSecurity").addEventListener("click", async () => {
  await saveSection("msg-security", {
    password_min_length: val("pwMinLen"),
    bootstrap_admin_emails: val("bootstrapAdmins"),
    force_https_redirect: document.getElementById("forceHttps").checked
  });
});
document.getElementById("btnSaveOidc").addEventListener("click", async () => {
  await saveSection("msg-oidc", {
    oidc_issuer: val("oidcIssuer"),
    oidc_audience: val("oidcAudience"),
    oidc_jwks_url: val("oidcJwks"),
    oidc_algorithms: val("oidcAlgs"),
    oidc_actor_claim: val("oidcActorClaim"),
    oidc_roles_claim: val("oidcRolesClaim"),
    oidc_provider_name: val("oidcProvider")
  });
});
document.getElementById("btnGenToken").addEventListener("click", async () => {
  try {
    const r = await api("/api/v1/users/me/tokens", { method: "POST", body: JSON.stringify({
      name: val("tokenName") || "admin-mcp"
    }) });
    const mcpUrl = document.getElementById("mcpUrl").textContent || (location.origin + "/mcp");
    const cfg = JSON.stringify({ mcpServers: { memit: { url: mcpUrl, headers: { Authorization: "Bearer " + r.token } } } }, null, 2);
    const pre = document.getElementById("mcpSnippet");
    pre.textContent = cfg;
    pre.classList.remove("hidden");
    document.getElementById("btnCopyCfg").classList.remove("hidden");
    showMsg("msg-connect", true, "Token: " + r.token);
  } catch (err) { showMsg("msg-connect", false, err.message); }
});
document.getElementById("btnCopyCfg").addEventListener("click", async () => {
  await navigator.clipboard.writeText(document.getElementById("mcpSnippet").textContent);
  document.getElementById("btnCopyCfg").textContent = T.copied;
});
refresh();
"""


def build_admin_html(lang: Lang) -> str:
    """Render the self-contained /admin settings page."""
    t = _STRINGS[lang]
    alt_lang = "zh" if lang == "en" else "en"
    opt = f' <span class="opt">{html.escape(t["optional"])}</span>'
    js = _ADMIN_JS.replace("__STRINGS_JSON__", json.dumps(t, ensure_ascii=False))
    return f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(t["title"])}</title>
<style>{_ADMIN_CSS}</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="head-text">
      <h1>{html.escape(t["title"])}</h1>
      <p class="sub">{html.escape(t["subtitle"])}</p>
    </div>
    <div class="top-actions">
      <a class="btn-ghost" href="/">{html.escape(t["back_home"])}</a>
      <a class="btn-ghost" href="/admin?lang={alt_lang}">{html.escape(t["lang_switch"])}</a>
      <button id="btnSignOut" class="btn-ghost hidden" type="button">{html.escape(t["sign_out"])}</button>
    </div>
  </header>

  <section id="section-setup" class="card hidden">
    <h2>{html.escape(t["setup_title"])}</h2>
    <p class="desc">{html.escape(t["setup_desc"])}</p>
    <form id="formSetupAdmin">
      <label>{html.escape(t["email"])}</label>
      <input id="setupEmail" type="email" required placeholder="admin@example.com">
      <label>{html.escape(t["display_name"])}</label>
      <input id="setupName" type="text" required placeholder="Admin">
      <label>{html.escape(t["password"])}</label>
      <input id="setupPassword" type="password" required minlength="12">
      <div class="row-actions">
        <button class="btn" type="submit">{html.escape(t["create_admin"])}</button>
      </div>
    </form>
    <div id="msg-setup" class="msg"></div>
  </section>

  <section id="section-login" class="card hidden">
    <h2>{html.escape(t["login_title"])}</h2>
    <p class="desc">{html.escape(t["login_desc"])}</p>
    <form id="formLogin">
      <label>{html.escape(t["email"])}</label>
      <input id="loginEmail" type="email" required>
      <label>{html.escape(t["password"])}</label>
      <input id="loginPassword" type="password" required>
      <div class="row-actions">
        <button class="btn" type="submit">{html.escape(t["sign_in"])}</button>
      </div>
    </form>
    <div id="msg-login" class="msg"></div>
  </section>

  <div id="settings" class="hidden">
    <section id="section-llm" class="card">
      <h2>{html.escape(t["llm_title"])}</h2>
      <p class="desc">{html.escape(t["llm_desc"])}</p>
      <label>{html.escape(t["base_url"])}</label>
      <input id="llmBaseUrl" type="url" placeholder="https://api.openai.com/v1">
      <label>{html.escape(t["model"])}</label>
      <input id="llmModel" type="text" placeholder="gpt-4o-mini">
      <label>{html.escape(t["api_key"])}{opt} <span id="keyBadge" class="badge"></span></label>
      <input id="llmApiKey" type="password" placeholder="{html.escape(t["api_key_ph"])}">
      <div class="row-actions">
        <button id="btnTestLlm" class="btn-sec" type="button">{html.escape(t["test_conn"])}</button>
        <button id="btnSaveLlm" class="btn" type="button">{html.escape(t["save"])}</button>
      </div>
      <div id="msg-llm" class="msg"></div>
    </section>

    <section id="section-access" class="card">
      <h2>{html.escape(t["access_title"])}</h2>
      <p class="desc">{html.escape(t["access_desc"])}</p>
      <label class="switch-row">
        <span>{html.escape(t["allow_reg"])}</span>
        <span class="switch"><input id="allowReg" type="checkbox"><span class="slider"></span></span>
      </label>
      <label>{html.escape(t["public_url"])}{opt}</label>
      <input id="publicBaseUrl" type="url" placeholder="https://wiki.example.com">
      <label>{html.escape(t["email_senders"])}</label>
      <input id="emailSenders" type="text" placeholder="@example.com">
      <div class="row-actions">
        <button id="btnSaveAccess" class="btn" type="button">{html.escape(t["save"])}</button>
      </div>
      <div id="msg-access" class="msg"></div>
    </section>

    <section id="section-email" class="card">
      <h2>{html.escape(t["email_title"])}</h2>
      <p class="desc">{html.escape(t["email_desc"])}</p>
      <label>{html.escape(t["jmap_url"])}</label>
      <input id="jmapUrl" type="url" placeholder="https://api.fastmail.com/jmap/session">
      <label>{html.escape(t["jmap_user"])}</label>
      <input id="jmapUser" type="text">
      <label>{html.escape(t["jmap_pass"])}{opt} <span id="jmapPassBadge" class="badge"></span></label>
      <input id="jmapPass" type="password" placeholder="{html.escape(t["api_key_ph"])}">
      <label>{html.escape(t["jmap_from"])}{opt}</label>
      <input id="jmapFrom" type="email">
      <label>{html.escape(t["email_token_secret"])}{opt} <span id="emailSecretBadge" class="badge"></span></label>
      <input id="emailTokenSecret" type="password" placeholder="{html.escape(t["api_key_ph"])}">
      <div class="row-actions">
        <button id="btnSaveEmail" class="btn" type="button">{html.escape(t["save"])}</button>
      </div>
      <div id="msg-email" class="msg"></div>
    </section>

    <section id="section-security" class="card">
      <h2>{html.escape(t["security_title"])}</h2>
      <p class="desc">{html.escape(t["security_desc"])}</p>
      <label>{html.escape(t["pw_min_len"])}{opt}</label>
      <input id="pwMinLen" type="number" min="12" max="128" placeholder="12">
      <label>{html.escape(t["bootstrap_admins"])}{opt}</label>
      <input id="bootstrapAdmins" type="text">
      <label class="switch-row">
        <span>{html.escape(t["force_https"])}</span>
        <span class="switch"><input id="forceHttps" type="checkbox"><span class="slider"></span></span>
      </label>
      <div class="row-actions">
        <button id="btnSaveSecurity" class="btn" type="button">{html.escape(t["save"])}</button>
      </div>
      <div id="msg-security" class="msg"></div>
    </section>

    <section id="section-oidc" class="card">
      <h2>{html.escape(t["oidc_title"])} <span class="opt">{html.escape(t["optional"])}</span></h2>
      <p class="desc">{html.escape(t["oidc_desc"])}</p>
      <label>{html.escape(t["oidc_issuer"])}</label>
      <input id="oidcIssuer" type="url">
      <label>{html.escape(t["oidc_audience"])}</label>
      <input id="oidcAudience" type="text">
      <label>{html.escape(t["oidc_jwks"])}{opt}</label>
      <input id="oidcJwks" type="url">
      <label>{html.escape(t["oidc_algs"])}{opt}</label>
      <select id="oidcAlgs">
        <option value="RS256,ES256,PS256">RS256,ES256,PS256</option>
        <option value="RS256">RS256</option>
        <option value="ES256">ES256</option>
        <option value="PS256">PS256</option>
      </select>
      <label>{html.escape(t["oidc_actor_claim"])}{opt}</label>
      <input id="oidcActorClaim" type="text" placeholder="sub">
      <label>{html.escape(t["oidc_roles_claim"])}{opt}</label>
      <input id="oidcRolesClaim" type="text" placeholder="groups">
      <label>{html.escape(t["oidc_provider"])}{opt}</label>
      <input id="oidcProvider" type="text" placeholder="oidc">
      <div class="row-actions">
        <button id="btnSaveOidc" class="btn" type="button">{html.escape(t["save"])}</button>
      </div>
      <div id="msg-oidc" class="msg"></div>
    </section>

    <section id="section-connect" class="card">
      <h2>{html.escape(t["connect_title"])}</h2>
      <p class="desc">{html.escape(t["connect_desc"])}</p>
      <p><strong>{html.escape(t["mcp_url"])}:</strong> <code id="mcpUrl"></code></p>
      <p><strong>{html.escape(t["skill_url"])}:</strong> <a id="skillLink" href="/download/skill.zip">/download/skill.zip</a></p>
      <label>{html.escape(t["token_name"])}</label>
      <input id="tokenName" type="text" value="admin-mcp">
      <div class="row-actions">
        <button id="btnGenToken" class="btn" type="button">{html.escape(t["gen_token"])}</button>
        <button id="btnCopyCfg" class="btn-sec hidden" type="button">{html.escape(t["copy_cfg"])}</button>
      </div>
      <pre id="mcpSnippet" class="hidden"></pre>
      <div id="msg-connect" class="msg"></div>
    </section>
  </div>
</div>
<script>{js}</script>
</body>
</html>"""
