"""Lightweight zero-build /admin setup wizard and settings SPA.

Served at GET /admin. Guides new deployments through WordPress-style initial
setup (admin creation -> LLM configuration & connection test -> site security
-> MCP token generation) and lets signed-in admins update settings in D1.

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
        "title": "Memit Admin & Setup",
        "subtitle": "Configure your Memit instance without editing wrangler.jsonc or GitHub Variables.",
        "lang_switch": "中文",
        "step1": "1. Admin Account",
        "step2": "2. LLM Reviewer",
        "step3": "3. Site & Access",
        "step4": "4. Connect AI",
        "login_title": "Admin Sign In",
        "login_desc": "This instance is already initialized. Sign in with an admin account to manage settings.",
        "setup_desc": "Create the first administrator account. Once created, public setup locks automatically.",
        "email": "Email",
        "display_name": "Display Name",
        "password": "Password (min 12 chars)",
        "create_admin": "Create Admin & Continue",
        "sign_in": "Sign In",
        "sign_out": "Sign Out",
        "llm_title": "LLM Content Reviewer (OpenAI-Compatible)",
        "llm_desc": "Choose a preset or enter any OpenAI-compatible base URL, model, and API key.",
        "llm_preset": "Provider Preset",
        "llm_custom": "Custom OpenAI-Compatible",
        "base_url": "LLM Base URL",
        "model": "LLM Model",
        "api_key": "LLM API Key",
        "api_key_ph": "Enter new key (leave blank to keep existing)",
        "secret_badge": "Cloudflare Secret active (fallback until overridden in D1)",
        "db_badge": "Saved in D1 database",
        "none_badge": "Not configured yet",
        "test_conn": "Test Connection",
        "save_next": "Save & Continue",
        "site_title": "Site & Security Settings",
        "site_desc": "Control user registration, canonical domain, and email ingestion allowlist.",
        "allow_reg": "Allow self-registration (POST /api/v1/auth/register & OIDC auto-provisioning)",
        "public_url": "Public Base URL (optional)",
        "email_senders": "Allowed Email Senders (comma-separated, e.g. @example.com)",
        "adv_summary": "Advanced: Outbound Email (JMAP), Token Secret, Password Policy & OIDC",
        "email_token_secret": "Email Token Signing Secret (MEMIT_EMAIL_TOKEN_SECRET)",
        "jmap_url": "JMAP Session URL",
        "jmap_user": "JMAP Username",
        "jmap_pass": "JMAP Password",
        "jmap_from": "JMAP From Email (optional)",
        "pw_min_len": "Min Password Length (12-128)",
        "bootstrap_admins": "Bootstrap Admin Emails (comma-separated, optional)",
        "force_https": "Force HTTPS Redirect",
        "oidc_issuer": "OIDC Issuer URL",
        "oidc_audience": "OIDC Audience",
        "oidc_jwks": "OIDC JWKS URL (optional)",
        "oidc_algs": "OIDC Algorithms (comma-separated)",
        "oidc_actor_claim": "OIDC Actor Claim",
        "oidc_roles_claim": "OIDC Roles Claim",
        "oidc_provider": "OIDC Provider Name",
        "done_title": "Ready to Connect AI",
        "done_desc": "Your Memit instance is configured. Generate an MCP token and paste it into your AI client.",
        "mcp_url": "MCP Endpoint",
        "skill_url": "Agent Skill Package",
        "token_name": "Token Name",
        "gen_token": "Generate Personal MCP Token",
        "copy_cfg": "Copy MCP Client Config",
        "copied": "Copied!",
        "back_home": "Back to Home",
        "skip": "Skip for now",
    },
    "zh": {
        "title": "Memit 管理与初始化向导",
        "subtitle": "无需修改 wrangler.jsonc 或 GitHub 环境变量，直接在网页完成全套配置。",
        "lang_switch": "English",
        "step1": "1. 管理员账号",
        "step2": "2. 审核模型 (LLM)",
        "step3": "3. 站点与权限",
        "step4": "4. 接入 AI",
        "login_title": "管理员登录",
        "login_desc": "当前实例已完成初始化，请使用管理员账号登录后修改配置。",
        "setup_desc": "创建首个管理员账号。创建完成后，公开安装向导会自动锁定以防止被抢注。",
        "email": "邮箱",
        "display_name": "显示名称",
        "password": "密码（至少 12 位）",
        "create_admin": "创建管理员并下一步",
        "sign_in": "登录",
        "sign_out": "退出登录",
        "llm_title": "内容审核模型（兼容 OpenAI API）",
        "llm_desc": "可直接选择预设，或填写任意兼容 OpenAI 接口的地址、模型与 Key。",
        "llm_preset": "服务商预设",
        "llm_custom": "自定义 OpenAI 兼容接口",
        "base_url": "接口地址 (LLM_BASE_URL)",
        "model": "模型名称 (LLM_MODEL)",
        "api_key": "API Key (LLM_API_KEY)",
        "api_key_ph": "输入新 Key（留空则保持当前已配置值）",
        "secret_badge": "已通过 Cloudflare Secret 配置（D1 未覆盖时生效）",
        "db_badge": "已保存至 D1 数据库",
        "none_badge": "尚未配置",
        "test_conn": "测试连通性",
        "save_next": "保存并下一步",
        "site_title": "站点与安全设置",
        "site_desc": "配置是否开放自助注册、自定义域名及邮件入库发件人白名单。",
        "allow_reg": "允许自助注册（建议个人私有实例关闭此项）",
        "public_url": "公开访问域名（可选，绑定自定义域名时填写）",
        "email_senders": "允许入库的发件人/域名（英文逗号分隔，如 @motofans.club）",
        "adv_summary": "高阶配置：邮件发信 (JMAP)、签名密钥、密码策略与 OIDC",
        "email_token_secret": "邮件链接签名密钥 (MEMIT_EMAIL_TOKEN_SECRET)",
        "jmap_url": "JMAP Session 地址",
        "jmap_user": "JMAP 用户名",
        "jmap_pass": "JMAP 密码",
        "jmap_from": "JMAP 发件人邮箱（可选）",
        "pw_min_len": "最小密码长度 (12-128)",
        "bootstrap_admins": "预设管理员邮箱（英文逗号分隔，可选）",
        "force_https": "强制 HTTPS 重定向",
        "oidc_issuer": "OIDC Issuer 地址",
        "oidc_audience": "OIDC Audience",
        "oidc_jwks": "OIDC JWKS 地址（可选）",
        "oidc_algs": "OIDC 签名算法（英文逗号分隔）",
        "oidc_actor_claim": "OIDC Actor Claim",
        "oidc_roles_claim": "OIDC Roles Claim",
        "oidc_provider": "OIDC Provider 名称",
        "done_title": "配置完成，可以接入 AI 了",
        "done_desc": "点击下方按钮生成一个个人 MCP Token，将配置粘贴到 Claude / Cursor / Codex 即可开始使用。",
        "mcp_url": "MCP 接入地址",
        "skill_url": "Agent Skill 下载",
        "token_name": "Token 名称",
        "gen_token": "生成个人 MCP Token",
        "copy_cfg": "复制 MCP 客户端配置",
        "copied": "已复制！",
        "back_home": "返回首页",
        "skip": "跳过此步",
    },
}

_ADMIN_CSS = """
:root{--bg:#f7f5f0;--card:#ffffff;--ink:#1b1d1e;--muted:#64696e;--line:#e2ddd3;--accent:#0f766e;--accent-2:#115e59;--ok:#15803d;--err:#b91c1c;--warn:#b45309;}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;background:var(--bg);color:var(--ink);line-height:1.55}
.wrap{max-width:780px;margin:32px auto;padding:0 18px 48px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:20px}
h1{margin:0;font-size:1.55rem;letter-spacing:-.02em}
.sub{margin:4px 0 0;color:var(--muted);font-size:.92rem}
.top-actions{display:flex;gap:8px;align-items:center;flex-shrink:0}
.btn-ghost{background:transparent;border:1px solid var(--line);color:var(--ink);padding:6px 12px;border-radius:8px;cursor:pointer;text-decoration:none;font-size:.85rem}
.btn-ghost:hover{border-color:var(--ink)}
.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:18px}
.step{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px;font-size:.84rem;color:var(--muted);cursor:pointer;text-align:center;font-weight:500}
.step.active{border-color:var(--accent);color:var(--accent);background:#f0fdfa;font-weight:600}
.step.done{border-color:#bbf7d0;color:var(--ok)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px;box-shadow:0 2px 10px rgba(0,0,0,.03)}
.card h2{margin:0 0 6px;font-size:1.2rem}
.card p.desc{margin:0 0 18px;color:var(--muted);font-size:.9rem}
label{display:block;font-size:.85rem;font-weight:600;margin:12px 0 5px}
input[type=text],input[type=email],input[type=password],input[type=url],select{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;font-size:.94rem;background:#fff}
input:focus,select:focus{outline:none;border-color:var(--accent)}
.switch-row{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:14px 0;font-size:.92rem;font-weight:500;cursor:pointer}
.switch{position:relative;display:inline-block;width:44px;height:24px;flex-shrink:0}
.switch input{opacity:0;width:0;height:0}
.slider{position:absolute;inset:0;background:#d1d5db;border-radius:999px;transition:.2s}
.slider:before{content:"";position:absolute;height:18px;width:18px;left:3px;bottom:3px;background:#fff;border-radius:50%;transition:.2s}
.switch input:checked+.slider{background:var(--accent)}
.switch input:checked+.slider:before{transform:translateX(20px)}
.presets{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}
.pill{background:#f3f4f6;border:1px solid var(--line);border-radius:999px;padding:4px 11px;font-size:.8rem;cursor:pointer}
.pill:hover{border-color:var(--accent);color:var(--accent)}
.row-actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:20px;align-items:center}
.btn{background:var(--accent);color:#fff;border:none;padding:10px 18px;border-radius:8px;font-size:.92rem;font-weight:600;cursor:pointer}
.btn:hover{background:var(--accent-2)}
.btn-sec{background:#fff;color:var(--ink);border:1px solid var(--line);padding:10px 16px;border-radius:8px;font-size:.9rem;cursor:pointer}
.btn-sec:hover{border-color:var(--ink)}
.badge{display:inline-block;padding:3px 9px;border-radius:999px;font-size:.78rem;margin-left:6px;background:#f3f4f6;color:var(--muted)}
.badge.ok{background:#dcfce7;color:var(--ok)}
.badge.warn{background:#fef3c7;color:var(--warn)}
.msg{margin-top:14px;padding:10px 12px;border-radius:8px;font-size:.88rem;display:none}
.msg.ok{display:block;background:#dcfce7;color:var(--ok)}
.msg.err{display:block;background:#fee2e2;color:var(--err)}
pre{background:#18181b;color:#f4f4f5;padding:14px;border-radius:10px;overflow-x:auto;font-size:.82rem;line-height:1.45}
.hidden{display:none}
@media(max-width:640px){.steps{grid-template-columns:repeat(2,1fr)}}
"""


def build_admin_html(lang: Lang) -> str:
    """Render the self-contained /admin setup wizard & settings SPA."""
    t = _STRINGS[lang]
    alt_lang = "zh" if lang == "en" else "en"
    t_json = json.dumps(t, ensure_ascii=False)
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
    <div>
      <h1>{html.escape(t["title"])}</h1>
      <p class="sub">{html.escape(t["subtitle"])}</p>
    </div>
    <div class="top-actions">
      <a class="btn-ghost" href="/">{html.escape(t["back_home"])}</a>
      <a class="btn-ghost" href="/admin?lang={alt_lang}">{html.escape(t["lang_switch"])}</a>
      <button id="btnSignOut" class="btn-ghost hidden" type="button">{html.escape(t["sign_out"])}</button>
    </div>
  </header>

  <div id="stepBar" class="steps">
    <div class="step" data-step="1">{html.escape(t["step1"])}</div>
    <div class="step" data-step="2">{html.escape(t["step2"])}</div>
    <div class="step" data-step="3">{html.escape(t["step3"])}</div>
    <div class="step" data-step="4">{html.escape(t["step4"])}</div>
  </div>

  <div id="panelLogin" class="card hidden">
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
    <div id="msgLogin" class="msg"></div>
  </div>

  <div id="panelStep1" class="card hidden">
    <h2>{html.escape(t["step1"])}</h2>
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
    <div id="msgStep1" class="msg"></div>
  </div>

  <div id="panelStep2" class="card hidden">
    <h2>{html.escape(t["llm_title"])}</h2>
    <p class="desc">{html.escape(t["llm_desc"])}</p>
    <label>{html.escape(t["llm_preset"])}</label>
    <select id="llmPreset">
      <option value="">{html.escape(t["llm_custom"])}</option>
      <option value="https://api.openai.com/v1|gpt-4o-mini">OpenAI (gpt-4o-mini)</option>
      <option value="https://api.deepseek.com/v1|deepseek-chat">DeepSeek (deepseek-chat)</option>
      <option value="https://openrouter.ai/api/v1|openai/gpt-4o-mini">OpenRouter (openai/gpt-4o-mini)</option>
      <option value="https://api.siliconflow.cn/v1|Qwen/Qwen2.5-72B-Instruct">SiliconFlow (Qwen2.5-72B)</option>
    </select>
    <label>{html.escape(t["base_url"])}</label>
    <input id="llmBaseUrl" type="url" placeholder="https://api.openai.com/v1">
    <label>{html.escape(t["model"])}</label>
    <input id="llmModel" type="text" placeholder="gpt-4o-mini">
    <label>{html.escape(t["api_key"])} <span id="keyBadge" class="badge"></span></label>
    <input id="llmApiKey" type="password" placeholder="{html.escape(t["api_key_ph"])}">
    <div class="row-actions">
      <button id="btnTestLlm" class="btn-sec" type="button">{html.escape(t["test_conn"])}</button>
      <button id="btnSaveLlm" class="btn" type="button">{html.escape(t["save_next"])}</button>
      <button id="btnSkipLlm" class="btn-ghost" type="button">{html.escape(t["skip"])}</button>
    </div>
    <div id="msgStep2" class="msg"></div>
  </div>

  <div id="panelStep3" class="card hidden">
    <h2>{html.escape(t["site_title"])}</h2>
    <p class="desc">{html.escape(t["site_desc"])}</p>
    <label class="switch-row">
      <span>{html.escape(t["allow_reg"])}</span>
      <span class="switch"><input id="allowReg" type="checkbox"><span class="slider"></span></span>
    </label>
    <label>{html.escape(t["public_url"])}</label>
    <input id="publicBaseUrl" type="url" placeholder="https://wiki.example.com">
    <label>{html.escape(t["email_senders"])}</label>
    <input id="emailSenders" type="text" placeholder="@example.com">
    <details style="margin-top:16px;border-top:1px solid var(--line);padding-top:12px">
      <summary style="cursor:pointer;font-weight:600;font-size:.9rem">{html.escape(t["adv_summary"])}</summary>
      <label>{html.escape(t["email_token_secret"])} <span id="emailSecretBadge" class="badge"></span></label>
      <input id="emailTokenSecret" type="password" placeholder="{html.escape(t["api_key_ph"])}">
      <label>{html.escape(t["jmap_url"])}</label>
      <input id="jmapUrl" type="url" placeholder="https://api.fastmail.com/jmap/session">
      <label>{html.escape(t["jmap_user"])}</label>
      <input id="jmapUser" type="text">
      <label>{html.escape(t["jmap_pass"])} <span id="jmapPassBadge" class="badge"></span></label>
      <input id="jmapPass" type="password" placeholder="{html.escape(t["api_key_ph"])}">
      <label>{html.escape(t["jmap_from"])}</label>
      <input id="jmapFrom" type="email">
      <label>{html.escape(t["pw_min_len"])}</label>
      <select id="pwMinLen">
        <option value="12">12</option>
        <option value="14">14</option>
        <option value="16">16</option>
        <option value="20">20</option>
        <option value="24">24</option>
        <option value="32">32</option>
      </select>
      <label>{html.escape(t["bootstrap_admins"])}</label>
      <input id="bootstrapAdmins" type="text">
      <label class="switch-row">
        <span>{html.escape(t["force_https"])}</span>
        <span class="switch"><input id="forceHttps" type="checkbox"><span class="slider"></span></span>
      </label>
      <label>{html.escape(t["oidc_issuer"])}</label>
      <input id="oidcIssuer" type="url">
      <label>{html.escape(t["oidc_audience"])}</label>
      <input id="oidcAudience" type="text">
      <label>{html.escape(t["oidc_jwks"])}</label>
      <input id="oidcJwks" type="url">
      <label>{html.escape(t["oidc_algs"])}</label>
      <select id="oidcAlgs">
        <option value="RS256,ES256,PS256">RS256,ES256,PS256</option>
        <option value="RS256">RS256</option>
        <option value="ES256">ES256</option>
        <option value="PS256">PS256</option>
      </select>
      <label>{html.escape(t["oidc_actor_claim"])}</label>
      <input id="oidcActorClaim" type="text" placeholder="sub">
      <label>{html.escape(t["oidc_roles_claim"])}</label>
      <input id="oidcRolesClaim" type="text" placeholder="groups">
      <label>{html.escape(t["oidc_provider"])}</label>
      <input id="oidcProvider" type="text" placeholder="oidc">
    </details>
    <div class="row-actions">
      <button id="btnSaveSite" class="btn" type="button">{html.escape(t["save_next"])}</button>
    </div>
    <div id="msgStep3" class="msg"></div>
  </div>

  <div id="panelStep4" class="card hidden">
    <h2>{html.escape(t["done_title"])}</h2>
    <p class="desc">{html.escape(t["done_desc"])}</p>
    <p><strong>{html.escape(t["mcp_url"])}:</strong> <code id="mcpUrl"></code></p>
    <p><strong>{html.escape(t["skill_url"])}:</strong> <a id="skillLink" href="/download/skill.zip">/download/skill.zip</a></p>
    <label>{html.escape(t["token_name"])}</label>
    <input id="tokenName" type="text" value="admin-mcp">
    <div class="row-actions">
      <button id="btnGenToken" class="btn" type="button">{html.escape(t["gen_token"])}</button>
      <button id="btnCopyCfg" class="btn-sec hidden" type="button">{html.escape(t["copy_cfg"])}</button>
    </div>
    <pre id="mcpSnippet" class="hidden"></pre>
    <div id="msgStep4" class="msg"></div>
  </div>
</div>
<script>
const T = {t_json};
const TOKEN_KEY = "memit_admin_session_token";
let state = {{ step: 1, setupLocked: false, isAdmin: false, settings: null }};

function val(id) {{ return (document.getElementById(id).value || "").trim(); }}
function getToken() {{ return localStorage.getItem(TOKEN_KEY) || ""; }}
function setToken(v) {{ if (v) localStorage.setItem(TOKEN_KEY, v); else localStorage.removeItem(TOKEN_KEY); }}
function showMsg(id, ok, text) {{
  const el = document.getElementById(id);
  el.className = "msg " + (ok ? "ok" : "err");
  el.textContent = text;
}}
async function api(path, opts = {{}}) {{
  const headers = Object.assign({{ "Content-Type": "application/json" }}, opts.headers || {{}});
  const tok = getToken();
  if (tok) headers["Authorization"] = "Bearer " + tok;
  const res = await fetch(path, Object.assign({{}}, opts, {{ headers }}));
  const data = await res.json().catch(() => ({{}}));
  if (!res.ok) throw new Error(data.detail || data.error || ("HTTP " + res.status));
  return data;
}}
function renderPanels() {{
  ["panelLogin","panelStep1","panelStep2","panelStep3","panelStep4"].forEach(id => document.getElementById(id).classList.add("hidden"));
  document.getElementById("btnSignOut").classList.toggle("hidden", !getToken());
  document.querySelectorAll(".step").forEach(el => {{
    const n = Number(el.dataset.step);
    el.classList.toggle("active", state.isAdmin && n === state.step || (!state.setupLocked && n === state.step));
    el.classList.toggle("done", (n === 1 && state.setupLocked) || (state.settings && n === 2 && state.settings.llm_api_key_configured));
  }});
  if (state.setupLocked && !state.isAdmin) {{
    document.getElementById("panelLogin").classList.remove("hidden");
    return;
  }}
  document.getElementById("panelStep" + state.step).classList.remove("hidden");
}}
async function loadSettings() {{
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
  const setBadge = (elId, src, masked) => {{
    const b = document.getElementById(elId);
    if (src === "secret") {{ b.className = "badge ok"; b.textContent = T.secret_badge; }}
    else if (src === "database") {{ b.className = "badge ok"; b.textContent = T.db_badge + " (" + masked + ")"; }}
    else {{ b.className = "badge warn"; b.textContent = T.none_badge; }}
  }};
  setBadge("keyBadge", s.llm_api_key_source, s.llm_api_key_masked);
  setBadge("emailSecretBadge", s.memit_email_token_secret_source, s.memit_email_token_secret_masked);
  setBadge("jmapPassBadge", s.jmap_password_source, s.jmap_password_masked);
}}
async function refresh() {{
  const boot = await api("/api/v1/admin/bootstrap-status");
  state.setupLocked = Boolean(boot.setup_locked);
  state.isAdmin = Boolean(boot.is_admin);
  if (state.isAdmin) {{
    await loadSettings();
    if (state.step === 1 && state.setupLocked) state.step = 2;
  }} else if (!state.setupLocked) {{
    state.step = 1;
  }}
  renderPanels();
}}
document.querySelectorAll(".step").forEach(el => el.addEventListener("click", () => {{
  const n = Number(el.dataset.step);
  if (!state.isAdmin && state.setupLocked) return;
  if (!state.isAdmin && n > 1) return;
  if (state.setupLocked && n === 1) return;
  state.step = n;
  renderPanels();
}}));
document.getElementById("llmPreset").addEventListener("change", e => {{
  const v = e.target.value;
  if (!v) return;
  const parts = v.split("|");
  document.getElementById("llmBaseUrl").value = parts[0];
  document.getElementById("llmModel").value = parts[1];
}});
document.getElementById("btnSignOut").addEventListener("click", () => {{ setToken(""); state.isAdmin = false; state.settings = null; refresh(); }});
document.getElementById("formLogin").addEventListener("submit", async e => {{
  e.preventDefault();
  try {{
    const r = await api("/api/v1/auth/login", {{ method: "POST", body: JSON.stringify({{
      email: val("loginEmail"),
      password: document.getElementById("loginPassword").value
    }}) }});
    setToken(r.access_token);
    await refresh();
  }} catch (err) {{ showMsg("msgLogin", false, err.message); }}
}});
document.getElementById("formSetupAdmin").addEventListener("submit", async e => {{
  e.preventDefault();
  try {{
    const r = await api("/api/v1/admin/setup/register", {{ method: "POST", body: JSON.stringify({{
      email: val("setupEmail"),
      display_name: val("setupName"),
      password: document.getElementById("setupPassword").value
    }}) }});
    setToken(r.access_token);
    state.step = 2;
    await refresh();
  }} catch (err) {{ showMsg("msgStep1", false, err.message); }}
}});
document.getElementById("btnTestLlm").addEventListener("click", async () => {{
  try {{
    const r = await api("/api/v1/admin/settings/test-llm", {{ method: "POST", body: JSON.stringify({{
      llm_base_url: val("llmBaseUrl"),
      llm_model: val("llmModel"),
      llm_api_key: val("llmApiKey")
    }}) }});
    showMsg("msgStep2", Boolean(r.ok), r.message || (r.ok ? "OK" : "Failed"));
  }} catch (err) {{ showMsg("msgStep2", false, err.message); }}
}});
document.getElementById("btnSaveLlm").addEventListener("click", async () => {{
  try {{
    const body = {{
      llm_base_url: val("llmBaseUrl"),
      llm_model: val("llmModel")
    }};
    const k = val("llmApiKey");
    if (k) body.llm_api_key = k;
    await api("/api/v1/admin/settings", {{ method: "PUT", body: JSON.stringify(body) }});
    document.getElementById("llmApiKey").value = "";
    state.step = 3;
    await refresh();
  }} catch (err) {{ showMsg("msgStep2", false, err.message); }}
}});
document.getElementById("btnSkipLlm").addEventListener("click", () => {{ state.step = 3; renderPanels(); }});
document.getElementById("btnSaveSite").addEventListener("click", async () => {{
  try {{
    const body = {{
      allow_self_registration: document.getElementById("allowReg").checked,
      public_base_url: val("publicBaseUrl"),
      email_allowed_senders: val("emailSenders"),
      jmap_session_url: val("jmapUrl"),
      jmap_username: val("jmapUser"),
      jmap_from_email: val("jmapFrom"),
      password_min_length: val("pwMinLen"),
      bootstrap_admin_emails: val("bootstrapAdmins"),
      force_https_redirect: document.getElementById("forceHttps").checked,
      oidc_issuer: val("oidcIssuer"),
      oidc_audience: val("oidcAudience"),
      oidc_jwks_url: val("oidcJwks"),
      oidc_algorithms: val("oidcAlgs"),
      oidc_actor_claim: val("oidcActorClaim"),
      oidc_roles_claim: val("oidcRolesClaim"),
      oidc_provider_name: val("oidcProvider")
    }};
    const es = val("emailTokenSecret");
    if (es) body.memit_email_token_secret = es;
    const jp = val("jmapPass");
    if (jp) body.jmap_password = jp;
    await api("/api/v1/admin/settings", {{ method: "PUT", body: JSON.stringify(body) }});
    document.getElementById("emailTokenSecret").value = "";
    document.getElementById("jmapPass").value = "";
    state.step = 4;
    await refresh();
  }} catch (err) {{ showMsg("msgStep3", false, err.message); }}
}});
document.getElementById("btnGenToken").addEventListener("click", async () => {{
  try {{
    const r = await api("/api/v1/users/me/tokens", {{ method: "POST", body: JSON.stringify({{
      name: val("tokenName") || "admin-mcp"
    }}) }});
    const mcpUrl = document.getElementById("mcpUrl").textContent || (location.origin + "/mcp");
    const cfg = JSON.stringify({{ mcpServers: {{ memit: {{ url: mcpUrl, headers: {{ Authorization: "Bearer " + r.token }} }} }} }}, null, 2);
    const pre = document.getElementById("mcpSnippet");
    pre.textContent = cfg;
    pre.classList.remove("hidden");
    document.getElementById("btnCopyCfg").classList.remove("hidden");
    showMsg("msgStep4", true, "Token: " + r.token);
  }} catch (err) {{ showMsg("msgStep4", false, err.message); }}
}});
document.getElementById("btnCopyCfg").addEventListener("click", async () => {{
  await navigator.clipboard.writeText(document.getElementById("mcpSnippet").textContent);
  document.getElementById("btnCopyCfg").textContent = T.copied;
}});
refresh();
</script>
</body>
</html>"""
