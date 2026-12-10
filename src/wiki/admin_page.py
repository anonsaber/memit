"""Lightweight zero-build /admin settings page.

Served at GET /admin. A settings page with a section rail on desktop
that becomes a single-row scrolling strip on mobile; each small section
saves on its own. New deployments create the first admin (atomic
bootstrap, no email verification); signed-in admins manage all runtime
settings in D1. Visual tokens come from wiki.page_style, shared with
the auth and health pages.

# [PLANS]: 8. Provide a WordPress-style /admin setup wizard and settings SPA.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The LLM endpoint and model are configurable through an OpenAI-compatible interface.
"""

from __future__ import annotations

import html
import json
from typing import Literal

from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, page_footer, svg_icon

Lang = Literal["en", "zh"]

_STRINGS: dict[Lang, dict[str, str]] = {
    "en": {
        "title": "Memit Admin",
        "welcome": "Welcome, ",
        "lang_switch": "Switch language",
        "optional": "Optional",
        "saved": "Saved.",
        "login_title": "Admin Sign In",
        "setup_title": "Admin Account",
        "setup_desc": "If BOOTSTRAP_ADMIN_EMAILS is set, you must use an email listed there. No email verification needed; it works right away. Once created, public setup locks automatically, so no one else can take over this instance.",
        "email": "Email",
        "display_name": "Display Name",
        "password": "Password",
        "password_hint": "At least 12 characters.",
        "create_admin": "Create Admin",
        "sign_in": "Sign In",
        "sign_out": "Sign Out",
        "llm_title": "LLM Reviewer",
        "llm_desc": "OpenAI-compatible.",
        "base_url": "Base URL",
        "model": "Model",
        "api_key": "API Key",
        "api_key_ph": "Enter new key (leave blank to keep existing)",
        "secret_status": "Currently using the Cloudflare Secret value. Fill in to override.",
        "db_status": "Currently using the value saved here. Fill in a new one to replace it.",
        "none_status": "Not configured",
        "test_conn": "Test Connection",
        "testing_conn": "Testing...",
        "save": "Save",
        "access_title": "Registration & Access",
        "allow_reg": "Allow self-registration",
        "allow_reg_desc": "Recommended off for a private instance.",
        "public_url": "Public Base URL",
        "email_senders": "Allowed Email Senders",
        "senders_hint": "Comma-separated, e.g. @example.com",
        "email_title": "Outbound Email",
        "email_desc": "Sends verification and password reset emails.",
        "email_token_secret": "Email Token Signing Secret",
        "jmap_url": "JMAP Session URL",
        "jmap_user": "JMAP Username",
        "jmap_pass": "JMAP Password",
        "jmap_from": "JMAP From Email",
        "security_title": "Password & Security",
        "pw_min_len": "Min Password Length",
        "pw_min_hint": "12-128",
        "force_https": "Force HTTPS Redirect",
        "force_https_desc": "Send http visits to https.",
        "https_off_title": "Turn off Force HTTPS Redirect?",
        "https_off_desc": "HTTP visits will no longer be redirected to HTTPS.",
        "reg_on_title": "Turn on self-registration?",
        "reg_on_desc": "Anyone will be able to register an account on this instance. A private instance should normally keep this off.",
        "reg_on_confirm": "Turn on",
        "confirm_prompt": "Type yes to confirm.",
        "confirm_word": "yes",
        "https_off_confirm": "Turn off",
        "cancel": "Cancel",
        "oidc_title": "Sign-in (OIDC)",
        "oidc_desc": "Only needed if you sign in with an identity provider. Otherwise leave this whole section alone.",
        "oidc_issuer": "OIDC Issuer URL",
        "oidc_audience": "OIDC Audience",
        "oidc_jwks": "OIDC JWKS URL",
        "oidc_algs": "OIDC Algorithms",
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
        "copy": "Copy",
        "copied": "Copied",
        "revoke": "Revoke",
        "oauth_title": "Cloud MCP OAuth Clients",
        "oauth_desc": "Create Client ID & Client Secret for Cloud MCP clients such as Gemini.",
        "client_name": "Client Name",
        "redirect_uris": "Redirect URI(s)",
        "redirect_hint": "Paste the Redirect URI from Gemini / Cloud MCP (one per line or comma-separated).",
        "create_oauth": "Create OAuth Client",
        "client_id": "Client ID",
        "client_secret": "Client Secret (shown once)",
        "no_oauth": "No active OAuth clients.",
        "back_home": "Back to Home",
    },
    "zh": {
        "title": "Memit 管理",
        "welcome": "欢迎你，",
        "lang_switch": "切换语言",
        "optional": "可选",
        "saved": "已保存。",
        "login_title": "管理员登录",
        "setup_title": "管理员账号",
        "setup_desc": "若已设置 BOOTSTRAP_ADMIN_EMAILS，必须使用其中填写的邮箱。不用验证邮箱，建好就能用；创建完成后公开安装向导自动锁定，防止别人抢注。",
        "email": "邮箱",
        "display_name": "显示名称",
        "password": "密码",
        "password_hint": "至少 12 位。",
        "create_admin": "创建管理员",
        "sign_in": "登录",
        "sign_out": "退出登录",
        "llm_title": "审核模型",
        "llm_desc": "兼容 OpenAI 接口。",
        "base_url": "接口地址",
        "model": "模型名称",
        "api_key": "API Key",
        "api_key_ph": "输入新 Key（留空则保持当前已配置值）",
        "secret_status": "当前使用 Cloudflare Secret 中配置的，可填写覆盖",
        "db_status": "当前使用这里保存的，可填写新的覆盖。",
        "none_status": "未配置",
        "test_conn": "测试连通性",
        "testing_conn": "正在检测...",
        "save": "保存",
        "access_title": "注册与访问",
        "allow_reg": "允许自助注册",
        "allow_reg_desc": "个人私有实例建议关闭。",
        "public_url": "公开访问域名",
        "email_senders": "允许入库的发件人/域名",
        "senders_hint": "英文逗号分隔，如 @motofans.club",
        "email_title": "邮件发信",
        "email_desc": "用来发验证邮件和密码重置邮件。",
        "email_token_secret": "邮件链接签名密钥",
        "jmap_url": "JMAP Session 地址",
        "jmap_user": "JMAP 用户名",
        "jmap_pass": "JMAP 密码",
        "jmap_from": "JMAP 发件人邮箱",
        "security_title": "密码与安全",
        "pw_min_len": "最小密码长度",
        "pw_min_hint": "12-128",
        "force_https": "强制 HTTPS 重定向",
        "force_https_desc": "用 http 访问时自动跳到 https。",
        "https_off_title": "关闭强制 HTTPS 重定向？",
        "https_off_desc": "关闭后，用 http 访问时不会再自动跳到 https。",
        "reg_on_title": "打开自助注册？",
        "reg_on_desc": "打开后，任何人都能在这个实例上注册账号。个人私有实例一般应该关着。",
        "reg_on_confirm": "打开",
        "confirm_prompt": "输入“确认”后继续。",
        "confirm_word": "确认",
        "https_off_confirm": "关闭",
        "cancel": "取消",
        "oidc_title": "登录（OIDC）",
        "oidc_desc": "只有用身份提供方登录时才需要，不用就可以整个留空。",
        "oidc_issuer": "OIDC Issuer 地址",
        "oidc_audience": "OIDC Audience",
        "oidc_jwks": "OIDC JWKS 地址",
        "oidc_algs": "OIDC 签名算法",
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
        "copy": "复制",
        "copied": "已复制！",
        "revoke": "吊销",
        "oauth_title": "Cloud MCP OAuth 客户端",
        "oauth_desc": "为 Gemini 等支持 OAuth 的 Cloud MCP 客户端生成独立的 Client ID 与 Client Secret。",
        "client_name": "客户端名称",
        "redirect_uris": "重定向网址（Redirect URI）",
        "redirect_hint": "粘贴 Gemini 等客户端复制出来的重定向网址（支持换行或逗号分隔多个）。",
        "create_oauth": "创建 OAuth 客户端",
        "client_id": "客户端 ID（Client ID）",
        "client_secret": "客户端密钥（Client Secret，仅展示一次）",
        "no_oauth": "暂无有效 OAuth 客户端。",
        "back_home": "返回首页",
    },
}

def _icon(name: str) -> str:
    """Section header icon chip, using the shared IconMCP icons."""
    return f'<span class="sec-icon" aria-hidden="true">{svg_icon(name)}</span>'


ADMIN_CSS = """
.wrap{max-width:800px;margin:0 auto;padding:48px 24px 0;min-height:100dvh;display:flex;flex-direction:column}
header.top{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:8px}
.brand{display:flex;align-items:center;gap:16px;min-width:0;flex:1}
.brand>div{min-width:0}
h1{margin:0;text-wrap:balance;overflow-wrap:anywhere}
.welcome{margin:0 0 32px;color:var(--muted);font-size:.9375rem;line-height:1.53;word-break:break-word}
.welcome.hidden{margin:0}
.top-actions{display:flex;gap:8px;align-items:center;flex-shrink:0;margin-left:auto}
.layout{display:grid;grid-template-columns:minmax(0,1fr);gap:24px;align-items:start;margin-top:32px;flex:1}
.layout.solo{grid-template-columns:minmax(0,560px);justify-content:center;align-items:center;margin-top:0;padding:32px 0}
.content{min-width:0;display:flex;flex-direction:column;gap:24px}
section.card{padding:32px;scroll-margin-block-start:88px;animation:memit-rise 400ms var(--ease) both}
@keyframes memit-rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.sec-head{display:flex;gap:16px;align-items:center;margin-bottom:24px}
section.card.has-desc .sec-head{margin-bottom:12px}
.sec-icon{
  --chip:var(--accent);
  display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
  width:44px;height:44px;border-radius:12px;
  background:color-mix(in srgb,var(--chip) 13%,var(--surface));
  color:var(--chip);
}
.sec-icon svg{display:block;width:22px;height:22px}
#section-llm .sec-icon{--chip:#2f4bd7}
#section-access .sec-icon{--chip:#0e7490}
#section-email .sec-icon{--chip:#b45309}
#section-security .sec-icon{--chip:#15803d}
#section-oidc .sec-icon{--chip:#7c3aed}
#section-connect .sec-icon{--chip:#db2777}
#section-oauth .sec-icon{--chip:#c2410c}
#section-account .sec-icon{--chip:#0e7490}
#section-setup .sec-icon,#section-login .sec-icon,#section-register .sec-icon{--chip:#2f4bd7}
@media (prefers-color-scheme:dark){
  #section-llm .sec-icon{--chip:#8ea2f8}
  #section-access .sec-icon{--chip:#67e8f9}
  #section-email .sec-icon{--chip:#fbbf24}
  #section-security .sec-icon{--chip:#4ade80}
  #section-oidc .sec-icon{--chip:#c4b5fd}
  #section-connect .sec-icon{--chip:#f9a8d4}
  #section-oauth .sec-icon{--chip:#fdba74}
  #section-account .sec-icon{--chip:#67e8f9}
  #section-setup .sec-icon,#section-login .sec-icon,#section-register .sec-icon{--chip:#8ea2f8}
}
.sec-head h2{
  margin:0;font-size:1.125rem;line-height:1.4;font-weight:600;
  display:flex;align-items:center;gap:8px;flex-wrap:wrap;text-wrap:balance;
}
.sec-desc{margin:0 0 24px;color:var(--muted);font-size:.875rem;line-height:1.57;text-wrap:pretty}
.status-note{margin:0 0 8px}
.status-note:empty{display:none}
.status-note.ok{color:var(--ok-text)}
.status-note.warn{color:var(--warn-text)}
.switch-row{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--surface-2);
  cursor:pointer;transition:border-color 150ms var(--ease);
}
@media (hover:hover){.switch-row:hover{border-color:var(--line-strong)}}
.switch-text{min-width:0}
.switch-title{display:block;font-size:.9375rem;line-height:1.47;font-weight:500}
.switch-desc{display:block;margin-top:4px;font-size:.8125rem;line-height:1.54;color:var(--muted)}
.switch{position:relative;display:inline-block;width:48px;height:28px;flex-shrink:0}
.switch input{position:absolute;opacity:0;width:100%;height:100%;margin:0;cursor:pointer}
.slider{position:absolute;inset:0;background:var(--line-strong);border-radius:999px;transition:background-color 150ms var(--ease);pointer-events:none}
.slider::before{
  content:"";position:absolute;height:22px;width:22px;left:3px;bottom:3px;
  background:#fff;border-radius:50%;box-shadow:0 1px 3px rgba(0,0,0,.25);
  transition:transform 150ms var(--ease);
}
.switch input:checked+.slider{background:var(--accent)}
.switch input:checked+.slider::before{transform:translateX(20px)}
.switch input:focus-visible+.slider{outline:2px solid var(--accent);outline-offset:2px}
.row-actions{
  display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:flex-end;
  margin-top:32px;padding-top:24px;border-top:1px solid var(--line);
}
.row-actions .spacer{margin-right:auto}
.endpoint{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:16px;border:1px solid var(--line);border-radius:12px;background:var(--surface-2);
}
.endpoint+.endpoint{margin-top:12px}
.endpoint .ep-label{font-size:.875rem;font-weight:500;flex-shrink:0}
.endpoint code{
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.8125rem;color:var(--muted);overflow-wrap:anywhere;text-align:right;min-width:0;
}
pre{
  margin:16px 0 0;background:var(--surface-2);color:var(--text);
  border:1px solid var(--line);padding:16px;border-radius:12px;
  overflow-x:auto;font-size:.8125rem;line-height:1.6;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
}
.modal-backdrop{
  position:fixed;inset:0;z-index:50;display:flex;align-items:center;justify-content:center;
  padding:20px 16px calc(20px + env(safe-area-inset-bottom));background:rgba(11,13,20,.5);
}
.modal{width:100%;max-width:448px;padding:32px}
.modal h2{margin:0;font-size:1.25rem;line-height:1.4;font-weight:600;text-wrap:balance}
.modal p{margin:12px 0 0;color:var(--muted);line-height:1.6;text-wrap:pretty}
.modal .field{margin-top:24px}
.modal-actions{display:flex;gap:12px;justify-content:flex-end;margin-top:24px}
.modal-actions .btn,.modal-actions .btn-sec{min-height:44px}
.btn:disabled,.btn-sec:disabled{opacity:.55;cursor:not-allowed}
textarea.mono{
  width:100%;padding:12px;border-radius:8px;border:1px solid var(--line-strong);
  background:var(--surface);color:var(--text);font-size:.875rem;line-height:1.57;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;resize:vertical;
  transition:border-color 150ms var(--ease),box-shadow 150ms var(--ease);
}
textarea.mono:hover{border-color:var(--faint)}
textarea.mono:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.item-list{margin-top:16px}
.item-row{
  display:flex;align-items:center;justify-content:space-between;gap:12px;
  padding:12px 0;border-top:1px solid var(--line);font-size:.875rem;
}
.item-row:first-child{border-top:0}
.item-meta{min-width:0;overflow-wrap:anywhere}
.btn-danger{
  padding:8px 12px;border:1px solid var(--err-text);border-radius:8px;flex-shrink:0;
  background:transparent;color:var(--err-text);cursor:pointer;font-size:.8125rem;font-weight:500;
  transition:background-color 150ms var(--ease),transform 150ms var(--ease);
}
.btn-danger:active{transform:scale(.98)}
@media (hover:hover){.btn-danger:hover{background:var(--err-bg)}}
.spin{
  display:inline-block;width:14px;height:14px;margin-right:8px;vertical-align:-2px;
  border:2px solid currentColor;border-right-color:transparent;border-radius:50%;
  animation:memit-spin .7s linear infinite;
}
@keyframes memit-spin{to{transform:rotate(360deg)}}
@media(max-width:820px){
  .wrap{padding:24px 16px 0}
  header.top{gap:12px}
  .brand{gap:12px}
  .welcome{margin-bottom:24px}
  .top-actions{flex-wrap:nowrap}
  .layout{gap:16px;margin-top:24px}
  .content{gap:16px}
  section.card{padding:24px;scroll-margin-block-start:20px}
  .sec-head{margin-bottom:20px}
  section.card.has-desc .sec-head{margin-bottom:12px}
  .sec-desc{margin-bottom:20px}
  .row-actions .btn,.row-actions .btn-sec{flex:1}
  .row-actions .spacer{margin-right:0}
  .endpoint{flex-direction:column;align-items:flex-start;gap:4px}
  .endpoint code{text-align:left}
}
"""

_ADMIN_JS = """
const T = __STRINGS_JSON__;
const TOKEN_KEY = "memit_admin_session_token";
let state = { setupLocked: false, isAdmin: false, settings: null, identity: "" };

function val(id) { return (document.getElementById(id).value || "").trim(); }
function getToken() { return localStorage.getItem(TOKEN_KEY) || ""; }
function setToken(v) { if (v) localStorage.setItem(TOKEN_KEY, v); else localStorage.removeItem(TOKEN_KEY); }
let toastTimer = null;
function showToast(ok, text) {
  const el = document.getElementById("adminToast");
  el.textContent = text;
  el.className = "toast show " + (ok ? "ok" : "err");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.classList.remove("show"); }, 3500);
}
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
  document.getElementById("layout").classList.toggle("solo", !state.isAdmin);
  document.getElementById("btnSignOut").classList.toggle("hidden", !(state.isAdmin && getToken()));
  const welcome = document.getElementById("welcomeLine");
  welcome.textContent = state.isAdmin && state.identity ? T.welcome + state.identity : "";
  welcome.classList.toggle("hidden", !(state.isAdmin && state.identity));
}
async function loadIdentity() {
  try {
    const me = await api("/api/v1/users/me");
    const email = (me.email || "").trim();
    const name = (me.display_name || "").trim();
    state.identity = name && email && name !== email ? name + " (" + email + ")" : (email || name);
  } catch (err) { state.identity = ""; }
}
async function loadSettings() {
  const s = await api("/api/v1/admin/settings");
  state.settings = s;
  const fields = {
    llmBaseUrl: s.llm_base_url, llmModel: s.llm_model,
    publicBaseUrl: s.public_base_url, emailSenders: s.email_allowed_senders,
    jmapUrl: s.jmap_session_url, jmapUser: s.jmap_username, jmapFrom: s.jmap_from_email,
    pwMinLen: String(s.password_min_length || 12),
    oidcIssuer: s.oidc_issuer, oidcAudience: s.oidc_audience, oidcJwks: s.oidc_jwks_url,
    oidcAlgs: s.oidc_algorithms || "RS256,ES256,PS256",
    oidcActorClaim: s.oidc_actor_claim || "sub", oidcRolesClaim: s.oidc_roles_claim || "groups",
    oidcProvider: s.oidc_provider_name || "oidc"
  };
  Object.entries(fields).forEach(([id, v]) => { document.getElementById(id).value = v || ""; });
  document.getElementById("allowReg").checked = Boolean(s.allow_self_registration);
  document.getElementById("forceHttps").checked = Boolean(s.force_https_redirect);
  document.getElementById("mcpUrl").textContent = s.mcp_endpoint || (location.origin + "/mcp");
  const setStatus = (elId, src) => {
    const b = document.getElementById(elId);
    if (src === "secret") { b.className = "hint status-note ok"; b.textContent = T.secret_status; }
    else if (src === "database") { b.className = "hint status-note ok"; b.textContent = T.db_status; }
    else { b.className = "hint status-note warn"; b.textContent = T.none_status; }
  };
  setStatus("keyStatus", s.llm_api_key_source);
  setStatus("emailSecretStatus", s.memit_email_token_secret_source);
  setStatus("jmapPassStatus", s.jmap_password_source);
}
async function refresh() {
  const boot = await api("/api/v1/admin/bootstrap-status");
  state.setupLocked = Boolean(boot.setup_locked);
  state.isAdmin = Boolean(boot.is_admin);
  if (state.isAdmin) {
    await loadSettings();
    await loadIdentity();
    await loadOauthClients();
  } else {
    setToken("");
    state.identity = "";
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
const confirmModal = document.getElementById("confirmModal");
const confirmInput = document.getElementById("confirmInput");
const confirmBtn = document.getElementById("btnConfirmAction");
let pendingToggle = null;
let pendingValue = false;
function closeConfirmModal() {
  confirmModal.classList.add("hidden");
  confirmInput.value = "";
  confirmBtn.disabled = true;
  if (pendingToggle) pendingToggle.focus();
  pendingToggle = null;
}
// Guard one direction of a toggle: moving it to guardedValue needs the
// typed confirmation word; moving it the other way applies at once.
function guardToggle(id, guardedValue, title, desc, confirmLabel) {
  const toggle = document.getElementById(id);
  toggle.addEventListener("change", () => {
    if (toggle.checked !== guardedValue) return;
    toggle.checked = !guardedValue;
    pendingToggle = toggle;
    pendingValue = guardedValue;
    document.getElementById("confirmTitle").textContent = title;
    document.getElementById("confirmDesc").textContent = desc;
    confirmBtn.textContent = confirmLabel;
    confirmInput.value = "";
    confirmBtn.disabled = true;
    confirmModal.classList.remove("hidden");
    confirmInput.focus();
  });
}
guardToggle("forceHttps", false, T.https_off_title, T.https_off_desc, T.https_off_confirm);
guardToggle("allowReg", true, T.reg_on_title, T.reg_on_desc, T.reg_on_confirm);
confirmInput.addEventListener("input", () => {
  confirmBtn.disabled = confirmInput.value !== T.confirm_word;
});
document.getElementById("formConfirm").addEventListener("submit", e => {
  e.preventDefault();
  if (confirmInput.value !== T.confirm_word || !pendingToggle) return;
  pendingToggle.checked = pendingValue;
  closeConfirmModal();
});
document.getElementById("btnCancelConfirm").addEventListener("click", closeConfirmModal);
confirmModal.addEventListener("click", e => { if (e.target === confirmModal) closeConfirmModal(); });
document.addEventListener("keydown", e => {
  if (confirmModal.classList.contains("hidden")) return;
  if (e.key === "Escape") closeConfirmModal();
  if (e.key === "Tab") {
    const focusable = Array.from(confirmModal.querySelectorAll("input,button:not(:disabled)"));
    const first = focusable[0], last = focusable[focusable.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
});
document.getElementById("btnSignOut").addEventListener("click", () => { setToken(""); state.isAdmin = false; state.settings = null; state.identity = ""; refresh(); });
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
  const btn = document.getElementById("btnTestLlm");
  if (btn.disabled) return;
  btn.disabled = true;
  btn.innerHTML = '<span class="spin" aria-hidden="true"></span>' + T.testing_conn;
  try {
    const r = await api("/api/v1/admin/settings/test-llm", { method: "POST", body: JSON.stringify({
      llm_base_url: val("llmBaseUrl"),
      llm_model: val("llmModel"),
      llm_api_key: val("llmApiKey")
    }) });
    showToast(Boolean(r.ok), r.message || (r.ok ? "OK" : "Failed"));
  } catch (err) { showToast(false, err.message); }
  finally {
    btn.disabled = false;
    btn.textContent = T.test_conn;
  }
});
function onSave(btnId, msgId, build, clearIds) {
  document.getElementById(btnId).addEventListener("click", async () => {
    const body = build();
    (clearIds || []).forEach(id => { if (val(id)) body[{
      llmApiKey: "llm_api_key", emailTokenSecret: "memit_email_token_secret", jmapPass: "jmap_password"
    }[id]] = val(id); });
    await saveSection(msgId, body, clearIds);
  });
}
onSave("btnSaveLlm", "msg-llm", () => ({ llm_base_url: val("llmBaseUrl"), llm_model: val("llmModel") }), ["llmApiKey"]);
onSave("btnSaveAccess", "msg-access", () => ({
  allow_self_registration: document.getElementById("allowReg").checked,
  public_base_url: val("publicBaseUrl"), email_allowed_senders: val("emailSenders")
}));
onSave("btnSaveEmail", "msg-email", () => ({
  jmap_session_url: val("jmapUrl"), jmap_username: val("jmapUser"), jmap_from_email: val("jmapFrom")
}), ["emailTokenSecret", "jmapPass"]);
onSave("btnSaveSecurity", "msg-security", () => ({
  password_min_length: val("pwMinLen"),
  force_https_redirect: document.getElementById("forceHttps").checked
}));
onSave("btnSaveOidc", "msg-oidc", () => ({
  oidc_issuer: val("oidcIssuer"), oidc_audience: val("oidcAudience"),
  oidc_jwks_url: val("oidcJwks"), oidc_algorithms: val("oidcAlgs"),
  oidc_actor_claim: val("oidcActorClaim"), oidc_roles_claim: val("oidcRolesClaim"),
  oidc_provider_name: val("oidcProvider")
}));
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
__OAUTH_JS__
refresh();
"""

OAUTH_CLIENTS_JS = """
function escHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" })[c]);
}
function copyText(id, btn) {
  navigator.clipboard.writeText(document.getElementById(id).textContent);
  const old = btn.textContent;
  btn.textContent = T.copied;
  setTimeout(() => { btn.textContent = old; }, 1500);
}
async function loadOauthClients() {
  const res = await api("/api/v1/users/me/oauth-clients");
  const box = document.getElementById("oauthList");
  const items = (res.clients || []).filter(x => !x.revoked_at);
  if (!items.length) { box.innerHTML = '<p class="hint">' + escHtml(T.no_oauth) + '</p>'; return; }
  box.innerHTML = "";
  for (const item of items) {
    const row = document.createElement("div");
    row.className = "item-row";
    const info = document.createElement("div");
    info.className = "item-meta";
    info.innerHTML = "<strong>" + escHtml(item.client_name) + "</strong> · <code>" + escHtml(item.client_id) + "</code><br><span class='hint'>" + escHtml(item.redirect_uris_text) + "</span>";
    const btn = document.createElement("button");
    btn.className = "btn-danger";
    btn.type = "button";
    btn.textContent = T.revoke;
    btn.onclick = async () => {
      await api("/api/v1/users/me/oauth-clients/" + encodeURIComponent(item.client_id), { method: "DELETE" });
      await loadOauthClients();
    };
    row.append(info, btn);
    box.appendChild(row);
  }
}
document.getElementById("formOauth").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const r = await api("/api/v1/users/me/oauth-clients", { method: "POST", body: JSON.stringify({
      client_name: val("oauthName"), redirect_uris_text: val("oauthUris")
    }) });
    document.getElementById("newClientId").textContent = r.client_id;
    document.getElementById("newClientSecret").textContent = r.client_secret;
    document.getElementById("oauthSnippet").classList.remove("hidden");
    document.getElementById("oauthName").value = "";
    document.getElementById("oauthUris").value = "";
    showMsg("msg-oauth", true, r.message || "OK");
    await loadOauthClients();
  } catch (err) { showMsg("msg-oauth", false, err.message); }
});
"""


def render_input(
    fid: str,
    kind: str = "text",
    ph: str = "",
    value: str = "",
    mono: bool = False,
    extra: str = "",
) -> str:
    """Render a form input matching the shared /admin & /dash style."""
    esc = html.escape
    cls = ' class="mono"' if mono else ""
    ph_attr = f' placeholder="{esc(ph)}"' if ph else ""
    val_attr = f' value="{esc(value)}"' if value else ""
    return f'<input id="{fid}" type="{kind}"{cls}{ph_attr}{val_attr}{extra}>'


def render_field(
    fid: str,
    label: str,
    control: str,
    optional_label: str = "",
    status: str = "",
    hint: str = "",
) -> str:
    """Render a labeled field block matching the shared /admin & /dash style."""
    esc = html.escape
    opt = f'<span class="opt">{esc(optional_label)}</span>' if optional_label else ""
    status_html = f'<p id="{status}" class="hint status-note" role="status"></p>' if status else ""
    hint_html = f'<p class="hint">{esc(hint)}</p>' if hint else ""
    return (
        f'<div class="field"><div class="label-row">'
        f'<label for="{fid}">{esc(label)}</label>{opt}</div>'
        f"{status_html}{control}{hint_html}</div>"
    )


def render_section(
    sid: str,
    icon: str,
    title: str,
    desc: str,
    body: str,
    actions: str,
    msg: str,
    optional_label: str = "",
    hidden: bool = False,
) -> str:
    """Render a card section matching the shared /admin & /dash style."""
    esc = html.escape
    opt = f'<span class="opt">{esc(optional_label)}</span>' if optional_label else ""
    desc_html = f'<p class="sec-desc">{esc(desc)}</p>' if desc else ""
    cls = "card has-desc" if desc else "card"
    if hidden:
        cls += " hidden"
    return (
        f'<section id="{sid}" class="{cls}"><div class="sec-head">{_icon(icon)}'
        f"<h2>{esc(title)}{opt}</h2></div>"
        f"{desc_html}{body}"
        f'<div class="row-actions">{actions}</div>'
        f'<div id="{msg}" class="msg" role="status"></div></section>'
    )


def render_oauth_clients_section(t: dict[str, str]) -> str:
    """Render the shared Cloud MCP OAuth Clients card for /admin and /dash."""
    esc = html.escape
    oauth_body = (
        '<form id="formOauth">'
        + render_field(
            "oauthName",
            t["client_name"],
            render_input("oauthName", ph="Gemini Cloud MCP", extra=" required"),
        )
        + render_field(
            "oauthUris",
            t["redirect_uris"],
            '<textarea id="oauthUris" class="mono" rows="2" '
            'placeholder="https://oauth-redirect.googleusercontent.com/r/..." required></textarea>',
            hint=t["redirect_hint"],
        )
        + "</form>"
        + '<div id="oauthSnippet" class="hidden">'
        + f'<div class="endpoint"><span class="ep-label">{esc(t["client_id"])}</span>'
        + f'<code id="newClientId"></code><button class="btn-sec" type="button" onclick="copyText(\'newClientId\', this)">{esc(t["copy"])}</button></div>'
        + f'<div class="endpoint"><span class="ep-label">{esc(t["client_secret"])}</span>'
        + f'<code id="newClientSecret"></code><button class="btn-sec" type="button" onclick="copyText(\'newClientSecret\', this)">{esc(t["copy"])}</button></div>'
        + "</div>"
        + '<div id="oauthList" class="item-list"></div>'
    )
    return render_section(
        "section-oauth",
        "key",
        t["oauth_title"],
        t["oauth_desc"],
        oauth_body,
        f'<button class="btn" type="submit" form="formOauth">{esc(t["create_oauth"])}</button>',
        "msg-oauth",
    )


_ADMIN_HTML_CACHE: dict[str, str] = {}


def build_admin_html(lang: Lang) -> str:
    """Render /admin, cached per language (static per deploy; re-rendering the
    large template every request burns Worker CPU/memory for no change)."""
    cached = _ADMIN_HTML_CACHE.get(lang)
    if cached is None:
        cached = _render_admin_html(lang)
        _ADMIN_HTML_CACHE.clear()  # single-entry: keep only the latest language resident
        _ADMIN_HTML_CACHE[lang] = cached
    return cached


def _render_admin_html(lang: Lang) -> str:
    """Render the self-contained /admin settings page."""
    t = _STRINGS[lang]
    alt_lang = "zh" if lang == "en" else "en"
    js = _ADMIN_JS.replace("__OAUTH_JS__", OAUTH_CLIENTS_JS).replace(
        "__STRINGS_JSON__", json.dumps(t, ensure_ascii=False)
    )
    js = (
        'try{localStorage.setItem("memit-lang","' + lang + '");}catch(e){}'
        'document.cookie="memit-lang=' + lang + '; Path=/; Max-Age=31536000; SameSite=Lax"'
        '+(location.protocol==="https:"?"; Secure":"");'
    ) + js
    esc = html.escape

    def inp(fid, kind="text", ph="", value="", mono=False, extra=""):
        return render_input(fid, kind, ph, value, mono, extra)

    def field(fid, label, control, optional=False, status="", hint=""):
        return render_field(fid, label, control, t["optional"] if optional else "", status, hint)

    def switch(fid, title, desc=""):
        desc_html = f'<span class="switch-desc">{esc(desc)}</span>' if desc else ""
        return (
            f'<label class="switch-row"><span class="switch-text">'
            f'<span class="switch-title">{esc(title)}</span>'
            f"{desc_html}</span>"
            f'<span class="switch"><input id="{fid}" type="checkbox">'
            f'<span class="slider"></span></span></label>'
        )

    def section(sid, icon, title, desc, body, actions, msg, optional=False, hidden=False):
        return render_section(
            sid, icon, title, desc, body, actions, msg, t["optional"] if optional else "", hidden
        )

    def save(bid):
        return f'<button id="{bid}" class="btn" type="button">{esc(t["save"])}</button>'

    setup_body = (
        '<form id="formSetupAdmin">'
        + field("setupEmail", t["email"], inp("setupEmail", "email", "admin@example.com", extra=" required"))
        + field("setupName", t["display_name"], inp("setupName", ph="Admin", extra=" required"))
        + field("setupPassword", t["password"],
                inp("setupPassword", "password", extra=' required minlength="12"'),
                hint=t["password_hint"])
        + "</form>"
    )
    login_body = (
        '<form id="formLogin">'
        + field("loginEmail", t["email"], inp("loginEmail", "email", extra=" required"))
        + field("loginPassword", t["password"], inp("loginPassword", "password", extra=" required"))
        + "</form>"
    )
    llm_body = (
        field("llmBaseUrl", t["base_url"],
              inp("llmBaseUrl", "url", "https://api.openai.com/v1", mono=True))
        + field("llmModel", t["model"], inp("llmModel", ph="gpt-4o-mini", mono=True))
        + field("llmApiKey", t["api_key"], inp("llmApiKey", "password", t["api_key_ph"]),
                status="keyStatus")
    )
    access_body = (
        switch("allowReg", t["allow_reg"], t["allow_reg_desc"])
        + field("publicBaseUrl", t["public_url"],
                inp("publicBaseUrl", "url", "https://wiki.example.com", mono=True), optional=True)
        + field("emailSenders", t["email_senders"],
                inp("emailSenders", ph="@example.com", mono=True), hint=t["senders_hint"])
    )
    email_body = (
        field("jmapUrl", t["jmap_url"],
              inp("jmapUrl", "url", "https://api.fastmail.com/jmap/session", mono=True))
        + field("jmapUser", t["jmap_user"], inp("jmapUser"))
        + field("jmapPass", t["jmap_pass"], inp("jmapPass", "password", t["api_key_ph"]),
                status="jmapPassStatus")
        + field("jmapFrom", t["jmap_from"], inp("jmapFrom", "email"), optional=True)
        + field("emailTokenSecret", t["email_token_secret"],
                inp("emailTokenSecret", "password", t["api_key_ph"]),
                status="emailSecretStatus")
    )
    security_body = (
        field("pwMinLen", t["pw_min_len"],
              inp("pwMinLen", "number", "12", extra=' min="12" max="128"'),
              optional=True, hint=t["pw_min_hint"])
        + '<div class="field">' + switch("forceHttps", t["force_https"], t["force_https_desc"]) + "</div>"
    )
    algs = (
        '<select id="oidcAlgs">'
        '<option value="RS256,ES256,PS256">RS256,ES256,PS256</option>'
        '<option value="RS256">RS256</option><option value="ES256">ES256</option>'
        '<option value="PS256">PS256</option></select>'
    )
    oidc_body = (
        field("oidcIssuer", t["oidc_issuer"], inp("oidcIssuer", "url", mono=True))
        + field("oidcAudience", t["oidc_audience"], inp("oidcAudience", mono=True))
        + field("oidcJwks", t["oidc_jwks"], inp("oidcJwks", "url", mono=True), optional=True)
        + field("oidcAlgs", t["oidc_algs"], algs, optional=True)
        + field("oidcActorClaim", t["oidc_actor_claim"],
                inp("oidcActorClaim", ph="sub", mono=True), optional=True)
        + field("oidcRolesClaim", t["oidc_roles_claim"],
                inp("oidcRolesClaim", ph="groups", mono=True), optional=True)
        + field("oidcProvider", t["oidc_provider"],
                inp("oidcProvider", ph="oidc", mono=True), optional=True)
    )
    connect_body = (
        f'<div class="endpoint"><span class="ep-label">{esc(t["mcp_url"])}</span>'
        f'<code id="mcpUrl"></code></div>'
        f'<div class="endpoint"><span class="ep-label">{esc(t["skill_url"])}</span>'
        f'<a id="skillLink" class="mono" href="/download/skill.zip">/download/skill.zip</a></div>'
        + field("tokenName", t["token_name"], inp("tokenName", value="admin-mcp", mono=True))
        + '<pre id="mcpSnippet" class="hidden"></pre>'
    )

    sections = [
        ("section-llm", "cpu", "llm_title", "llm_desc", llm_body,
         f'<button id="btnTestLlm" class="btn-sec spacer" type="button">{esc(t["test_conn"])}</button>'
         + save("btnSaveLlm"), "msg-llm", False),
        ("section-access", "users", "access_title", None, access_body,
         save("btnSaveAccess"), "msg-access", False),
        ("section-email", "mail", "email_title", "email_desc", email_body,
         save("btnSaveEmail"), "msg-email", False),
        ("section-security", "shield", "security_title", None, security_body,
         save("btnSaveSecurity"), "msg-security", False),
        ("section-oidc", "key", "oidc_title", "oidc_desc", oidc_body,
         save("btnSaveOidc"), "msg-oidc", True),
        ("section-connect", "plug", "connect_title", "connect_desc", connect_body,
         f'<button id="btnCopyCfg" class="btn-sec hidden" type="button">{esc(t["copy_cfg"])}</button>'
         f'<button id="btnGenToken" class="btn" type="button">{esc(t["gen_token"])}</button>',
         "msg-connect", False),
    ]
    settings_html = "".join(
        section(sid, icon, t[title], t[desc] if desc else "", body, actions, msg, optional=optional)
        for sid, icon, title, desc, body, actions, msg, optional in sections
    ) + render_oauth_clients_section(t)
    setup = section(
        "section-setup", "user", t["setup_title"], t["setup_desc"], setup_body,
        f'<button class="btn" type="submit" form="formSetupAdmin">{esc(t["create_admin"])}</button>',
        "msg-setup", hidden=True,
    )
    login = section(
        "section-login", "lock", t["login_title"], "", login_body,
        f'<button class="btn" type="submit" form="formLogin">{esc(t["sign_in"])}</button>',
        "msg-login", hidden=True,
    )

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
      <a class="icon-btn" href="/" aria-label="{esc(t["back_home"])}" title="{esc(t["back_home"])}">{svg_icon("home")}</a>
      <a class="icon-btn" href="/admin?lang={alt_lang}" aria-label="{esc(t["lang_switch"])}" title="{esc(t["lang_switch"])}">{svg_icon("globe")}</a>
      <button id="btnSignOut" class="icon-btn hidden" type="button" aria-label="{esc(t["sign_out"])}" title="{esc(t["sign_out"])}">{svg_icon("logout")}</button>
    </div>
  </header>
  <p id="welcomeLine" class="welcome hidden" role="status"></p>
  <div id="layout" class="layout solo">
    <main class="content">
      {setup}
      {login}
      <div id="settings" class="hidden" style="display:contents">{settings_html}</div>
    </main>
  </div>
  {page_footer(lang)}
</div>
<div id="confirmModal" class="modal-backdrop hidden">
  <div class="modal card" role="dialog" aria-modal="true" aria-labelledby="confirmTitle" aria-describedby="confirmDesc">
    <h2 id="confirmTitle"></h2>
    <p id="confirmDesc"></p>
    <form id="formConfirm">
      <div class="field">
        <div class="label-row"><label for="confirmInput">{esc(t["confirm_prompt"])}</label></div>
        <input id="confirmInput" type="text" placeholder="{esc(t["confirm_word"])}" autocomplete="off" autocapitalize="none" spellcheck="false">
      </div>
      <div class="modal-actions">
        <button id="btnCancelConfirm" class="btn-sec" type="button">{esc(t["cancel"])}</button>
        <button id="btnConfirmAction" class="btn" type="submit" disabled></button>
      </div>
    </form>
  </div>
</div>
<div id="adminToast" class="toast" role="status" aria-live="polite"></div>
<script>{js}</script>
</body>
</html>"""
