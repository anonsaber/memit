/**
 * Shared visual system, brand constants, and language resolution for Memit pages.
 *
 * One set of tokens and base components for /, /v1/health, /admin, /dash,
 * /oauth/authorize, and email auth pages. No external requests, no web fonts,
 * no analytics.
 */

export const BRAND_NAME = "Memit";
export type UiLang = "en" | "zh";
export const LANG_COOKIE = "memit-lang";

export function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function serverLangFromAcceptLanguage(acceptLanguage: string): UiLang {
  const first = (acceptLanguage.split(",")[0] ?? "").trim().toLowerCase();
  return first.startsWith("zh") ? "zh" : "en";
}

export function langFromCookie(cookieHeader: string): UiLang | "" {
  for (const part of cookieHeader.split(";")) {
    const idx = part.indexOf("=");
    if (idx < 0) continue;
    const name = part.slice(0, idx).trim();
    const value = part.slice(idx + 1).trim().toLowerCase();
    if (name === LANG_COOKIE && (value === "en" || value === "zh")) {
      return value;
    }
  }
  return "";
}

/**
 * Single authoritative UI language resolver:
 * explicit ?lang= query param -> memit-lang cookie -> Accept-Language -> "en".
 */
export function resolveUiLang(
  queryLang: string,
  cookieHeader: string,
  acceptLanguage: string,
): UiLang {
  const raw = queryLang.trim().toLowerCase();
  if (raw === "en" || raw === "zh") return raw;
  const saved = langFromCookie(cookieHeader);
  if (saved) return saved;
  return serverLangFromAcceptLanguage(acceptLanguage);
}

export function langCookieHeader(lang: UiLang, secure: boolean): string {
  const attrs = `${LANG_COOKIE}=${lang}; Path=/; Max-Age=31536000; SameSite=Lax`;
  return secure ? `${attrs}; Secure` : attrs;
}

export const PAGE_STYLE = `
/* Visual language reworked with the unslop method by Damir Sokolovsky
   (https://github.com/heydamir/unslop, CC BY 4.0): quiet ink-tinted
   chrome, one blue accent, color carried by the section icon chips. */
:root{
  --bg:#f5f7fa; --surface:#ffffff; --surface-2:#eceff4;
  --line:#dde3ec; --line-strong:#c3ccd9;
  --text:#111827; --muted:#556074; --faint:#7c8698;
  --accent:#2f4bd7; --accent-hover:#2740b8; --accent-soft:#e8ecfd; --on-accent:#ffffff;
  --ok-bg:#e6f4ec; --ok-text:#14663a; --ok-solid:#14663a;
  --warn-bg:#fbf0dc; --warn-text:#8a5a12;
  --err-bg:#fbe9e9; --err-text:#9c1c1c; --err-solid:#9c1c1c;
  --shadow:0 1px 2px rgba(17,24,39,.05);
  --ease:cubic-bezier(.22,1,.36,1);
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#0b0d14; --surface:#11141c; --surface-2:#1a1e28;
    --line:#232836; --line-strong:#39415a;
    --text:#eef0f5; --muted:#a3a9b8; --faint:#7a8296;
    --accent:#8ea2f8; --accent-hover:#a9b8fa; --accent-soft:#1d2440; --on-accent:#10142a;
    --ok-bg:#12291c; --ok-text:#7fd6a4; --ok-solid:#14663a;
    --warn-bg:#2e2410; --warn-text:#f2c96b;
    --err-bg:#331818; --err-text:#f3a3a3; --err-solid:#9c1c1c;
    --shadow:none;
  }
}
*{box-sizing:border-box}
html{scroll-padding-block-start:96px}
body{
  margin:0;background:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",
    "Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",sans-serif;
  font-size:1rem;line-height:1.6;-webkit-font-smoothing:antialiased;
  font-variant-numeric:tabular-nums;
}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.brand-mark{
  display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
  width:40px;height:40px;border-radius:12px;
  background:linear-gradient(135deg,#ffffff 0%,#ecfdf5 100%);
  border:1px solid #d1fae5;
  box-shadow:0 2px 8px rgba(15,23,42,.06);
  line-height:1;
}
.brand-mark svg{display:block;width:28px;height:28px}
.brand-mark .bm-base{stroke:#0f172a}
@media (prefers-color-scheme:dark){
  .brand-mark{
    background:linear-gradient(135deg,#151b28 0%,#122620 100%);
    border-color:#26354d;box-shadow:none;
  }
  .brand-mark .bm-base{stroke:#e2e8f0}
}
header.top h1,header.top .wordmark,header.top .brand{
  font-size:1.5rem;font-weight:600;letter-spacing:-.01em;line-height:1.25;
}
@media(max-width:820px){
  header.top h1,header.top .wordmark,header.top .brand{font-size:1.25rem}
}
.card{
  background:var(--surface);border:1px solid var(--line);border-radius:16px;
  box-shadow:var(--shadow);
}
.field{margin-top:24px;min-width:0}
.field:first-of-type{margin-top:0}
.label-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}
label{font-size:.875rem;line-height:1.43;font-weight:500}
.opt{
  padding:0 6px;border:1px solid var(--line);border-radius:6px;
  font-size:.75rem;line-height:1.67;font-weight:500;color:var(--muted);background:var(--surface-2);
}
.hint{margin:8px 0 0;font-size:.8125rem;line-height:1.54;color:var(--muted);overflow-wrap:anywhere}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.8125rem}
input[type=text],input[type=email],input[type=password],input[type=url],
input[type=number],select{
  width:100%;min-height:44px;padding:12px;
  border:1px solid var(--line-strong);border-radius:8px;
  font:inherit;font-size:1rem;line-height:1.45;
  background:var(--surface);color:var(--text);
  transition:border-color 150ms var(--ease),box-shadow 150ms var(--ease);
}
input::placeholder{color:var(--faint);opacity:1}
input:hover,select:hover{border-color:var(--faint)}
input:focus,select:focus{
  outline:none;border-color:var(--accent);
  box-shadow:0 0 0 3px var(--accent-soft);
}
.btn,.btn-sec,.btn-ghost{
  display:inline-flex;align-items:center;justify-content:center;gap:8px;
  min-height:40px;padding:8px 20px;border-radius:8px;
  font:inherit;font-size:.9375rem;line-height:1.4;font-weight:500;cursor:pointer;
  transition:background-color 150ms var(--ease),border-color 150ms var(--ease),transform 150ms var(--ease);
  white-space:nowrap;
}
.btn{background:var(--accent);color:var(--on-accent);border:1px solid transparent}
.btn-sec{background:var(--surface);color:var(--text);border:1px solid var(--line-strong)}
.btn-ghost{
  background:transparent;color:var(--muted);border:1px solid transparent;
  min-height:36px;padding:8px 12px;font-size:.875rem;
}
.btn:active,.btn-sec:active,.btn-ghost:active{transform:scale(.98)}
@media (hover:hover){
  .btn:hover{background:var(--accent-hover);text-decoration:none}
  .btn-sec:hover{border-color:var(--faint);background:var(--surface-2);text-decoration:none}
  .btn-ghost:hover{color:var(--text);background:var(--surface-2);text-decoration:none}
}
.msg{
  display:none;margin-top:16px;padding:12px 16px;border-radius:8px;
  font-size:.875rem;line-height:1.57;overflow-wrap:anywhere;
}
.msg.ok{display:block;background:var(--ok-bg);color:var(--ok-text)}
.msg.err{display:block;background:var(--err-bg);color:var(--err-text)}
.toast{
  position:fixed;left:0;right:0;bottom:0;z-index:60;
  padding:16px max(20px,env(safe-area-inset-right))
    calc(16px + env(safe-area-inset-bottom)) max(20px,env(safe-area-inset-left));
  border-radius:0;background:var(--text);color:var(--bg);
  font-size:.9375rem;line-height:1.53;font-weight:500;text-align:center;
  overflow-wrap:anywhere;opacity:0;visibility:hidden;pointer-events:none;
  transform:translateY(100%);
  transition:opacity 180ms var(--ease),transform 180ms var(--ease),visibility 180ms;
}
.toast.show{opacity:1;visibility:visible;transform:translateY(0)}
.toast.ok{background:var(--ok-solid);color:#fff}
.toast.err{background:var(--err-solid);color:#fff}
.icon-btn{
  display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
  width:44px;height:44px;padding:0;border:1px solid var(--line);border-radius:12px;
  background:var(--surface);color:var(--muted);cursor:pointer;
  transition:background-color 150ms var(--ease),border-color 150ms var(--ease),color 150ms var(--ease),transform 150ms var(--ease);
}
.icon-btn svg{display:block;width:20px;height:20px}
.icon-btn:active{transform:scale(.98)}
@media (hover:hover){
  .icon-btn:hover{color:var(--text);border-color:var(--line-strong);background:var(--surface-2);text-decoration:none}
}
.hidden{display:none!important}
.site-foot{
  margin-top:64px;padding:24px 0 calc(16px + env(safe-area-inset-bottom));
  border-top:1px solid var(--line);
  color:var(--muted);font-size:.875rem;line-height:1.6;
  display:flex;flex-direction:column;gap:12px;
}
.site-foot .foot-links{display:flex;flex-wrap:wrap;align-items:center;gap:8px 24px}
.site-foot a{color:var(--muted)}
.site-foot a:hover{color:var(--accent);text-decoration:none}
.site-foot .foot-powered{display:flex;align-items:center;justify-content:center;gap:8px;color:var(--faint)}
.site-foot .foot-name{font-weight:500;color:var(--muted)}
.site-foot .foot-github{display:inline-flex;align-items:center}
.site-foot .foot-github svg{display:block;width:18px;height:18px}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{transition:none!important;animation:none!important}
}
`;

export type IconName =
  | "home"
  | "globe"
  | "logout"
  | "login"
  | "user"
  | "lock"
  | "cpu"
  | "users"
  | "mail"
  | "shield"
  | "key"
  | "plug"
  | "logo"
  | "github"
  | "check"
  | "close"
  | "dashboard";

const ICON_PATHS: Record<IconName, string> = {
  home:
    '<path d="M3.234 6.15 L6.734 3.286 C7.47 2.683 8.53 2.683 9.266 3.286 ' +
    'L12.766 6.15 C13.231 6.53 13.5 7.098 13.5 7.698 L13.5 11.5 ' +
    'C13.5 12.605 12.605 13.5 11.5 13.5 L4.5 13.5 C3.395 13.5 2.5 12.605 ' +
    '2.5 11.5 L2.5 7.698 C2.5 7.098 2.769 6.53 3.234 6.15 Z"/>' +
    '<path d="M6.25 13.5 L6.25 11.2 C6.25 10.537 6.787 10 7.45 10 ' +
    'L8.55 10 C9.213 10 9.75 10.537 9.75 11.2 L9.75 13.5"/>',
  globe:
    '<circle cx="8" cy="8" r="6"/><line x1="2" y1="8" x2="14" y2="8"/>' +
    '<ellipse cx="8" cy="8" rx="2.5" ry="6"/>',
  logout:
    '<path d="M6.25 2.25 L4.75 2.25 C3.922 2.25 3.25 2.922 3.25 3.75 ' +
    'L3.25 12.25 C3.25 13.078 3.922 13.75 4.75 13.75 L6.25 13.75"/>' +
    '<line x1="6.75" y1="8" x2="13.5" y2="8"/>' +
    '<path d="M10.5 5 L13.5 8 L10.5 11"/>',
  login:
    '<path d="M9.75 2.25 L11.25 2.25 C12.078 2.25 12.75 2.922 12.75 3.75 ' +
    'L12.75 12.25 C12.75 13.078 12.078 13.75 11.25 13.75 L9.75 13.75"/>' +
    '<line x1="2.5" y1="8" x2="9.5" y2="8"/>' +
    '<path d="M6.75 5.25 L9.5 8 L6.75 10.75"/>',
  user:
    '<circle cx="8" cy="5" r="2.75"/>' +
    '<path d="M2.75 13.75 C3.3 11.15 5.4 9.5 8 9.5 ' +
    'C10.6 9.5 12.7 11.15 13.25 13.75"/>',
  lock:
    '<path d="M5.25 7 V5 A2.75 2.75 0 0 1 10.75 5 V7"/>' +
    '<rect x="3" y="7" width="10" height="7" rx="2"/>' +
    '<line x1="8" y1="9.75" x2="8" y2="11.25"/>',
  cpu:
    '<rect x="4" y="4" width="8" height="8" rx="2"/>' +
    '<rect x="6.25" y="6.25" width="3.5" height="3.5" rx="0.6"/>' +
    '<line x1="6.5" y1="1.75" x2="6.5" y2="4"/>' +
    '<line x1="9.5" y1="1.75" x2="9.5" y2="4"/>' +
    '<line x1="6.5" y1="12" x2="6.5" y2="14.25"/>' +
    '<line x1="9.5" y1="12" x2="9.5" y2="14.25"/>' +
    '<line x1="1.75" y1="6.5" x2="4" y2="6.5"/>' +
    '<line x1="1.75" y1="9.5" x2="4" y2="9.5"/>' +
    '<line x1="12" y1="6.5" x2="14.25" y2="6.5"/>' +
    '<line x1="12" y1="9.5" x2="14.25" y2="9.5"/>',
  users:
    '<circle cx="6" cy="5.25" r="2.5"/>' +
    '<path d="M1.75 13.5 C2.25 11.25 3.9 9.75 6 9.75 ' +
    'C8.1 9.75 9.75 11.25 10.25 13.5"/>' +
    '<path d="M10.25 2.85 A2.5 2.5 0 0 1 10.25 7.65"/>' +
    '<path d="M11.75 10 C12.9 10.5 13.7 11.8 14 13.5"/>',
  mail:
    '<rect x="2" y="3.25" width="12" height="9.5" rx="2"/>' +
    '<path d="M2.064 4.76 L8 9 L13.936 4.76"/>',
  shield:
    '<path d="M5 2.5 L11 2.5 A2 2 0 0 1 13 4.5 L13 6.525 ' +
    'C13 8.02 13 9.805 8 14 C3 9.805 3 8.02 3 6.525 ' +
    'L3 4.5 A2 2 0 0 1 5 2.5 Z"/>',
  key:
    '<circle cx="5" cy="11" r="3"/>' +
    '<line x1="7.12" y1="8.88" x2="13.5" y2="2.5"/>' +
    '<line x1="11.5" y1="4.5" x2="13.25" y2="6.25"/>' +
    '<line x1="9.25" y1="6.75" x2="10.75" y2="8.25"/>',
  plug:
    '<path d="M4 5.5 H12 V8 A4 4 0 0 1 4 8 Z"/>' +
    '<line x1="6" y1="2" x2="6" y2="5.5"/>' +
    '<line x1="10" y1="2" x2="10" y2="5.5"/>' +
    '<line x1="8" y1="12" x2="8" y2="14.25"/>',
  logo:
    '<path d="M3 9.75 L8 12.25 L13 9.75"/>' +
    '<path d="M3 7 L8 9.5 L13 7"/>' +
    '<path d="M8 1.75 L13 4.25 L8 6.75 L3 4.25 Z" fill="currentColor"/>',
  github:
    '<path fill="currentColor" stroke="none" fill-rule="evenodd" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38' +
    ' 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82' +
    ' .72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12' +
    ' 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12' +
    ' .51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38' +
    'A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z"/>',
  check: '<path d="M2.75 8.5 L6.25 12 L13.25 4.5"/>',
  close:
    '<line x1="3.75" y1="3.75" x2="12.25" y2="12.25"/>' +
    '<line x1="12.25" y1="3.75" x2="3.75" y2="12.25"/>',
  dashboard:
    '<rect x="2.25" y="2.25" width="4.75" height="6" rx="1.25"/>' +
    '<rect x="9" y="2.25" width="4.75" height="3.75" rx="1.25"/>' +
    '<rect x="9" y="7.75" width="4.75" height="6" rx="1.25"/>' +
    '<rect x="2.25" y="10" width="4.75" height="3.75" rx="1.25"/>',
};

export function svgIcon(name: IconName): string {
  return (
    '<svg width="20" height="20" viewBox="0 0 16 16" fill="none" ' +
    'stroke="currentColor" stroke-width="1" stroke-linecap="round" ' +
    `stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name]}</svg>`
  );
}

const CONCEPT_F_MARK_PATHS =
  '<path class="bm-base" d="M12 39L32 49L52 39" stroke="#0F172A" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>' +
  '<path d="M12 28L32 38L52 28" stroke="#2563EB" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>' +
  '<path d="M32 7L52 17L32 27L12 17L32 7Z" fill="#16A34A" stroke="#FFFFFF" stroke-width="1.5" stroke-linejoin="round"/>' +
  '<circle cx="32" cy="17" r="4" fill="#FFFFFF"/>';

export function brandMark(): string {
  return (
    '<span class="brand-mark" aria-hidden="true">' +
    `<svg width="28" height="28" viewBox="0 0 64 64" fill="none" aria-hidden="true">${CONCEPT_F_MARK_PATHS}</svg>` +
    "</span>"
  );
}

export function brandIconSvg(): string {
  return (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="512" height="512" fill="none">' +
    "<title>Memit App Icon</title>" +
    "<defs>" +
    '<linearGradient id="bg" x1="0" y1="0" x2="128" y2="128" gradientUnits="userSpaceOnUse">' +
    '<stop offset="0%" stop-color="#FFFFFF"/>' +
    '<stop offset="100%" stop-color="#ECFDF5"/>' +
    "</linearGradient>" +
    "</defs>" +
    '<rect x="4" y="4" width="120" height="120" rx="28" fill="url(#bg)" stroke="#D1FAE5" stroke-width="3"/>' +
    '<g transform="translate(26, 26) scale(1.1875)">' +
    '<path d="M12 39L32 49L52 39" stroke="#0F172A" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>' +
    '<path d="M12 28L32 38L52 28" stroke="#2563EB" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>' +
    '<path d="M32 7L52 17L32 27L12 17L32 7Z" fill="#16A34A" stroke="#FFFFFF" stroke-width="1.5" stroke-linejoin="round"/>' +
    '<circle cx="32" cy="17" r="4" fill="#FFFFFF"/>' +
    "</g>" +
    "</svg>"
  );
}

export function brandIconDataUri(): string {
  return `data:image/svg+xml,${encodeURIComponent(brandIconSvg())}`;
}

export function pageFooter(lang: UiLang = "en"): string {
  const [skill, health] = lang === "zh" ? ["技能包", "健康检查"] : ["Skill package", "Health"];
  return (
    '<footer class="site-foot">' +
    '<div class="foot-links">' +
    `<a href="/download/skill.zip" data-i18n="foot_skill">${skill}</a>` +
    `<a href="/v1/health" data-i18n="foot_health">${health}</a>` +
    "</div>" +
    `<div class="foot-powered">Powered by <span class="foot-name">${BRAND_NAME}</span>` +
    '<a class="foot-github" href="https://github.com/anonsaber/memit" ' +
    'target="_blank" rel="noopener" aria-label="GitHub" title="GitHub">' +
    `${svgIcon("github")}</a></div>` +
    "</footer>"
  );
}

export function faviconLink(): string {
  return (
    '<link rel="icon" type="image/svg+xml" href="/favicon.svg">\n' +
    '<link rel="icon" type="image/png" sizes="256x256" href="/icon.png">\n' +
    '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">'
  );
}
