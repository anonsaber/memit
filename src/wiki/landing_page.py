"""Self-contained landing page served on GET / for browser navigation.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.

This is a promo page, not a manual. It assumes the visitor knows
nothing about Memit, wikis, or MCP. Structure follows the
landing-page-design skill, Part A first: headline (a complaint in the
visitor's own voice, not an outcome slogan), subheadline (what and
who), one primary CTA, and the footer entry points. Explanatory sections
were removed at the owner's request: headline, one core sentence,
CTA, necessary links, nothing else. Every technical detail (field names, field count,
stack, endpoints) lives behind the install button or in the footer,
the way Apple and Google defer specs to a deeper page. Copy follows
stop-slop-zh: plain sentences, concrete, no slogans, nothing
invented. The page is one HTML document with inline CSS and JS: no
external requests, no web fonts, no analytics. It is bilingual
(Chinese/English, frontend only) and picks its language from the
browser language first, then the browser timezone, falling back to
English.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping

from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, page_footer, svg_icon

_LANDING_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="Paste something in and Memit keeps it. Three months later, it's still there.">
<link rel="canonical" href="https://memit.motofans.club/">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Memit">
<meta property="og:title" content="Memit">
<meta property="og:description" content="Evidence-backed, AI-native structured wiki built for AI agents first — and auditable by humans.">
<meta property="og:url" content="https://memit.motofans.club/">
<meta property="og:image" content="https://memit.motofans.club/og-image.webp">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="Memit">
<meta name="twitter:description" content="Evidence-backed, AI-native structured wiki built for AI agents first — and auditable by humans.">
<meta name="twitter:image" content="https://memit.motofans.club/og-image.webp">
<script type="application/ld+json">__JSON_LD__</script>
<title>Memit</title>
__FAVICON__
<style>
__PAGE_STYLE__
:root{--ease-out:cubic-bezier(0.22,1,0.36,1)}
html{-webkit-text-size-adjust:100%}
.page-shell{
  min-height:100dvh;display:grid;
  grid-template-columns:minmax(0,44%) minmax(0,56%);
}
/* Left panel: logo and the flow on a ledger surface. Ruled lines and
   sparse corner nodes carry the richness; nothing sits behind card
   text, readability first. */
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
@media (prefers-color-scheme:dark){
  }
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

/* Flow animation: how a page gets in. Pure CSS, ambient loop.
   Cards are opaque on a clean surface; each step carries one color,
   the same chip colors as /admin. */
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
  /* The flow panel is for PC / large displays only; on mobile the
     page is copy-first. */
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
@media (prefers-reduced-motion:reduce){
  }
</style>
</head>
<body>
<div class="page-shell">
  <aside class="side-art" aria-hidden="true">
    <svg class="side-nodes tr" width="120" height="120" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M20 100 L60 55 L105 70 M60 55 L85 15" stroke-dasharray="3 5"/><circle cx="20" cy="100" r="4" fill="currentColor" stroke="none"/><circle cx="60" cy="55" r="5" fill="currentColor" stroke="none"/><circle cx="105" cy="70" r="4" fill="currentColor" stroke="none"/><circle cx="85" cy="15" r="3" fill="currentColor" stroke="none"/></svg>
    <svg class="side-nodes bl" width="120" height="120" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M20 100 L60 55 L105 70 M60 55 L85 15" stroke-dasharray="3 5"/><circle cx="20" cy="100" r="4" fill="currentColor" stroke="none"/><circle cx="60" cy="55" r="5" fill="currentColor" stroke="none"/><circle cx="105" cy="70" r="4" fill="currentColor" stroke="none"/><circle cx="85" cy="15" r="3" fill="currentColor" stroke="none"/></svg>
    <div class="flow-brand">__BRAND_MARK__<span class="brand-text"><span class="brand-name">Memit<span class="dot">.</span></span><span class="brand-tag" data-i18n="brand_tag">The AI wiki that refuses to store lies</span></span></div>
    <div class="flow">
      <div class="flow-card c1"><span class="flow-chip">__ICON_CPU__</span><div class="flow-body"><div class="flow-head"><span class="flow-step">01</span><span class="flow-title" data-i18n="flow_1">An agent submits a page</span></div><small data-i18n="flow_1s">Over MCP, like any other tool call</small></div></div>
      <div class="flow-link l1"></div>
      <div class="flow-card c2"><span class="flow-chip">__ICON_CHECK__</span><div class="flow-body"><div class="flow-head"><span class="flow-step">02</span><span class="flow-title" data-i18n="flow_2">Flat contract check</span><span class="flow-pct"></span></div><div class="flow-bar"><i></i></div><small data-i18n="flow_2s">30+ fields, all on one page</small></div></div>
      <div class="flow-link l2"></div>
      <div class="flow-card c3"><span class="flow-chip">__ICON_SHIELD__</span><div class="flow-body"><div class="flow-head"><span class="flow-step">03</span><span class="flow-title" data-i18n="flow_3">Server review sends it back</span></div><small data-i18n="flow_3s">A claim with no evidence behind it</small></div></div>
      <div class="flow-link back"></div>
      <div class="flow-card c4"><span class="flow-chip">__ICON_CHECK__</span><div class="flow-body"><div class="flow-head"><span class="flow-step">04</span><span class="flow-title" data-i18n="flow_4">Filled in, submitted again</span></div><small data-i18n="flow_4s">Evidence attached this time</small></div></div>
      <div class="flow-link l4"></div>
      <div class="flow-card c5"><span class="flow-chip">__ICON_LOGO__</span><div class="flow-body"><div class="flow-head"><span class="flow-step">05</span><span class="flow-title" data-i18n="flow_5">Saved into the graph</span></div><div class="flow-graph"><i></i><i></i><i></i><i></i><i></i></div><small data-i18n="flow_5s">Linked in every direction, findable later</small></div></div>
    </div>
  </aside>
<div class="wrap">
  <header class="top">
    <div class="wordmark">__BRAND_MARK__<span>Memit<span class="dot">.</span></span></div>
    <div class="top-actions">
      <a class="icon-btn" id="dashLink" href="/dash" aria-label="Sign in" title="Sign in">__LOGIN_ICON__</a>
      <button class="icon-btn" id="langToggle" type="button" aria-label="Switch language" title="Switch language">__GLOBE_ICON__</button>
    </div>
  </header>

  <main>
    <div class="hero">
      <h1 data-i18n="hero_headline">Every time I dig through old notes, I can't find the one I want.</h1>
      <p class="sub" data-i18n="hero_sub">Paste something in and Memit keeps it. Three months later, it's still there.</p>
      <div class="cta-row">
        <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_connect">Connect Memit to your AI</button>
      </div>
    </div>

  </main>

  __FOOTER__
</div>
</div>


<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">Connect Memit to your AI</h2>
    <p data-i18n="modal_body">Copy this to your AI.</p>
    <textarea id="installPrompt" readonly></textarea>
    <div class="cta-row">
      <button class="btn btn-primary" id="copyPromptBtn" type="button" data-i18n="modal_copy">Copy</button>
      <a class="btn btn-ghost" href="/download/skill.zip" data-i18n="modal_download">Download skill.zip</a>
      <button class="btn btn-ghost" id="closeModalBtn" type="button" data-i18n="modal_close">Close</button>
    </div>
  </div>
</div>
<div class="toast" id="toast" role="status"></div>

<script>
(function () {
  var I18N = {
    en: {
      title: "Memit",
      hero_headline: "Every time I dig through old notes, I can't find the one I want.",
      hero_sub: "Paste something in and Memit keeps it. Three months later, it's still there.",
      cta_connect: "Connect Memit to your AI",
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
      modal_title: "Connect Memit to your AI",
      modal_body: "Copy this to your AI.",
      modal_copy: "Copy",
      modal_download: "Download skill.zip",
      modal_close: "Close",
      copied: "Copied",
      sign_in: "Sign in",
      toggle_label: "Switch language",
      prompt: "Install the Memit skill (package: __ORIGIN__/download/skill.zip). Once installed, ask me first: 1) am I deploying my own Memit instance, or 2) connecting to an existing instance (confirm I already have an account, or check whether open self-registration is enabled via GET /api/v1/auth/status or MCP check_registration_status first). Details are inside the package."
    },
    zh: {
      title: "Memit",
      hero_headline: "每次翻旧笔记，都找不到要找的那篇",
      hero_sub: "东西粘进来，Memit 记好。三个月后还找得到。",
      cta_connect: "把 Memit 接进你的 AI",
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
      modal_title: "把 Memit 接进你的 AI",
      modal_body: "复制给你的 AI 就行。",
      modal_copy: "复制",
      modal_download: "下载 skill.zip",
      modal_close: "关闭",
      copied: "已复制",
      sign_in: "登录",
      toggle_label: "切换语言",
      prompt: "帮我装上 Memit 技能（技能包：__ORIGIN__/download/skill.zip）。装好后请先问我：1）要自己部署一套新的 Memit，还是 2）连接别人的已有实例（请确认我已有账号，或先通过 GET /api/v1/auth/status 或 MCP check_registration_status 检查对方是否开放自助注册）。细节都在技能包里。"
    }
  };
  var ZH_TIMEZONES = ["Asia/Shanghai", "Asia/Taipei", "Asia/Hong_Kong", "Asia/Macau", "Asia/Singapore"];
  var lang = "en";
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
"""


# Server-side mirror of the client-side I18N `zh` dictionary in the template
# below. It renders the initial HTML in Chinese for crawlers that do not run
# JavaScript; the client-side language toggle keeps working. A regression
# test compares every value here against the JavaScript dictionary, so the
# two copies cannot drift silently.
_LANDING_ZH: dict[str, str] = {
    "hero_headline": "每次翻旧笔记，都找不到要找的那篇",
    "hero_sub": "东西粘进来，Memit 记好。三个月后还找得到。",
    "cta_connect": "把 Memit 接进你的 AI",
    "brand_tag": "拒绝存假话的 AI wiki",
    "flow_1": "执行器提交一页",
    "flow_1s": "走 MCP，和调用别的工具一样",
    "flow_2": "扁平契约校验",
    "flow_2s": "30 多个字段，全在一页上",
    "flow_3": "服务端审核，退回",
    "flow_3s": "有一条说法没有证据",
    "flow_4": "补全，再交一次",
    "flow_4s": "这次把证据带上了",
    "flow_5": "存入图谱",
    "flow_5s": "每个方向都连着，以后找得回来",
    "foot_skill": "技能包",
    "foot_health": "健康检查",
    "modal_title": "把 Memit 接进你的 AI",
    "modal_body": "复制给你的 AI 就行。",
    "modal_copy": "复制",
    "modal_download": "下载 skill.zip",
    "modal_close": "关闭",
    "toggle_label": "切换语言",
    "sign_in": "登录",
}

_JSON_LD_EN_DESCRIPTION = (
    "Evidence-backed, AI-native structured wiki built for AI agents first "
    "and auditable by humans."
)


def _json_ld(lang: str) -> str:
    """Render the JSON-LD SoftwareApplication block for the requested language."""
    description = _LANDING_ZH["hero_sub"] if lang == "zh" else _JSON_LD_EN_DESCRIPTION
    payload = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "Memit",
        "url": "https://memit.motofans.club/",
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Cloudflare Workers",
        "license": "https://opensource.org/licenses/MIT",
        "description": description,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def server_lang_from_accept_language(accept_language: str) -> str:
    """Return "zh" when the request's primary language is Chinese, else "en".

    Only the first language tag is considered; the client-side detector
    (stored preference, browser language, timezone) still decides the
    language for real browsers.
    """
    first = accept_language.split(",")[0].strip().lower()
    return "zh" if first.startswith("zh") else "en"


LANG_COOKIE = "memit-lang"


def lang_from_cookie(cookie_header: str) -> str:
    """Return the user's saved UI language from the cookie, or ""."""
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == LANG_COOKIE and value.strip().lower() in {"en", "zh"}:
            return value.strip().lower()
    return ""


def resolve_ui_lang(query_lang: str, cookie_header: str, accept_language: str) -> str:
    """Saved user choice wins: explicit ?lang=, then cookie, then browser."""
    raw = query_lang.strip().lower()
    if raw in {"en", "zh"}:
        return raw
    saved = lang_from_cookie(cookie_header)
    if saved:
        return saved
    return server_lang_from_accept_language(accept_language)


def lang_cookie_header(lang: str, secure: bool) -> str:
    attrs = f"{LANG_COOKIE}={lang}; Path=/; Max-Age=31536000; SameSite=Lax"
    return attrs + "; Secure" if secure else attrs


_I18N_TEXT_RE = re.compile(r'(<[^>]*data-i18n="([^"]+)"[^>]*>)([^<]*)(<)')


def _apply_server_lang(rendered: str, lang: str) -> str:
    """Set the landing page's initial HTML language for crawlers.

    Only the Chinese render changes anything: it swaps the document
    language, the `data-i18n` element texts, and the language toggle label
    for the Chinese strings. English is the template's own language, so it
    passes through unchanged.
    """
    if lang != "zh":
        return rendered
    out = rendered.replace('<html lang="en">', '<html lang="zh-CN">', 1)

    def _replace_i18n(match: re.Match[str]) -> str:
        text = _LANDING_ZH.get(match.group(2))
        if text is None:
            return match.group(0)
        return match.group(1) + html.escape(text) + match.group(4)

    out = _I18N_TEXT_RE.sub(_replace_i18n, out)
    out = out.replace(
        'aria-label="Sign in" title="Sign in"',
        'aria-label="登录" title="登录"',
        1,
    )
    out = out.replace(
        'aria-label="Switch language" title="Switch language"',
        f'aria-label="{html.escape(_LANDING_ZH["toggle_label"])}" '
        f'title="{html.escape(_LANDING_ZH["toggle_label"])}"',
        1,
    )
    return out


_LANDING_HTML_CACHE: dict[str, str] = {}


def build_landing_html(build_info: Mapping[str, str], field_count: int, lang: str) -> str:
    """Render the landing page, cached per language (static per deploy)."""
    cached = _LANDING_HTML_CACHE.get(lang)
    if cached is None:
        cached = _render_landing_html(build_info, field_count, lang)
        _LANDING_HTML_CACHE.clear()  # single-entry: keep only the latest language resident
        _LANDING_HTML_CACHE[lang] = cached
    return cached


def _render_landing_html(build_info: Mapping[str, str], field_count: int, lang: str) -> str:
    """Render the landing page.

    `build_info` and `field_count` are accepted for call-site compatibility;
    the promo page renders neither build metadata nor the field count.
    `lang` is "en" or "zh": it sets the initial HTML language (and the
    JSON-LD description) for crawlers; the client-side language toggle
    keeps working.
    """
    rendered = _LANDING_TEMPLATE.replace("__PAGE_STYLE__", PAGE_STYLE)
    rendered = rendered.replace("__FAVICON__", favicon_link())
    rendered = rendered.replace("__BRAND_MARK__", brand_mark())
    rendered = rendered.replace("__LOGIN_ICON__", svg_icon("user"))
    rendered = rendered.replace("__ICON_CPU__", svg_icon("cpu"))
    rendered = rendered.replace("__ICON_CHECK__", svg_icon("check"))
    rendered = rendered.replace("__ICON_SHIELD__", svg_icon("shield"))
    rendered = rendered.replace("__ICON_LOGO__", svg_icon("logo"))
    rendered = rendered.replace("__FOOTER__", page_footer(lang))
    rendered = rendered.replace("__GLOBE_ICON__", svg_icon("globe"))
    rendered = rendered.replace("__JSON_LD__", _json_ld(lang), 1)
    return _apply_server_lang(rendered, lang)
