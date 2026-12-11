/**
 * Lightweight zero-build user self-service dashboard (/dash).
 */

import {
  ADMIN_CSS,
  OAUTH_CLIENTS_JS,
  renderField,
  renderInput,
  renderOAuthClientsSection,
  renderSection,
} from "./admin-page.js";
import {
  BRAND_NAME,
  brandMark,
  escapeHtml,
  faviconLink,
  PAGE_STYLE,
  pageFooter,
  svgIcon,
  type UiLang,
} from "./page-style.js";

const STRINGS: Record<UiLang, Record<string, string>> = {
  en: {
    title: `${BRAND_NAME} Dashboard`,
    welcome: "Welcome, ",
    lang_switch: "Switch language",
    back_home: "Back to Home",
    admin_link: "Admin",
    sign_out: "Sign Out",
    login_title: "Sign In",
    register_title: "Create Account",
    email: "Email",
    display_name: "Display Name",
    password: "Password",
    password_hint: "At least 12 characters.",
    sign_in: "Sign In",
    register_btn: "Register",
    account_title: "Account & Password",
    verified: "Email verified — MCP writes enabled.",
    unverified: "Email not verified — MCP writes are blocked until verified.",
    cur_pw: "Current Password",
    new_pw: "New Password",
    change_pw: "Update Password",
    connect_title: "Connect AI (MCP Tokens)",
    connect_desc: "Generate a personal MCP token and paste the config into Claude, Cursor, or Codex.",
    mcp_url: "MCP Endpoint",
    skill_url: "Agent Skill Package",
    token_name: "Token Name",
    gen_token: "Generate Personal MCP Token",
    copy_cfg: "Copy MCP Client Config",
    copy: "Copy",
    copied: "Copied",
    revoke: "Revoke",
    no_tokens: "No active MCP tokens.",
    oauth_title: "Cloud MCP OAuth Clients",
    oauth_desc: "Create Client ID & Client Secret for Cloud MCP clients such as Gemini.",
    client_name: "Client Name",
    redirect_uris: "Redirect URI(s)",
    redirect_hint: "Paste the Redirect URI from Gemini / Cloud MCP (one per line or comma-separated).",
    create_oauth: "Create OAuth Client",
    client_id: "Client ID",
    client_secret: "Client Secret (shown once)",
    no_oauth: "No active OAuth clients.",
  },
  zh: {
    title: `${BRAND_NAME} 用户中心`,
    welcome: "欢迎你，",
    lang_switch: "切换语言",
    back_home: "返回首页",
    admin_link: "管理后台",
    sign_out: "退出登录",
    login_title: "账号登录",
    register_title: "注册账号",
    email: "邮箱",
    display_name: "显示名称",
    password: "密码",
    password_hint: "至少 12 位。",
    sign_in: "登录",
    register_btn: "注册",
    account_title: "账号与密码",
    verified: "邮箱已验证，可正常通过 MCP 写入。",
    unverified: "邮箱未验证（验证前仅可读取，无法通过 MCP 写入）。",
    cur_pw: "当前密码",
    new_pw: "新密码",
    change_pw: "修改密码",
    connect_title: "接入 AI（个人 MCP Token）",
    connect_desc: "生成一个个人 MCP Token，把配置粘贴到 Claude / Cursor / Codex 就能用。",
    mcp_url: "MCP 接入地址",
    skill_url: "Agent Skill 下载",
    token_name: "Token 名称",
    gen_token: "生成个人 MCP Token",
    copy_cfg: "复制 MCP 客户端配置",
    copy: "复制",
    copied: "已复制！",
    revoke: "吊销",
    no_tokens: "暂无有效 Token。",
    oauth_title: "Cloud MCP OAuth 客户端",
    oauth_desc: "为 Gemini 等支持 OAuth 的 Cloud MCP 客户端生成独立的 Client ID 与 Client Secret。",
    client_name: "客户端名称",
    redirect_uris: "重定向网址（Redirect URI）",
    redirect_hint: "粘贴 Gemini 等客户端复制出来的重定向网址（支持换行或逗号分隔多个）。",
    create_oauth: "创建 OAuth 客户端",
    client_id: "客户端 ID（Client ID）",
    client_secret: "客户端密钥（Client Secret，仅展示一次）",
    no_oauth: "暂无有效 OAuth 客户端。",
  },
};

const DASH_JS = `
const T = __STRINGS_JSON__;
const TOKEN_KEY = "memit_session_token";
const LEGACY_TOKEN_KEYS = ["memit_admin_session_token", "memit_dash_token"];
function val(id) { return (document.getElementById(id).value || "").trim(); }
function getToken() {
  const current = localStorage.getItem(TOKEN_KEY);
  if (current) return current;
  for (const k of LEGACY_TOKEN_KEYS) {
    const v = localStorage.getItem(k);
    if (v) {
      localStorage.setItem(TOKEN_KEY, v);
      localStorage.removeItem(k);
      return v;
    }
  }
  return "";
}
function setToken(v) {
  if (v) localStorage.setItem(TOKEN_KEY, v);
  else localStorage.removeItem(TOKEN_KEY);
  for (const k of LEGACY_TOKEN_KEYS) localStorage.removeItem(k);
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
`;

const dashHtmlCache = new Map<UiLang, string>();

export function buildDashHtml(lang: UiLang): string {
  const cached = dashHtmlCache.get(lang);
  if (cached) return cached;
  const html = renderDashHtml(lang);
  dashHtmlCache.set(lang, html);
  return html;
}

function renderDashHtml(lang: UiLang): string {
  const t = STRINGS[lang];
  const altLang: UiLang = lang === "en" ? "zh" : "en";
  const esc = escapeHtml;

  const langPersistJs =
    `try{localStorage.setItem("memit-lang","${lang}");}catch(e){}` +
    `document.cookie="memit-lang=${lang}; Path=/; Max-Age=31536000; SameSite=Lax"` +
    `+(location.protocol==="https:"?"; Secure":"");`;

  const js =
    langPersistJs +
    DASH_JS.replace("__OAUTH_JS__", OAUTH_CLIENTS_JS).replace(
      "__STRINGS_JSON__",
      JSON.stringify(t),
    );

  const loginBody =
    '<form id="formLogin">' +
    renderField("loginEmail", t.email!, renderInput("loginEmail", "email", "", "", false, " required")) +
    renderField("loginPassword", t.password!, renderInput("loginPassword", "password", "", "", false, " required")) +
    "</form>";
  const loginSec = renderSection(
    "section-login",
    "lock",
    t.login_title!,
    "",
    loginBody,
    `<button class="btn" type="submit" form="formLogin">${esc(t.sign_in!)}</button>`,
    "msg-login",
    "",
    true,
  );

  const regBody =
    '<form id="formRegister">' +
    renderField("regEmail", t.email!, renderInput("regEmail", "email", "", "", false, " required")) +
    renderField("regName", t.display_name!, renderInput("regName")) +
    renderField(
      "regPassword",
      t.password!,
      renderInput("regPassword", "password", "", "", false, ' required minlength="12"'),
      "",
      "",
      t.password_hint!,
    ) +
    "</form>";
  const regSec = renderSection(
    "section-register",
    "user",
    t.register_title!,
    "",
    regBody,
    `<button class="btn" type="submit" form="formRegister">${esc(t.register_btn!)}</button>`,
    "msg-register",
    "",
    true,
  );

  const accountBody =
    '<p id="verifiedStatus" class="hint status-note" role="status"></p>' +
    '<form id="formPassword">' +
    renderField("curPassword", t.cur_pw!, renderInput("curPassword", "password", "", "", false, " required")) +
    renderField(
      "newPassword",
      t.new_pw!,
      renderInput("newPassword", "password", "", "", false, ' required minlength="12"'),
      "",
      "",
      t.password_hint!,
    ) +
    "</form>";
  const accountSec = renderSection(
    "section-account",
    "user",
    t.account_title!,
    "",
    accountBody,
    `<button class="btn" type="submit" form="formPassword">${esc(t.change_pw!)}</button>`,
    "msg-account",
  );

  const connectBody =
    `<div class="endpoint"><span class="ep-label">${esc(t.mcp_url!)}</span><code id="mcpUrl"></code></div>` +
    `<div class="endpoint"><span class="ep-label">${esc(t.skill_url!)}</span><code><a href="/download/skill.zip">/download/skill.zip</a></code></div>` +
    renderField("tokenName", t.token_name!, renderInput("tokenName", "text", "cursor / claude")) +
    '<pre id="mcpSnippet" class="hidden"></pre>' +
    '<div id="tokenList" class="item-list"></div>';
  const connectSec = renderSection(
    "section-connect",
    "plug",
    t.connect_title!,
    t.connect_desc!,
    connectBody,
    `<button id="btnCopyCfg" class="btn-sec hidden" type="button">${esc(t.copy_cfg!)}</button>` +
      `<button id="btnGenToken" class="btn" type="button">${esc(t.gen_token!)}</button>`,
    "msg-connect",
  );

  const oauthSec = renderOAuthClientsSection(t);

  return `<!doctype html>
<html lang="${esc(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>${esc(t.title!)}</title>
${faviconLink()}
<style>${PAGE_STYLE}${ADMIN_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div class="brand">
      ${brandMark()}
      <h1>${esc(t.title!)}</h1>
    </div>
    <div class="top-actions">
      <a id="adminLink" class="icon-btn hidden" href="/admin?lang=${esc(lang)}" aria-label="${esc(t.admin_link!)}" title="${esc(t.admin_link!)}">${svgIcon("shield")}</a>
      <a class="icon-btn" href="/" aria-label="${esc(t.back_home!)}" title="${esc(t.back_home!)}">${svgIcon("home")}</a>
      <a class="icon-btn" href="/dash?lang=${altLang}" aria-label="${esc(t.lang_switch!)}" title="${esc(t.lang_switch!)}">${svgIcon("globe")}</a>
      <button id="btnSignOut" class="icon-btn hidden" type="button" aria-label="${esc(t.sign_out!)}" title="${esc(t.sign_out!)}">${svgIcon("logout")}</button>
    </div>
  </header>
  <p id="welcomeLine" class="welcome hidden" role="status"></p>
  <div id="layout" class="layout solo">
    <main class="content">
      ${loginSec}
      ${regSec}
      <div id="dashSections" class="hidden" style="display:contents">
        ${accountSec}
        ${connectSec}
        ${oauthSec}
      </div>
    </main>
  </div>
  ${pageFooter(lang)}
</div>
<script>${js}</script>
</body>
</html>`;
}
