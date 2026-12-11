/**
 * Self-contained landing page served on GET / for browser navigation.
 *
 * Uses a single bilingual dictionary (LANDING_I18N) for both server-side
 * initial render and client-side language toggling, avoiding mirrored copy drift.
 */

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

export const LANDING_I18N: Record<UiLang, Record<string, string>> = {
  en: {
    title: BRAND_NAME,
    hero_headline: "Every time I dig through old notes, I can't find the one I want.",
    hero_sub: `Paste something in and ${BRAND_NAME} keeps it. Three months later, it's still there.`,
    cta_connect: `Connect ${BRAND_NAME} to your AI`,
    brand_tag: "The AI wiki that refuses to store lies",
    flow_1: "An agent submits a page",
    flow_1s: "Over MCP, like any other tool call",
    flow_2: "Flat contract check",
    flow_2s: "30+ fields, all on one page",
    flow_3: "Server review sends it back",
    flow_3s: "A claim with no evidence behind it",
    flow_4: "Filled in, submitted again",
    flow_4s: "Evidence attached this time",
    flow_5: "Saved into the graph",
    flow_5s: "Linked in every direction, findable later",
    foot_skill: "Skill package",
    foot_health: "Health",
    modal_title: `Connect ${BRAND_NAME} to your AI`,
    modal_body: "Copy this to your AI.",
    modal_copy: "Copy",
    modal_download: "Download skill.zip",
    modal_close: "Close",
    copied: "Copied",
    sign_in: "Sign in",
    toggle_label: "Switch language",
    prompt: `Install the ${BRAND_NAME} skill (package: __ORIGIN__/download/skill.zip). Once installed, ask me first: 1) am I deploying my own ${BRAND_NAME} instance, or 2) connecting to an existing instance (confirm I already have an account, or check whether open self-registration is enabled via GET /api/v1/auth/status or MCP check_registration_status first). Details are inside the package.`,
  },
  zh: {
    title: BRAND_NAME,
    hero_headline: "每次翻旧笔记，都找不到要找的那篇",
    hero_sub: `东西粘进来，${BRAND_NAME} 记好。三个月后还找得到。`,
    cta_connect: `把 ${BRAND_NAME} 接进你的 AI`,
    brand_tag: "拒绝存假话的 AI wiki",
    flow_1: "执行器提交一页",
    flow_1s: "走 MCP，和调用别的工具一样",
    flow_2: "扁平契约校验",
    flow_2s: "30 多个字段，全在一页上",
    flow_3: "服务端审核，退回",
    flow_3s: "有一条说法没有证据",
    flow_4: "补全，再交一次",
    flow_4s: "这次把证据带上了",
    flow_5: "存入图谱",
    flow_5s: "每个方向都连着，以后找得回来",
    foot_skill: "技能包",
    foot_health: "健康检查",
    modal_title: `把 ${BRAND_NAME} 接进你的 AI`,
    modal_body: "复制给你的 AI 就行。",
    modal_copy: "复制",
    modal_download: "下载 skill.zip",
    modal_close: "关闭",
    copied: "已复制",
    sign_in: "登录",
    toggle_label: "切换语言",
    prompt: `帮我装上 ${BRAND_NAME} 技能（技能包：__ORIGIN__/download/skill.zip）。装好后请先问我：1）要自己部署一套新的 ${BRAND_NAME}，还是 2）连接别人的已有实例（请确认我已有账号，或先通过 GET /api/v1/auth/status 或 MCP check_registration_status 检查对方是否开放自助注册）。细节都在技能包里。`,
  },
};

const JSON_LD_EN_DESCRIPTION =
  "Evidence-backed, AI-native structured wiki built for AI agents first and auditable by humans.";

function buildJsonLd(lang: UiLang): string {
  const description = lang === "zh" ? LANDING_I18N.zh.hero_sub : JSON_LD_EN_DESCRIPTION;
  return JSON.stringify({
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    name: BRAND_NAME,
    url: "https://memit.motofans.club/",
    applicationCategory: "DeveloperApplication",
    operatingSystem: "Cloudflare Workers",
    license: "https://opensource.org/licenses/MIT",
    description,
  });
}

const LANDING_CSS = `
:root{--ease-out:cubic-bezier(0.22,1,0.36,1)}
html{-webkit-text-size-adjust:100%}
.page-shell{
  min-height:100dvh;display:grid;
  grid-template-columns:minmax(0,44%) minmax(0,56%);
}
.side-art{
  position:sticky;top:0;height:100dvh;overflow:hidden;
  border-right:1px solid var(--line);background-color:var(--surface-2);
  background-image:repeating-linear-gradient(to bottom,
    transparent 0,transparent 31px,
    color-mix(in srgb,var(--line) 55%,transparent) 31px,
    color-mix(in srgb,var(--line) 55%,transparent) 32px);
}
.side-nodes{position:absolute;color:var(--accent);opacity:.28;pointer-events:none}
.side-nodes.tr{top:24px;right:24px}
.side-nodes.bl{bottom:24px;left:24px;transform:rotate(180deg)}
.wrap{width:100%;max-width:46rem;margin:0 auto;padding:0 3rem;min-width:0;display:flex;flex-direction:column;min-height:100dvh}
.wrap main{flex:1}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:24px 0;border-bottom:1px solid var(--line);
}
.wordmark{display:inline-flex;align-items:center;gap:12px}
.wordmark .dot{color:var(--accent)}
.top-actions{display:flex;align-items:center;gap:8px;flex-shrink:0}
.hero{padding-top:4rem}
.hero h1{
  margin:0;max-width:40rem;font-size:2.5rem;line-height:1.2;
  font-weight:600;letter-spacing:-.02em;text-wrap:balance;
}
.hero .sub{
  margin:1.5rem 0 0;max-width:36rem;font-size:1.125rem;line-height:1.65;
  color:var(--muted);text-wrap:pretty;
}
.cta-row{display:flex;flex-wrap:wrap;gap:12px;margin-top:2rem}
.btn-primary{background:var(--accent);color:var(--on-accent);border:1px solid transparent}
.btn-primary:hover{background:var(--accent-hover)}
.hero .btn{min-height:52px;padding:14px 28px;border-radius:12px;font-size:1rem;font-weight:600}
.modal-backdrop{
  position:fixed;inset:0;background:rgba(11,13,20,.5);z-index:50;
  display:none;align-items:flex-start;justify-content:center;padding:4rem 1rem 1rem;
}
.modal-backdrop.open{display:flex}
.modal{
  width:100%;max-width:36rem;background:var(--surface);color:var(--text);
  border:1px solid var(--line);border-radius:16px;padding:32px;
  box-shadow:0 24px 48px rgba(17,24,39,.18);
}
.modal h2{margin:0 0 .5rem;font-size:1.25rem;line-height:1.4;font-weight:600}
.modal p{margin:0 0 1rem;color:var(--muted)}
.modal textarea{
  width:100%;min-height:8rem;resize:vertical;
  font:inherit;font-size:.875rem;line-height:1.6;
  color:var(--text);background:var(--surface-2);
  border:1px solid var(--line-strong);border-radius:12px;padding:12px 16px;
}
.modal textarea:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.modal .cta-row{margin-top:1.25rem}
.flow-brand{
  position:absolute;top:40px;left:40px;display:flex;align-items:center;gap:16px;
  color:var(--text);
}
.flow-brand .brand-mark{width:56px;height:56px;border-radius:16px}
.flow-brand .brand-mark svg{width:36px;height:36px}
.flow-brand .brand-text{display:flex;flex-direction:column;gap:2px}
.flow-brand .brand-name{font-size:1.875rem;font-weight:600;letter-spacing:-.01em;line-height:1.15}
.flow-brand .brand-tag{font-size:.875rem;color:var(--muted);line-height:1.4}
.flow-brand .dot{color:var(--accent)}
.flow{
  position:absolute;inset:0;display:flex;flex-direction:column;
  align-items:center;justify-content:center;gap:0;padding:128px 32px 48px;
}
.flow-card{
  --step:var(--accent);
  width:min(360px,100%);padding:16px 20px;border-radius:16px;
  background:var(--surface);
  border:1px solid var(--line-strong);
  box-shadow:0 4px 16px rgba(17,24,39,.07);
  display:flex;gap:14px;align-items:flex-start;
  font-size:.9375rem;line-height:1.45;color:var(--text);
  opacity:.86;animation:flow-on 14s var(--ease-out) infinite;
}
.flow-card.c2{--step:#0e7490}
.flow-card.c3{--step:#b45309}
.flow-card.c4{--step:#15803d}
.flow-card.c5{--step:#db2777}
@media (prefers-color-scheme:dark){
  .flow-card{box-shadow:none}
  .flow-card.c2{--step:#67e8f9}
  .flow-card.c3{--step:#fbbf24}
  .flow-card.c4{--step:#4ade80}
  .flow-card.c5{--step:#f472b6}
}
.flow-chip{
  flex-shrink:0;width:40px;height:40px;border-radius:12px;
  display:flex;align-items:center;justify-content:center;
  color:var(--step);
  background:color-mix(in srgb,var(--step) 13%,var(--surface));
  animation:flow-chip 14s var(--ease-out) infinite;
}
.flow-chip svg{width:20px;height:20px}
.flow-body{flex:1;min-width:0}
.flow-head{display:flex;align-items:baseline;gap:8px}
.flow-step{
  font-size:.75rem;font-weight:600;color:var(--step);
  font-variant-numeric:tabular-nums;letter-spacing:.04em;
}
.flow-title{font-weight:600}
.flow-card small{display:block;margin-top:2px;font-size:.8125rem;font-weight:400;color:var(--muted)}
.flow-link{position:relative;width:2px;height:28px;background:var(--line-strong)}
.flow-link::after{
  content:"";position:absolute;left:50%;top:0;width:6px;height:6px;
  border-radius:50%;background:var(--accent);
  transform:translate(-50%,0);opacity:0;
  animation:flow-dot 14s var(--ease-out) infinite;
}
.flow-link.l1::after{animation-delay:1.8s}
.flow-link.l2::after{animation-delay:4.2s}
.flow-link.l4::after{animation-delay:9s}
.flow-link.back{
  width:132px;height:28px;background:none;
  border-left:2px dashed var(--warn-text);border-bottom:2px dashed var(--warn-text);
  border-bottom-left-radius:14px;margin-right:228px;
  animation:flow-back 14s linear infinite;
}
.flow-link.back::after{
  content:"";position:absolute;left:-5px;top:-2px;width:0;height:0;
  border-left:4px solid transparent;border-right:4px solid transparent;
  border-bottom:7px solid var(--warn-text);background:none;border-radius:0;
  transform:none;opacity:.55;animation:flow-back-head 14s var(--ease-out) infinite;
}
.flow-bar{
  position:relative;height:8px;margin-top:12px;border-radius:4px;
  background:var(--surface-2);overflow:hidden;
}
.flow-bar i{display:block;height:100%;width:0;border-radius:4px;background:#0e7490;animation:flow-fill 14s var(--ease-out) infinite}
@media (prefers-color-scheme:dark){.flow-bar i{background:#67e8f9}}
.flow-bar::after{
  content:"";position:absolute;inset:0;
  background-image:repeating-linear-gradient(to right,
    transparent 0,transparent calc(10% - 1px),
    var(--surface) calc(10% - 1px),var(--surface) 10%);
}
.flow-pct{margin-left:auto;font-variant-numeric:tabular-nums;color:#0e7490;font-weight:600}
@media (prefers-color-scheme:dark){.flow-pct{color:#67e8f9}}
.flow-pct::after{content:"62%";animation:flow-pct 14s steps(1) infinite}
.flow-card.c1,.flow-card.c1 .flow-chip{animation-delay:0s}
.flow-card.c2,.flow-card.c2 .flow-chip{animation-delay:2.2s}
.flow-card.c3,.flow-card.c3 .flow-chip{animation-delay:4.6s}
.flow-card.c4,.flow-card.c4 .flow-chip{animation-delay:7s}
.flow-card.c5,.flow-card.c5 .flow-chip{animation-delay:9.4s}
@keyframes flow-on{
  0%,4%{opacity:.86;transform:none;border-color:var(--line-strong)}
  8%,20%{opacity:1;transform:translateY(-2px);
    border-color:color-mix(in srgb,var(--step) 55%,var(--line-strong));
    box-shadow:0 12px 28px rgba(17,24,39,.13)}
  26%,100%{opacity:.86;transform:none;border-color:var(--line-strong)}
}
@keyframes flow-chip{
  0%,4%{background:color-mix(in srgb,var(--step) 13%,var(--surface));color:var(--step)}
  8%,20%{background:var(--step);color:#ffffff}
  26%,100%{background:color-mix(in srgb,var(--step) 13%,var(--surface));color:var(--step)}
}
@keyframes flow-dot{
  0%,2%{opacity:0;transform:translate(-50%,0)}
  5%{opacity:1}
  11%,100%{opacity:0;transform:translate(-50%,22px)}
}
@keyframes flow-back{
  0%,32%{opacity:.45}
  38%,52%{opacity:1}
  58%,100%{opacity:.45}
}
@keyframes flow-back-head{
  0%,32%{opacity:.4;transform:translateY(14px)}
  42%,52%{opacity:1;transform:translateY(0)}
  58%,100%{opacity:.4;transform:translateY(0)}
}
@keyframes flow-fill{
  0%,16%{width:62%} 24%,58%{width:62%}
  66%,100%{width:100%}
}
@keyframes flow-pct{
  0%,58%{content:"62%"} 66%,100%{content:"100%"}
}
.flow-graph{position:relative;display:flex;gap:28px;margin-top:14px;align-items:center;padding-left:2px}
.flow-graph::before{
  content:"";position:absolute;left:7px;right:7px;top:50%;height:2px;
  background:var(--line-strong);transform:translateY(-50%);
}
.flow-graph i{position:relative;width:12px;height:12px;border-radius:50%;background:var(--accent);opacity:.35;animation:flow-node 14s var(--ease-out) infinite}
.flow-graph i:nth-child(2){background:#0e7490;animation-delay:.3s}
.flow-graph i:nth-child(3){background:#b45309;animation-delay:.6s}
.flow-graph i:nth-child(4){background:#15803d;animation-delay:.9s}
.flow-graph i:nth-child(5){background:#db2777;animation-delay:1.2s}
@keyframes flow-node{
  0%,66%{opacity:.35;transform:scale(1)}
  74%,92%{opacity:1;transform:scale(1.3)}
  100%{opacity:.35;transform:scale(1)}
}
@media (prefers-reduced-motion:reduce){
  .flow-card,.flow-chip,.flow-bar i,.flow-pct::after,.flow-graph i,
  .flow-link::after,.flow-link.back,.flow-link.back::after{animation:none}
  .flow-card{opacity:1}
  .flow-bar i{width:100%}
  .flow-pct::after{content:"100%"}
  .flow-graph i{opacity:1}
  .flow-link::after{display:none}
  .flow-link.back,.flow-link.back::after{opacity:1}
}
@media (max-width:59.99rem){
  .page-shell{display:block}
  .side-art{display:none}
  .wrap{max-width:56rem;padding:0 1.25rem}
  .hero{padding-top:2.5rem}
}
@media (max-width:40rem){
  .hero h1{font-size:1.875rem}
  .hero .sub{font-size:1.0625rem}
  .modal{padding:24px 20px}
  .modal-backdrop{padding-top:2rem}
}
`;

const landingHtmlCache = new Map<UiLang, string>();

export function buildLandingHtml(
  _buildInfo: Record<string, string>,
  _fieldCount: number,
  lang: UiLang,
): string {
  const cached = landingHtmlCache.get(lang);
  if (cached) return cached;
  const html = renderLandingHtml(lang);
  landingHtmlCache.set(lang, html);
  return html;
}

function renderLandingHtml(lang: UiLang): string {
  const t = LANDING_I18N[lang];
  const esc = escapeHtml;
  const htmlLang = lang === "zh" ? "zh-CN" : "en";
  const i18nJson = JSON.stringify(LANDING_I18N);

  return `<!DOCTYPE html>
<html lang="${htmlLang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="${esc(t.hero_sub!)}">
<link rel="canonical" href="https://memit.motofans.club/">
<meta property="og:type" content="website">
<meta property="og:site_name" content="${BRAND_NAME}">
<meta property="og:title" content="${BRAND_NAME}">
<meta property="og:description" content="Evidence-backed, AI-native structured wiki built for AI agents first — and auditable by humans.">
<meta property="og:url" content="https://memit.motofans.club/">
<meta property="og:image" content="https://memit.motofans.club/og-image.webp">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="${BRAND_NAME}">
<meta name="twitter:description" content="Evidence-backed, AI-native structured wiki built for AI agents first — and auditable by humans.">
<meta name="twitter:image" content="https://memit.motofans.club/og-image.webp">
<script type="application/ld+json">${buildJsonLd(lang)}</script>
<title>${BRAND_NAME}</title>
${faviconLink()}
<style>${PAGE_STYLE}${LANDING_CSS}</style>
</head>
<body>
<div class="page-shell">
  <aside class="side-art" aria-hidden="true">
    <svg class="side-nodes tr" width="120" height="120" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M20 100 L60 55 L105 70 M60 55 L85 15" stroke-dasharray="3 5"/><circle cx="20" cy="100" r="4" fill="currentColor" stroke="none"/><circle cx="60" cy="55" r="5" fill="currentColor" stroke="none"/><circle cx="105" cy="70" r="4" fill="currentColor" stroke="none"/><circle cx="85" cy="15" r="3" fill="currentColor" stroke="none"/></svg>
    <svg class="side-nodes bl" width="120" height="120" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M20 100 L60 55 L105 70 M60 55 L85 15" stroke-dasharray="3 5"/><circle cx="20" cy="100" r="4" fill="currentColor" stroke="none"/><circle cx="60" cy="55" r="5" fill="currentColor" stroke="none"/><circle cx="105" cy="70" r="4" fill="currentColor" stroke="none"/><circle cx="85" cy="15" r="3" fill="currentColor" stroke="none"/></svg>
    <div class="flow-brand">${brandMark()}<span class="brand-text"><span class="brand-name">${BRAND_NAME}<span class="dot">.</span></span><span class="brand-tag" data-i18n="brand_tag">${esc(t.brand_tag!)}</span></span></div>
    <div class="flow">
      <div class="flow-card c1"><span class="flow-chip">${svgIcon("cpu")}</span><div class="flow-body"><div class="flow-head"><span class="flow-step">01</span><span class="flow-title" data-i18n="flow_1">${esc(t.flow_1!)}</span></div><small data-i18n="flow_1s">${esc(t.flow_1s!)}</small></div></div>
      <div class="flow-link l1"></div>
      <div class="flow-card c2"><span class="flow-chip">${svgIcon("check")}</span><div class="flow-body"><div class="flow-head"><span class="flow-step">02</span><span class="flow-title" data-i18n="flow_2">${esc(t.flow_2!)}</span><span class="flow-pct"></span></div><div class="flow-bar"><i></i></div><small data-i18n="flow_2s">${esc(t.flow_2s!)}</small></div></div>
      <div class="flow-link l2"></div>
      <div class="flow-card c3"><span class="flow-chip">${svgIcon("shield")}</span><div class="flow-body"><div class="flow-head"><span class="flow-step">03</span><span class="flow-title" data-i18n="flow_3">${esc(t.flow_3!)}</span></div><small data-i18n="flow_3s">${esc(t.flow_3s!)}</small></div></div>
      <div class="flow-link back"></div>
      <div class="flow-card c4"><span class="flow-chip">${svgIcon("check")}</span><div class="flow-body"><div class="flow-head"><span class="flow-step">04</span><span class="flow-title" data-i18n="flow_4">${esc(t.flow_4!)}</span></div><small data-i18n="flow_4s">${esc(t.flow_4s!)}</small></div></div>
      <div class="flow-link l4"></div>
      <div class="flow-card c5"><span class="flow-chip">${svgIcon("logo")}</span><div class="flow-body"><div class="flow-head"><span class="flow-step">05</span><span class="flow-title" data-i18n="flow_5">${esc(t.flow_5!)}</span></div><div class="flow-graph"><i></i><i></i><i></i><i></i><i></i></div><small data-i18n="flow_5s">${esc(t.flow_5s!)}</small></div></div>
    </div>
  </aside>
<div class="wrap">
  <header class="top">
    <div class="wordmark">${brandMark()}<span>${BRAND_NAME}<span class="dot">.</span></span></div>
    <div class="top-actions">
      <a class="icon-btn" id="dashLink" href="/dash" aria-label="${esc(t.sign_in!)}" title="${esc(t.sign_in!)}">${svgIcon("user")}</a>
      <button class="icon-btn" id="langToggle" type="button" aria-label="${esc(t.toggle_label!)}" title="${esc(t.toggle_label!)}">${svgIcon("globe")}</button>
    </div>
  </header>

  <main>
    <div class="hero">
      <h1 data-i18n="hero_headline">${esc(t.hero_headline!)}</h1>
      <p class="sub" data-i18n="hero_sub">${esc(t.hero_sub!)}</p>
      <div class="cta-row">
        <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_connect">${esc(t.cta_connect!)}</button>
      </div>
    </div>
  </main>

  ${pageFooter(lang)}
</div>
</div>

<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">${esc(t.modal_title!)}</h2>
    <p data-i18n="modal_body">${esc(t.modal_body!)}</p>
    <textarea id="installPrompt" readonly></textarea>
    <div class="cta-row">
      <button class="btn btn-primary" id="copyPromptBtn" type="button" data-i18n="modal_copy">${esc(t.modal_copy!)}</button>
      <a class="btn btn-ghost" href="/download/skill.zip" data-i18n="modal_download">${esc(t.modal_download!)}</a>
      <button class="btn btn-ghost" id="closeModalBtn" type="button" data-i18n="modal_close">${esc(t.modal_close!)}</button>
    </div>
  </div>
</div>
<div class="toast" id="toast" role="status"></div>

<script>
(function () {
  var I18N = ${i18nJson};
  var ZH_TIMEZONES = ["Asia/Shanghai", "Asia/Taipei", "Asia/Hong_Kong", "Asia/Macau", "Asia/Singapore"];
  var lang = "${lang}";
  var origin = window.location.origin;

  function detectLang() {
    try {
      var m = document.cookie.match(/(?:^|; )memit-lang=(en|zh)(?:;|$)/);
      if (m) return m[1];
      var stored = window.localStorage.getItem("memit-lang");
      if (stored === "zh" || stored === "en") return stored;
    } catch (e) {}
    var nav = (window.navigator.language || "").toLowerCase();
    if (nav.indexOf("zh") === 0) return "zh";
    try {
      var tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
      if (ZH_TIMEZONES.indexOf(tz) !== -1) return "zh";
    } catch (e) {}
    return "en";
  }

  function applyLang(next) {
    lang = next;
    var dict = I18N[lang];
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.title = dict.title;
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i++) {
      var key = nodes[i].getAttribute("data-i18n");
      if (dict[key] !== undefined) nodes[i].textContent = dict[key];
    }
    var dash = document.getElementById("dashLink");
    dash.setAttribute("aria-label", dict.sign_in);
    dash.title = dict.sign_in;
    var toggle = document.getElementById("langToggle");
    toggle.setAttribute("aria-label", dict.toggle_label);
    toggle.title = dict.toggle_label;
    document.getElementById("installPrompt").value = dict.prompt.replace(/__ORIGIN__/g, origin);
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
    document.cookie = "memit-lang=" + lang + "; Path=/; Max-Age=31536000; SameSite=Lax" + (window.location.protocol === "https:" ? "; Secure" : "");
  }

  var toastTimer = null;
  function showToast(text) {
    var toast = document.getElementById("toast");
    toast.textContent = text;
    toast.classList.add("show");
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { toast.classList.remove("show"); }, 1800);
  }

  function copyText(text, done) {
    if (window.navigator.clipboard && window.navigator.clipboard.writeText) {
      window.navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
    } else {
      fallbackCopy(text);
      done();
    }
  }
  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(ta);
  }

  var backdrop = document.getElementById("modalBackdrop");
  var lastFocus = null;
  function openModal() {
    lastFocus = document.activeElement;
    backdrop.classList.add("open");
    document.getElementById("copyPromptBtn").focus();
  }
  function closeModal() {
    backdrop.classList.remove("open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  document.getElementById("langToggle").addEventListener("click", function () {
    applyLang(lang === "zh" ? "en" : "zh");
  });
  document.getElementById("installBtn").addEventListener("click", openModal);
  document.getElementById("closeModalBtn").addEventListener("click", closeModal);
  backdrop.addEventListener("click", function (e) { if (e.target === backdrop) closeModal(); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && backdrop.classList.contains("open")) closeModal();
  });
  document.getElementById("copyPromptBtn").addEventListener("click", function () {
    var text = document.getElementById("installPrompt").value;
    copyText(text, function () { showToast(I18N[lang].copied); });
  });

  applyLang(detectLang());
})();
</script>
</body>
</html>
`;
}
