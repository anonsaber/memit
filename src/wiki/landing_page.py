"""Self-contained landing page served on GET / for browser navigation.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.

This is a promo page, not a manual. It assumes the visitor knows
nothing about memit, wikis, or MCP. Structure follows the
landing-page-design skill, Part A first: headline (a complaint in the
visitor's own voice, not an outcome slogan), subheadline (what and
who), one primary CTA, a positioning paragraph that states how memit
differs (built for AI, one page with 30+ elements, linked in every
direction), problem as a second complaint, two concrete benefits, a
one-line reassurance instead of numbered steps, and a floating CTA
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

from collections.abc import Mapping

_LANDING_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="Paste something in and memit keeps it. Three months later, it's still there.">
<title>Memit</title>
<style>
:root {
  --ink-950: #17171a; --ink-700: #3f3f46; --ink-500: #71717a;
  --paper: #fafaf7; --surface: #ffffff; --line: #e7e5e0;
  --accent-600: #2f4bd7; --accent-700: #2740b8; --accent-soft: #e9edfd;
  --color-bg: var(--paper); --color-surface: var(--surface);
  --color-text: var(--ink-950); --color-muted: var(--ink-500);
  --color-border: var(--line); --color-accent: var(--accent-600);
  --color-accent-hover: var(--accent-700); --color-accent-soft: var(--accent-soft);
  --color-on-accent: #ffffff;
  --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #121214; --surface: #1c1c1f; --line: #2c2c31;
    --ink-950: #f4f4f2; --ink-700: #c9c9c4; --ink-500: #9a9a94;
    --accent-600: #8ea2f8; --accent-700: #a9b8fa; --accent-soft: #232946;
    --color-on-accent: #14142a;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--color-bg); color: var(--color-text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif;
  font-size: 1rem; line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--color-accent); }
.wrap { width: 100%; max-width: 44rem; margin: 0 auto; padding: 0 2.5rem 4rem; }
.page-shell {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(0, 46%) minmax(0, 54%);
}
.side-art {
  position: sticky;
  top: 0;
  height: 100vh;
  overflow: hidden;
  border-right: 1px solid var(--color-border);
  background: #d7ebf2;
}
.side-art svg { display: block; width: 100%; height: 100%; }
.art-sky { fill: #d7ebf2; }
.art-cloud { fill: #eef7fa; }
.art-city { fill: #c6e0ea; }
.art-hill-back { fill: #8dc63f; }
.art-hill-front { fill: #a9d549; }
.art-hill-shade { fill: #95c53c; }
.art-trunk { stroke: #30472a; stroke-width: 4; stroke-linecap: round; }
.art-canopy-l { fill: #69b437; }
.art-canopy-r { fill: #559c2a; }
.art-weave { stroke: #2f4bd7; stroke-width: 2.5; stroke-opacity: 0.45; fill: none; }
.art-card { fill: #ffffff; stroke: #b8d3df; stroke-width: 2; }
.art-card-line { fill: #cfdbe6; }
.art-card-accent { fill: #2f4bd7; }
.art-node { fill: #2f4bd7; }
@media (prefers-color-scheme: dark) {
  .side-art { background: #16222f; }
  .art-sky { fill: #16222f; }
  .art-cloud { fill: #213244; }
  .art-city { fill: #1c2b3a; }
  .art-hill-back { fill: #2b4c28; }
  .art-hill-front { fill: #355e2e; }
  .art-hill-shade { fill: #2b4e25; }
  .art-trunk { stroke: #172415; }
  .art-canopy-l { fill: #417a34; }
  .art-canopy-r { fill: #346329; }
  .art-weave { stroke: #8ea2f8; stroke-opacity: 0.5; }
  .art-card { fill: #1c2430; stroke: #314357; }
  .art-card-line { fill: #3a4f66; }
  .art-card-accent { fill: #8ea2f8; }
  .art-node { fill: #8ea2f8; }
}
header.top {
  display: flex; align-items: center; justify-content: space-between;
  padding: 1rem 0; border-bottom: 1px solid var(--color-border);
}
.wordmark { font-size: 1.25rem; font-weight: 600; letter-spacing: -0.01em; }
.wordmark span { color: var(--color-accent); }
.lang-toggle {
  font: inherit; font-size: 0.875rem; cursor: pointer;
  background: var(--color-surface); color: var(--color-text);
  border: 1px solid var(--color-border); border-radius: 999px;
  padding: 0.375rem 0.875rem;
}
.lang-toggle:hover { border-color: var(--color-accent); }
.hero { padding-top: 2rem; }
.hero h1 {
  margin: 0; max-width: 42.5rem; font-size: 1.875rem; line-height: 1.2;
  font-weight: 600; letter-spacing: -0.01em; text-wrap: balance;
}
.hero .sub {
  margin: 1.5rem 0 0; max-width: 42.5rem; font-size: 1.125rem; line-height: 1.6;
  color: var(--color-text); text-wrap: pretty;
}
.cta-row { display: flex; flex-wrap: wrap; gap: 0.75rem; margin-top: 1.5rem; }
.btn {
  display: inline-flex; align-items: center; gap: 0.5rem;
  font: inherit; font-size: 1rem; font-weight: 600; cursor: pointer; text-decoration: none;
  border-radius: 0.625rem; padding: 0.5rem 0.75rem; border: 1px solid transparent;
}
.btn-primary { background: var(--color-accent); color: var(--color-on-accent); }
.btn-primary:hover { background: var(--color-accent-hover); }
.btn-primary:active { transform: scale(0.98); }
.btn-primary:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
.btn-ghost {
  background: var(--color-surface); color: var(--color-text);
  border-color: var(--color-border);
}
.btn-ghost:hover { border-color: var(--color-accent); }
.btn-ghost:active { transform: scale(0.98); }
.btn-ghost:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
.fab {
  position: fixed; right: 1.5rem; bottom: 1.5rem; z-index: 40;
  box-shadow: 0 0.25rem 1rem rgba(0, 0, 0, 0.2);
  opacity: 0; transform: translateY(0.5rem); pointer-events: none;
  transition: opacity 0.2s var(--ease-out), transform 0.2s var(--ease-out);
}
.fab.show { opacity: 1; transform: none; pointer-events: auto; }
section.block { margin-top: 3rem; }
section.block h2 {
  margin: 0 0 1rem; max-width: 42.5rem; font-size: 1.5rem; line-height: 1.3;
  font-weight: 600; letter-spacing: -0.01em; text-wrap: balance;
}
.plain { margin: 0 0 1rem; max-width: 38rem; font-size: 1rem; line-height: 1.6; }
.plain:last-child { margin-bottom: 0; }
.benefits { display: grid; gap: 1.5rem; }
.benefit h3 { margin: 0 0 0.25rem; font-size: 1.125rem; line-height: 1.4; font-weight: 600; }
.benefit p { margin: 0; font-size: 1rem; line-height: 1.6; color: var(--color-muted); }
.closing { margin-top: 1.5rem; }
footer.foot {
  margin-top: 3rem; padding-top: 1.5rem; border-top: 1px solid var(--color-border);
  color: var(--color-muted); font-size: 0.875rem;
  display: flex; flex-wrap: wrap; gap: 0.5rem 1.5rem;
}
footer.foot a { color: var(--color-muted); }
footer.foot a:hover { color: var(--color-accent); }
.reveal { opacity: 0; transform: translateY(0.75rem); transition: opacity 0.6s var(--ease-out), transform 0.6s var(--ease-out); }
.reveal.in { opacity: 1; transform: translateY(0); }
.modal-backdrop {
  position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45);
  display: none; align-items: flex-start; justify-content: center; padding: 4rem 1rem 1rem;
}
.modal-backdrop.open { display: flex; }
.modal {
  width: 100%; max-width: 36rem; background: var(--color-surface); color: var(--color-text);
  border: 1px solid var(--color-border); border-radius: 0.875rem; padding: 1.5rem;
  box-shadow: 0 1.5rem 3rem rgba(0, 0, 0, 0.25);
}
.modal h2 { margin: 0 0 0.5rem; font-size: 1.25rem; line-height: 1.4; font-weight: 600; }
.modal p { margin: 0 0 1rem; color: var(--color-muted); font-size: 1rem; }
.modal textarea {
  width: 100%; min-height: 8rem; resize: vertical;
  font: inherit; font-size: 0.875rem; line-height: 1.6;
  color: var(--color-text); background: var(--color-bg);
  border: 1px solid var(--color-border); border-radius: 0.5rem; padding: 0.75rem;
}
.modal .cta-row { margin-top: 1rem; }
.toast {
  position: fixed; left: 50%; bottom: 1.5rem; transform: translateX(-50%);
  background: var(--color-text); color: var(--color-bg);
  border-radius: 999px; padding: 0.5rem 1rem; font-size: 0.875rem;
  opacity: 0; pointer-events: none; transition: opacity 0.2s var(--ease-out);
}
.toast.show { opacity: 1; }
@media (max-width: 59.99rem) {
  .page-shell { display: block; }
  .side-art { display: none; }
  .wrap { max-width: 56rem; padding: 0 1.25rem 4rem; }
}
@media (max-width: 40rem) {
  .hero h1 { font-size: 1.5rem; }
  section.block h2 { font-size: 1.25rem; line-height: 1.3; }
}
@media (prefers-reduced-motion: reduce) {
  .toast { transition: none; }
  .fab { transition: none; }
  .reveal { opacity: 1; transform: none; transition: none; }
}
</style>
</head>
<body>
<div class="page-shell">
  <aside class="side-art" aria-hidden="true">
    <svg viewBox="0 0 800 1000" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg">
      <rect class="art-sky" width="800" height="1000"/>
      <!-- Soft geometric clouds -->
      <g class="art-cloud">
        <rect x="70" y="130" width="160" height="16" rx="8"/>
        <rect x="115" y="158" width="190" height="14" rx="7"/>
        <rect x="50" y="184" width="110" height="14" rx="7"/>
        <circle cx="255" cy="138" r="7"/>
        <circle cx="330" cy="165" r="6"/>
        <rect x="520" y="170" width="180" height="16" rx="8"/>
        <rect x="470" y="198" width="210" height="14" rx="7"/>
        <rect x="560" y="224" width="130" height="14" rx="7"/>
        <circle cx="445" cy="205" r="6"/>
        <rect x="120" y="340" width="150" height="14" rx="7"/>
        <rect x="85" y="366" width="130" height="12" rx="6"/>
        <circle cx="292" cy="347" r="5"/>
      </g>
      <!-- Subtle distant skyline -->
      <path class="art-city" d="M0 780 L0 650 L55 650 L55 610 L110 610 L110 660 L150 660 L150 585 L215 585 L215 645 L270 645 L270 605 L335 605 L335 655 L395 655 L395 575 L465 575 L465 645 L520 645 L520 615 L585 615 L585 660 L645 660 L645 595 L715 595 L715 650 L800 650 L800 780 Z"/>
      <!-- Horizontal-Vertical Weaving cards & connections -->
      <path class="art-weave" d="M250 320 H540 M395 230 V480 M250 320 L395 450 L540 320"/>
      <g>
        <rect class="art-card" x="155" y="260" width="150" height="104" rx="12"/>
        <rect class="art-card-accent" x="175" y="282" width="54" height="8" rx="4"/>
        <rect class="art-card-line" x="175" y="302" width="108" height="7" rx="3.5"/>
        <rect class="art-card-line" x="175" y="318" width="88" height="7" rx="3.5"/>
        <rect class="art-card-line" x="175" y="334" width="96" height="7" rx="3.5"/>
      </g>
      <g>
        <rect class="art-card" x="485" y="255" width="160" height="108" rx="12"/>
        <rect class="art-card-accent" x="505" y="278" width="64" height="8" rx="4"/>
        <rect class="art-card-line" x="505" y="298" width="118" height="7" rx="3.5"/>
        <rect class="art-card-line" x="505" y="314" width="94" height="7" rx="3.5"/>
        <rect class="art-card-line" x="505" y="330" width="108" height="7" rx="3.5"/>
      </g>
      <g>
        <rect class="art-card" x="315" y="408" width="165" height="110" rx="12"/>
        <rect class="art-card-accent" x="335" y="430" width="68" height="8" rx="4"/>
        <rect class="art-card-line" x="335" y="450" width="124" height="7" rx="3.5"/>
        <rect class="art-card-line" x="335" y="466" width="104" height="7" rx="3.5"/>
        <rect class="art-card-line" x="335" y="482" width="114" height="7" rx="3.5"/>
      </g>
      <circle class="art-node" cx="305" cy="312" r="6"/>
      <circle class="art-node" cx="485" cy="312" r="6"/>
      <circle class="art-node" cx="395" cy="408" r="6"/>
      <circle class="art-node" cx="395" cy="230" r="5"/>
      <!-- Rolling foreground hills & minimalist trees -->
      <path class="art-hill-back" d="M360 1000 C480 840, 640 815, 800 845 L800 1000 Z"/>
      <path class="art-hill-front" d="M0 855 C190 790, 460 805, 760 1000 L0 1000 Z"/>
      <rect class="art-hill-shade" x="165" y="885" width="110" height="12" rx="6"/>
      <rect class="art-hill-shade" x="210" y="910" width="130" height="12" rx="6"/>
      <rect class="art-hill-shade" x="180" y="936" width="90" height="12" rx="6"/>
      <!-- Left main tree -->
      <path class="art-canopy-l" d="M180 650 A58 58 0 0 0 180 766 Z"/>
      <path class="art-canopy-r" d="M180 650 A58 58 0 0 1 180 766 Z"/>
      <line class="art-trunk" x1="180" y1="716" x2="180" y2="832"/>
      <line class="art-trunk" x1="180" y1="736" x2="158" y2="714"/>
      <line class="art-trunk" x1="180" y1="726" x2="202" y2="706"/>
      <!-- Mid small tree -->
      <path class="art-canopy-l" d="M355 735 A34 34 0 0 0 355 803 Z"/>
      <path class="art-canopy-r" d="M355 735 A34 34 0 0 1 355 803 Z"/>
      <line class="art-trunk" x1="355" y1="774" x2="355" y2="844"/>
      <line class="art-trunk" x1="355" y1="786" x2="342" y2="773"/>
      <!-- Right trees -->
      <path class="art-canopy-l" d="M625 735 A22 32 0 0 0 625 799 Z"/>
      <path class="art-canopy-r" d="M625 735 A22 32 0 0 1 625 799 Z"/>
      <line class="art-trunk" x1="625" y1="774" x2="625" y2="844"/>
      <path class="art-canopy-l" d="M685 758 A18 26 0 0 0 685 810 Z"/>
      <path class="art-canopy-r" d="M685 758 A18 26 0 0 1 685 810 Z"/>
      <line class="art-trunk" x1="685" y1="790" x2="685" y2="846"/>
    </svg>
  </aside>
<div class="wrap">
  <header class="top">
    <div class="wordmark">memit<span>.</span></div>
    <button class="lang-toggle" id="langToggle" type="button" aria-label="Switch language / 切换语言">中文</button>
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
      <p class="plain" data-i18n="positioning">Unlike a regular wiki, memit isn't primarily for people to read. It's for AI to use. Paste something in and the AI sorts it into one page with 30+ elements. Horizontal-Vertical Weaving: everything you save is linked together. No matter where you start, you can find it.</p>
    </section>

    <section class="block reveal">
      <h2 data-i18n="prob_h2">Found it, but can't remember why.</h2>
      <p class="plain" data-i18n="prob_scene">Copy something useful and paste it into a note. Three months later it turns up again, and what it is and why it was kept are a mystery.</p>
      <p class="plain" data-i18n="prob_turn">That's what memit is for.</p>
    </section>

    <section class="block reveal">
      <h2 data-i18n="ben_h2">Why memit</h2>
      <div class="benefits">
        <div class="benefit"><h3 data-i18n="b1_title">Find it back</h3><p data-i18n="b1_body">Can't remember the title? Search by the problem.</p></div>
        <div class="benefit"><h3 data-i18n="b2_title">Why it was kept, right on the page</h3><p data-i18n="b2_body">Every page keeps why it was kept, what problem it solved, and where it came from.</p></div>
      </div>
      <p class="plain closing" data-i18n="closing_line">There's nothing to learn. Just paste it in.</p>
    </section>

  </main>

  <footer class="foot">
    <a href="/download/skill.zip" data-i18n="foot_skill">Skill package</a>
    <a href="/v1/health" data-i18n="foot_health">Health</a>
    <a href="https://github.com/anonsaber/memit" target="_blank" rel="noopener">GitHub</a>
  </footer>
</div>
</div>

<button class="btn btn-primary fab" id="fabBtn" type="button" data-i18n="cta_connect">Connect memit to your AI</button>

<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">Connect memit to your AI</h2>
    <p data-i18n="modal_body">Copy the text below to your AI and it will know how to connect to this memit.</p>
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
      positioning: "Unlike a regular wiki, memit isn't primarily for people to read. It's for AI to use. Paste something in and the AI sorts it into one page with 30+ elements. Horizontal-Vertical Weaving: everything you save is linked together. No matter where you start, you can find it.",
      prob_h2: "Found it, but can't remember why.",
      prob_scene: "Copy something useful and paste it into a note. Three months later it turns up again, and what it is and why it was kept are a mystery.",
      prob_turn: "That's what memit is for.",
      ben_h2: "Why memit",
      b1_title: "Find it back",
      b1_body: "Can't remember the title? Search by the problem.",
      b2_title: "Why it was kept, right on the page",
      b2_body: "Every page keeps why it was kept, what problem it solved, and where it came from.",
      closing_line: "There's nothing to learn. Just paste it in.",
      foot_skill: "Skill package",
      foot_health: "Health",
      modal_title: "Connect memit to your AI",
      modal_body: "Copy the text below to your AI and it will know how to connect to this memit.",
      modal_copy: "Copy",
      modal_download: "Download skill.zip",
      modal_close: "Close",
      copied: "Copied",
      toggle_label: "中文",
      prompt: "Install the memit skill so you can use my memit wiki. The package is here: __ORIGIN__/download/skill.zip — the details are inside."
    },
    zh: {
      title: "Memit",
      hero_headline: "每次翻旧笔记，都找不到要找的那篇",
      hero_sub: "东西粘进来，memit 记好。三个月后还找得到。",
      cta_connect: "把 memit 接进你的 AI",
      positioning: "和普通 wiki 不一样，memit 不是主要给人看的，是给 AI 用的。东西粘进来，AI 帮你整理成一页，30 多个元素全在上面。连横合纵：存进来的东西都是连着的，不管从哪儿想起，都能找到。",
      prob_h2: "翻出来了，也想不起来为什么",
      prob_scene: "复制了一段有用的东西，贴进笔记里。三个月后翻出来，想不起来它是什么、为什么留它。",
      prob_turn: "这就是 memit 要解决的事。",
      ben_h2: "为什么用 memit",
      b1_title: "按问题搜",
      b1_body: "标题想不起来也没关系，按当时遇到的问题搜就行。",
      b2_title: "为什么留它，写在上面",
      b2_body: "每一页都记着为什么留它、解决了什么问题、从哪儿来的。",
      closing_line: "不用学什么，粘进来就行。",
      foot_skill: "技能包",
      foot_health: "健康检查",
      modal_title: "把 memit 接进你的 AI",
      modal_body: "把下面这段话复制给你的 AI，它就知道怎么连上这个 memit。",
      modal_copy: "复制",
      modal_download: "下载 skill.zip",
      modal_close: "关闭",
      copied: "已复制",
      toggle_label: "EN",
      prompt: "帮我装上 memit 技能，这样你就能用我的 memit wiki 了。技能包在这里：__ORIGIN__/download/skill.zip，细节都在里面。"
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
    document.getElementById("langToggle").textContent = dict.toggle_label;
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
  document.getElementById("fabBtn").addEventListener("click", openModal);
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
    var fab = document.getElementById("fabBtn");
    var heroVisible = true;
    var footerVisible = false;
    function updateFab() {
      fab.classList.toggle("show", !heroVisible && !footerVisible);
    }
    var fabObserver = new IntersectionObserver(function (entries) {
      heroVisible = entries[0].isIntersecting;
      updateFab();
    });
    fabObserver.observe(document.getElementById("installBtn"));
    var footObserver = new IntersectionObserver(function (entries) {
      footerVisible = entries[0].isIntersecting;
      updateFab();
    });
    footObserver.observe(document.querySelector("footer.foot"));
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


def build_landing_html(build_info: Mapping[str, str], field_count: int) -> str:
    """Render the landing page.

    `build_info` and `field_count` are accepted for call-site compatibility;
    the promo page renders neither build metadata nor the field count.
    """
    return _LANDING_TEMPLATE
