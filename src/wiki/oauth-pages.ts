/**
 * Self-contained OAuth 2.0 authorization consent page (/oauth/authorize).
 */

import {
  BRAND_NAME,
  brandMark,
  escapeHtml,
  faviconLink,
  PAGE_STYLE,
  pageFooter,
  type UiLang,
} from "./page-style.js";

const STRINGS: Record<UiLang, Record<string, string>> = {
  en: {
    title: "Authorize MCP Access",
    subtitle: `Sign in with your ${BRAND_NAME} account to grant this client MCP access.`,
    client_label: "Client",
    redirect_label: "Redirect URI",
    email: "Email",
    password: "Password",
    approve: "Authorize & Continue",
    invalid_title: "Invalid OAuth Request",
    back_home: "Back to Home",
  },
  zh: {
    title: "授权 MCP 访问",
    subtitle: `使用你的 ${BRAND_NAME} 账号登录并授权该客户端访问 MCP。`,
    client_label: "客户端名称",
    redirect_label: "回调地址",
    email: "邮箱",
    password: "密码",
    approve: "登录并授权",
    invalid_title: "无效的 OAuth 请求",
    back_home: "返回首页",
  },
};

const AUTHORIZE_STYLE =
  PAGE_STYLE +
  `
body{
  min-height:100dvh;display:flex;flex-direction:column;align-items:center;
  padding:24px 16px 0;
}
.wrap{width:100%;max-width:460px;padding:32px;margin:auto 0}
.site-foot{align-self:stretch}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding-bottom:20px;border-bottom:1px solid var(--line);
}
.wordmark{display:inline-flex;align-items:center;gap:12px}
h1{margin:24px 0 8px;font-size:1.35rem;line-height:1.3;font-weight:600}
.muted{color:var(--muted);margin:0 0 18px}
.meta{
  padding:12px 14px;border-radius:10px;background:var(--surface-2);
  border:1px solid var(--line);font-size:.875rem;line-height:1.5;margin-bottom:20px;
  overflow-wrap:anywhere;
}
.meta div+div{margin-top:6px}
.field{margin-top:16px}
.field label{display:block;font-size:.875rem;font-weight:600;margin-bottom:6px}
.field input{
  width:100%;padding:10px 12px;border-radius:10px;border:1px solid var(--line-strong);
  background:var(--surface);color:var(--text);font-size:1rem;
}
.err{
  margin-top:16px;padding:12px 14px;border-radius:10px;
  background:var(--err-bg);color:var(--err-text);font-size:.875rem;
}
button.submit{
  width:100%;min-height:46px;margin-top:22px;border:0;border-radius:10px;
  background:var(--accent);color:var(--on-accent);font-size:1rem;font-weight:600;cursor:pointer;
}
button.submit:hover{background:var(--accent-hover)}
.back{margin:20px 0 0;text-align:center;font-size:.875rem}
`;

export interface OAuthAuthorizePageParams {
  lang: UiLang;
  clientId: string;
  clientName: string;
  redirectUri: string;
  responseType: string;
  state: string;
  scope: string;
  codeChallenge: string;
  codeChallengeMethod: string;
  errorMessage?: string;
}

export function buildOAuthAuthorizeHtml(params: OAuthAuthorizePageParams): string {
  const t = STRINGS[params.lang];
  const esc = escapeHtml;
  const errHtml = params.errorMessage
    ? `<div class="err">${esc(params.errorMessage)}</div>`
    : "";
  const hiddenPairs: Array<[string, string]> = [
    ["client_id", params.clientId],
    ["redirect_uri", params.redirectUri],
    ["response_type", params.responseType],
    ["state", params.state],
    ["scope", params.scope],
    ["code_challenge", params.codeChallenge],
    ["code_challenge_method", params.codeChallengeMethod],
  ];
  const hiddenInputs = hiddenPairs
    .map(([k, v]) => `<input type="hidden" name="${esc(k)}" value="${esc(v)}" />`)
    .join("");
  return (
    `<!DOCTYPE html><html lang="${esc(params.lang)}"><head><meta charset="utf-8" />` +
    `<meta name="viewport" content="width=device-width,initial-scale=1" />` +
    `<title>${esc(t.title!)} — ${BRAND_NAME}</title>${faviconLink()}` +
    `<style>${AUTHORIZE_STYLE}</style></head><body>` +
    `<main class="card wrap">` +
    `<header class="top"><span class="wordmark">${brandMark()}${BRAND_NAME}</span></header>` +
    `<h1>${esc(t.title!)}</h1>` +
    `<p class="muted">${esc(t.subtitle!)}</p>` +
    `<div class="meta">` +
    `<div><strong>${esc(t.client_label!)}:</strong> ${esc(params.clientName)}</div>` +
    `<div><strong>${esc(t.redirect_label!)}:</strong> <code>${esc(params.redirectUri)}</code></div>` +
    `</div>` +
    `${errHtml}` +
    `<form method="post" action="/oauth/authorize">` +
    `${hiddenInputs}` +
    `<div class="field"><label for="email">${esc(t.email!)}</label>` +
    `<input id="email" name="email" type="email" required autocomplete="email" /></div>` +
    `<div class="field"><label for="password">${esc(t.password!)}</label>` +
    `<input id="password" name="password" type="password" required autocomplete="current-password" /></div>` +
    `<button class="submit" type="submit">${esc(t.approve!)}</button>` +
    `</form>` +
    `<p class="back"><a href="/">${esc(t.back_home!)}</a></p>` +
    `</main>${pageFooter(params.lang)}</body></html>`
  );
}

export function buildOAuthErrorHtml(lang: UiLang, errorMessage: string): string {
  const t = STRINGS[lang];
  const esc = escapeHtml;
  return (
    `<!DOCTYPE html><html lang="${esc(lang)}"><head><meta charset="utf-8" />` +
    `<meta name="viewport" content="width=device-width,initial-scale=1" />` +
    `<title>${esc(t.invalid_title!)} — ${BRAND_NAME}</title>${faviconLink()}` +
    `<style>${AUTHORIZE_STYLE}</style></head><body>` +
    `<main class="card wrap">` +
    `<header class="top"><span class="wordmark">${brandMark()}${BRAND_NAME}</span></header>` +
    `<h1>${esc(t.invalid_title!)}</h1>` +
    `<div class="err">${esc(errorMessage)}</div>` +
    `<p class="back"><a href="/">${esc(t.back_home!)}</a></p>` +
    `</main>${pageFooter(lang)}</body></html>`
  );
}
