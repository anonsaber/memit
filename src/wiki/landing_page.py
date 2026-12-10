"""Self-contained landing page served on GET / for browser navigation.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.

This is a promo page, not a manual. It assumes the visitor knows
nothing about memit, wikis, or MCP. Structure follows the
landing-page-design skill, Part A first: headline (a complaint in the
visitor's own voice, not an outcome slogan), subheadline (what and
who), one primary CTA, a positioning paragraph that states how memit
differs (built for AI, one page with 30+ elements, linked in every
direction), problem as a second complaint, two concrete benefits, and a floating CTA
that appears in the bottom-right corner once the hero CTA has
scrolled away. Every technical detail (field names, field count,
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

from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, svg_icon

_LANDING_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="Paste something in and memit keeps it. Three months later, it's still there.">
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
/* Left panel: logo and the flow, on a clean ledger surface. No art
   behind the cards; readability first. */
.side-art{
  position:sticky;top:0;height:100dvh;overflow:hidden;
  border-right:1px solid var(--line);background:var(--surface-2);
}
.wrap{width:100%;max-width:46rem;margin:0 auto;padding:0 3rem 4rem;min-width:0}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:24px 0;border-bottom:1px solid var(--line);
}
.wordmark{display:inline-flex;align-items:center;gap:12px;font-size:1.25rem;font-weight:600;letter-spacing:-.01em}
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
section.block{margin-top:4rem;padding-top:2.5rem;border-top:1px solid var(--line)}
section.block:first-of-type{border-top:none;padding-top:0}
section.block h2{
  margin:0 0 1rem;max-width:40rem;font-size:1.625rem;line-height:1.3;
  font-weight:600;letter-spacing:-.01em;text-wrap:balance;
}
.plain{margin:0 0 1rem;max-width:38rem;font-size:1.0625rem;line-height:1.7;text-wrap:pretty}
.plain:last-child{margin-bottom:0}
.benefits{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.benefit{
  background:var(--surface);border:1px solid var(--line);border-radius:16px;
  box-shadow:var(--shadow);padding:28px;
}
.benefit::before{
  content:"";display:block;width:32px;height:4px;border-radius:2px;
  margin-bottom:20px;background:var(--accent);
}
.benefit:nth-child(2)::before{background:#0e7490}
@media (prefers-color-scheme:dark){
  .benefit:nth-child(2)::before{background:#67e8f9}
}
.benefit h3{margin:0 0 8px;font-size:1.125rem;line-height:1.4;font-weight:600}
.benefit p{margin:0;line-height:1.65;color:var(--muted)}
footer.foot{
  margin-top:4rem;padding-top:1.5rem;border-top:1px solid var(--line);
  color:var(--muted);font-size:.875rem;
  display:flex;flex-wrap:wrap;gap:.5rem 1.5rem;
}
footer.foot a{color:var(--muted)}
footer.foot a:hover{color:var(--accent)}
.reveal{opacity:0;transform:translateY(.75rem);transition:opacity .6s var(--ease-out),transform .6s var(--ease-out)}
.reveal.in{opacity:1;transform:translateY(0)}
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
  font-size:1.75rem;font-weight:600;letter-spacing:-.01em;color:var(--text);
}
.flow-brand .brand-mark{width:48px;height:48px;border-radius:14px}
.flow-brand .brand-mark svg{width:30px;height:30px}
.flow-brand .dot{color:var(--accent)}
.flow{
  position:absolute;inset:0;display:flex;flex-direction:column;
  align-items:center;justify-content:center;gap:0;padding:112px 32px 48px;
}
.flow-card{
  width:min(340px,100%);padding:16px 20px 16px 24px;border-radius:14px;
  background:var(--surface);
  border:1px solid var(--line-strong);
  border-left:4px solid var(--accent);
  box-shadow:0 4px 16px rgba(17,24,39,.07);
  font-size:.9375rem;font-weight:600;line-height:1.45;color:var(--text);
  opacity:.82;animation:flow-on 14s var(--ease-out) infinite;
}
.flow-card.c2{border-left-color:#0e7490}
.flow-card.c3{border-left-color:#b45309}
.flow-card.c4{border-left-color:#15803d}
.flow-card.c5{border-left-color:#db2777}
@media (prefers-color-scheme:dark){
  .flow-card{box-shadow:none}
  .flow-card.c2{border-left-color:#67e8f9}
  .flow-card.c3{border-left-color:#fbbf24}
  .flow-card.c4{border-left-color:#4ade80}
  .flow-card.c5{border-left-color:#f472b6}
}
.flow-card small{display:block;margin-top:4px;font-size:.8125rem;font-weight:400;color:var(--muted)}
.flow-link{width:2px;height:24px;background:var(--line-strong)}
.flow-link.back{
  width:120px;height:24px;background:none;
  border-left:2px dashed var(--warn-text);border-bottom:2px dashed var(--warn-text);
  border-bottom-left-radius:12px;margin-right:220px;
}
.flow-bar{height:6px;margin-top:12px;border-radius:3px;background:var(--surface-2);overflow:hidden}
.flow-bar i{display:block;height:100%;width:0;border-radius:3px;background:#0e7490;animation:flow-fill 14s var(--ease-out) infinite}
@media (prefers-color-scheme:dark){.flow-bar i{background:#67e8f9}}
.flow-pct{float:right;font-variant-numeric:tabular-nums;color:var(--accent);font-weight:600}
.flow-pct::after{content:"62%";animation:flow-pct 14s steps(1) infinite}
.flow-card.c1{animation-delay:0s}.flow-card.c2{animation-delay:2.2s}
.flow-card.c3{animation-delay:4.6s}.flow-card.c4{animation-delay:7s}
.flow-card.c5{animation-delay:9.4s}
@keyframes flow-on{
  0%,4%{opacity:.82;transform:none}
  8%,20%{opacity:1;transform:translateY(-2px);box-shadow:0 10px 28px rgba(17,24,39,.13)}
  26%,100%{opacity:.82;transform:none}
}
@keyframes flow-fill{
  0%,16%{width:62%} 24%,58%{width:62%}
  66%,100%{width:100%}
}
@keyframes flow-pct{
  0%,58%{content:"62%"} 66%,100%{content:"100%"}
}
.flow-graph{display:flex;gap:12px;margin-top:12px;align-items:center}
.flow-graph i{width:10px;height:10px;border-radius:50%;background:var(--accent);opacity:.35;animation:flow-node 14s var(--ease-out) infinite}
.flow-graph i:nth-child(2){background:#0e7490;animation-delay:.3s}
.flow-graph i:nth-child(3){background:#b45309;animation-delay:.6s}
.flow-graph i:nth-child(4){background:#15803d;animation-delay:.9s}
.flow-graph i:nth-child(5){background:#db2777;animation-delay:1.2s}
@keyframes flow-node{
  0%,66%{opacity:.35;transform:scale(1)}
  74%,92%{opacity:1;transform:scale(1.25)}
  100%{opacity:.35;transform:scale(1)}
}
@media (prefers-reduced-motion:reduce){
  .flow-card,.flow-bar i,.flow-pct::after,.flow-graph i{animation:none}
  .flow-card{opacity:1}
  .flow-bar i{width:100%}
  .flow-pct::after{content:"100%"}
  .flow-graph i{opacity:1}
}
@media (max-width:59.99rem){
  .page-shell{display:block}
  /* The flow panel is for PC / large displays only; on mobile the
     page is copy-first. */
  .side-art{display:none}
  .wrap{max-width:56rem;padding:0 1.25rem 4rem}
  .hero{padding-top:2.5rem}
}
@media (max-width:40rem){
  .hero h1{font-size:1.875rem}
  .hero .sub{font-size:1.0625rem}
  section.block{margin-top:3rem;padding-top:2rem}
  section.block h2{font-size:1.375rem}
  .benefits{grid-template-columns:1fr}
  .benefit{padding:24px}
  .modal{padding:24px 20px}
  .modal-backdrop{padding-top:2rem}
}
@media (prefers-reduced-motion:reduce){
  .reveal{opacity:1;transform:none;transition:none}
}
</style>
</head>
<body>
<div class="page-shell">
  <aside class="side-art" aria-hidden="true">
    <div class="flow-brand">__BRAND_MARK__memit<span class="dot">.</span></div>
    <div class="flow">
      <div class="flow-card c1"><span data-i18n="flow_1">An agent submits a page</span><small data-i18n="flow_1s">Over MCP, like any other tool call</small></div>
      <div class="flow-link"></div>
      <div class="flow-card c2"><span data-i18n="flow_2">Flat contract check</span><span class="flow-pct"></span><div class="flow-bar"><i></i></div><small data-i18n="flow_2s">30+ fields, all on one page</small></div>
      <div class="flow-link"></div>
      <div class="flow-card c3"><span data-i18n="flow_3">Server review sends it back</span><small data-i18n="flow_3s">A claim with no evidence behind it</small></div>
      <div class="flow-link back"></div>
      <div class="flow-card c4"><span data-i18n="flow_4">Filled in, submitted again</span><small data-i18n="flow_4s">Evidence attached this time</small></div>
      <div class="flow-link"></div>
      <div class="flow-card c5"><span data-i18n="flow_5">Saved into the graph</span><div class="flow-graph"><i></i><i></i><i></i><i></i><i></i></div><small data-i18n="flow_5s">Linked in every direction, findable later</small></div>
    </div>
  </aside>
<div class="wrap">
  <header class="top">
    <div class="wordmark">__BRAND_MARK__memit<span class="dot">.</span></div>
    <div class="top-actions">
      <a class="icon-btn" id="dashLink" href="/dash" aria-label="Sign in" title="Sign in">__LOGIN_ICON__</a>
      <button class="icon-btn" id="langToggle" type="button" aria-label="Switch language" title="Switch language">__GLOBE_ICON__</button>
    </div>
  </header>

  <main>
    <div class="hero">
      <h1 data-i18n="hero_headline">Every time I dig through old notes, I can't find the one I want.</h1>
      <p class="sub" data-i18n="hero_sub">Paste something in and memit keeps it. Three months later, it's still there.</p>
      <div class="cta-row">
        <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_connect">Connect memit to your AI</button>
      </div>
    </div>

    <section class="block reveal">
      <p class="plain" data-i18n="positioning">Unlike a regular wiki, memit isn't primarily for people to read. It's for AI to use. Paste something in and the AI sorts it into one page with 30+ elements. Horizontal-Vertical Weaving: everything you save is linked together.</p>
    </section>

    <section class="block reveal">
      <h2 data-i18n="prob_h2">Found it, but can't remember why.</h2>
      <p class="plain" data-i18n="prob_scene">Copy something useful and paste it into a note. Three months later it turns up again, and what it is and why it was kept are a mystery.</p>
    </section>

    <section class="block reveal">
      <div class="benefits">
        <div class="benefit"><h3 data-i18n="b1_title">Find it back</h3><p data-i18n="b1_body">Can't remember the title? Search by the problem.</p></div>
        <div class="benefit"><h3 data-i18n="b2_title">Why it was kept, right on the page</h3><p data-i18n="b2_body">Every page keeps why it was kept, what problem it solved, and where it came from.</p></div>
      </div>
    </section>

  </main>

  <footer class="foot">
    <a href="/download/skill.zip" data-i18n="foot_skill">Skill package</a>
    <a href="/v1/health" data-i18n="foot_health">Health</a>
    <a href="https://github.com/anonsaber/memit" target="_blank" rel="noopener">GitHub</a>
  </footer>
</div>
</div>


<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">Connect memit to your AI</h2>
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
      hero_sub: "Paste something in and memit keeps it. Three months later, it's still there.",
      cta_connect: "Connect memit to your AI",
      positioning: "Unlike a regular wiki, memit isn't primarily for people to read. It's for AI to use. Paste something in and the AI sorts it into one page with 30+ elements. Horizontal-Vertical Weaving: everything you save is linked together.",
      prob_h2: "Found it, but can't remember why.",
      prob_scene: "Copy something useful and paste it into a note. Three months later it turns up again, and what it is and why it was kept are a mystery.",
      b1_title: "Find it back",
      b1_body: "Can't remember the title? Search by the problem.",
      b2_title: "Why it was kept, right on the page",
      b2_body: "Every page keeps why it was kept, what problem it solved, and where it came from.",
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
      modal_title: "Connect memit to your AI",
      modal_body: "Copy this to your AI.",
      modal_copy: "Copy",
      modal_download: "Download skill.zip",
      modal_close: "Close",
      copied: "Copied",
      toggle_label: "Switch language",
      prompt: "Install the memit skill (package: __ORIGIN__/download/skill.zip). Once installed, ask me first: 1) am I deploying my own memit instance, or 2) connecting to an existing instance (confirm I already have an account, or check whether open self-registration is enabled via GET /api/v1/auth/status or MCP check_registration_status first). Details are inside the package."
    },
    zh: {
      title: "Memit",
      hero_headline: "每次翻旧笔记，都找不到要找的那篇",
      hero_sub: "东西粘进来，memit 记好。三个月后还找得到。",
      cta_connect: "把 memit 接进你的 AI",
      positioning: "和普通 wiki 不一样，memit 不是主要给人看的，是给 AI 用的。东西粘进来，AI 帮你整理成一页，30 多个元素全在上面。连横合纵：存进来的东西都是连着的。",
      prob_h2: "翻出来了，也想不起来为什么",
      prob_scene: "复制了一段有用的东西，贴进笔记里。三个月后翻出来，想不起来它是什么、为什么留它。",
      b1_title: "按问题搜",
      b1_body: "标题想不起来也没关系。",
      b2_title: "为什么留它，写在上面",
      b2_body: "每一页都记着为什么留它、解决了什么问题、从哪儿来的。",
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
      modal_title: "把 memit 接进你的 AI",
      modal_body: "复制给你的 AI 就行。",
      modal_copy: "复制",
      modal_download: "下载 skill.zip",
      modal_close: "关闭",
      copied: "已复制",
      toggle_label: "切换语言",
      prompt: "帮我装上 memit 技能（技能包：__ORIGIN__/download/skill.zip）。装好后请先问我：1）要自己部署一套新的 memit，还是 2）连接别人的已有实例（请确认我已有账号，或先通过 GET /api/v1/auth/status 或 MCP check_registration_status 检查对方是否开放自助注册）。细节都在技能包里。"
    }
  };
  var ZH_TIMEZONES = ["Asia/Shanghai", "Asia/Taipei", "Asia/Hong_Kong", "Asia/Macau", "Asia/Singapore"];
  var lang = "en";
  var origin = window.location.origin;

  function detectLang() {
    try {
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
    var toggle = document.getElementById("langToggle");
    toggle.setAttribute("aria-label", dict.toggle_label);
    toggle.title = dict.toggle_label;
    document.getElementById("installPrompt").value = dict.prompt.replace(/__ORIGIN__/g, origin);
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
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

  if ("IntersectionObserver" in window) {
    var revealObserver = new IntersectionObserver(function (entries) {
      for (var i = 0; i < entries.length; i++) {
        if (entries[i].isIntersecting) {
          entries[i].target.classList.add("in");
          revealObserver.unobserve(entries[i].target);
        }
      }
    }, { threshold: 0.15 });
    var reveals = document.querySelectorAll(".reveal");
    for (var r = 0; r < reveals.length; r++) revealObserver.observe(reveals[r]);
  } else {
    var fallbackReveals = document.querySelectorAll(".reveal");
    for (var f = 0; f < fallbackReveals.length; f++) fallbackReveals[f].classList.add("in");
  }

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
    "hero_sub": "东西粘进来，memit 记好。三个月后还找得到。",
    "cta_connect": "把 memit 接进你的 AI",
    "positioning": "和普通 wiki 不一样，memit 不是主要给人看的，是给 AI 用的。东西粘进来，AI 帮你整理成一页，30 多个元素全在上面。连横合纵：存进来的东西都是连着的。",
    "prob_h2": "翻出来了，也想不起来为什么",
    "prob_scene": "复制了一段有用的东西，贴进笔记里。三个月后翻出来，想不起来它是什么、为什么留它。",
    "b1_title": "按问题搜",
    "b1_body": "标题想不起来也没关系。",
    "b2_title": "为什么留它，写在上面",
    "b2_body": "每一页都记着为什么留它、解决了什么问题、从哪儿来的。",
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
    "modal_title": "把 memit 接进你的 AI",
    "modal_body": "复制给你的 AI 就行。",
    "modal_copy": "复制",
    "modal_download": "下载 skill.zip",
    "modal_close": "关闭",
    "toggle_label": "切换语言",
}

_JSON_LD_EN_DESCRIPTION = (
    "Evidence-backed, AI-native structured wiki built for AI agents first "
    "and auditable by humans."
)


def _json_ld(lang: str) -> str:
    """Render the JSON-LD SoftwareApplication block for the requested language."""
    description = _LANDING_ZH["positioning"] if lang == "zh" else _JSON_LD_EN_DESCRIPTION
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


def build_landing_html(build_info: Mapping[str, str], field_count: int, lang: str) -> str:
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
    rendered = rendered.replace("__LOGIN_ICON__", svg_icon("login"))
    rendered = rendered.replace("__GLOBE_ICON__", svg_icon("globe"))
    rendered = rendered.replace("__JSON_LD__", _json_ld(lang), 1)
    return _apply_server_lang(rendered, lang)
