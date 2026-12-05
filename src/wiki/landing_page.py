"""Self-contained landing page served on GET / for browser navigation.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.

This is a promo page, not a manual. It assumes the visitor knows
nothing about memit, wikis, or MCP. Structure follows the
landing-page-design skill, Part A first: headline (a complaint in the
visitor's own voice, not an outcome slogan), subheadline (what and
who), one primary CTA, the example page shown as the product, problem
as a second complaint, three concrete benefits, a one-line reassurance
instead of numbered steps, a tagline reveal, and a final CTA identical
to the top. Every technical detail (field names, field count, stack,
endpoints) lives behind the install button or in the footer, the way
Apple and Google defer specs to a deeper page. Copy follows
stop-slop-zh: plain sentences, concrete, no slogans, no second-person
"you", nothing invented. The page is one HTML document with inline
CSS and JS: no external requests, no web fonts, no analytics. It is
bilingual (Chinese/English, frontend only) and picks its language from
the browser language first, then the browser timezone, falling back to
English.
"""

from __future__ import annotations

from collections.abc import Mapping

_LANDING_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="Paste something in and memit keeps it. Three months later, search by the problem and find it.">
<title>memit · personal wiki on Cloudflare</title>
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
.wrap { max-width: 56rem; margin: 0 auto; padding: 0 1.25rem 4rem; }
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
.hero { padding-top: 3rem; }
.hero h1 {
  margin: 0; max-width: 42.5rem; font-size: 3.75rem; line-height: 1;
  font-weight: 600; letter-spacing: -0.02em; text-wrap: balance;
  background: linear-gradient(90deg, #000000, #666666);
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
@media (prefers-color-scheme: dark) {
  .hero h1 { background: linear-gradient(90deg, #ffffff, #9b9b9b); -webkit-background-clip: text; background-clip: text; }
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
.hero-visual { margin-top: 2rem; }
.hero-caption { margin: 0 0 0.75rem; font-size: 0.875rem; line-height: 1.4; color: var(--color-muted); }
.page-mock {
  background: var(--color-surface); border: 1px solid var(--color-border);
  border-radius: 0.75rem; padding: 1.5rem;
}
.pm-title { margin: 0; font-size: 1.25rem; line-height: 1.4; font-weight: 600; }
.pm-summary { margin: 0.75rem 0 0; font-size: 1rem; line-height: 1.6; }
.pm-tags { margin: 1rem 0 0; font-size: 0.875rem; line-height: 1.4; color: var(--color-muted); }
section.block { margin-top: 4rem; }
section.block h2 {
  margin: 0 0 1rem; max-width: 42.5rem; font-size: 2.25rem; line-height: 1.1;
  font-weight: 600; letter-spacing: -0.01em; text-wrap: balance;
}
.plain { margin: 0 0 1rem; max-width: 38rem; font-size: 1rem; line-height: 1.6; }
.plain:last-child { margin-bottom: 0; }
.benefits { display: grid; gap: 1.5rem; }
.benefit h3 { margin: 0 0 0.25rem; font-size: 1.25rem; line-height: 1.4; font-weight: 600; }
.benefit p { margin: 0; font-size: 1rem; line-height: 1.6; color: var(--color-muted); }
.closing { margin-top: 1.5rem; }
.tagline { margin-top: 4rem; }
.tagline-line {
  margin: 0; max-width: 42.5rem; font-size: 2.25rem; line-height: 1.1;
  font-weight: 600; letter-spacing: -0.01em; text-wrap: balance;
}
.tagline .w { opacity: 0.3; transition: opacity 0.6s var(--ease-out); }
.tagline.in .w { opacity: 1; }
.final-cta { margin-top: 4rem; }
footer.foot {
  margin-top: 4rem; padding-top: 1.5rem; border-top: 1px solid var(--color-border);
  color: var(--color-muted); font-size: 0.875rem;
  display: flex; flex-wrap: wrap; gap: 0.5rem 1.5rem;
}
footer.foot a { color: var(--color-muted); }
footer.foot a:hover { color: var(--color-accent); }
.foot-btn {
  font: inherit; color: var(--color-muted);
  background: none; border: 0; padding: 0; cursor: pointer;
}
.foot-btn:hover { color: var(--color-accent); }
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
@media (max-width: 40rem) {
  .hero { padding-top: 2rem; }
  .hero h1 { font-size: 3rem; }
  section.block h2 { font-size: 1.875rem; line-height: 1.2; }
  .tagline-line { font-size: 1.875rem; line-height: 1.2; }
  .page-mock { padding: 1rem; }
}
@media (prefers-reduced-motion: reduce) {
  .toast { transition: none; }
  .reveal { opacity: 1; transform: none; transition: none; }
  .tagline .w { opacity: 1; transition: none; }
}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div class="wordmark">memit<span>.</span></div>
    <button class="lang-toggle" id="langToggle" type="button" aria-label="Switch language / 切换语言">中文</button>
  </header>

  <main>
    <div class="hero">
      <h1 data-i18n="hero_headline">Every time I dig through old notes, I can't find the one I want.</h1>
      <p class="sub" data-i18n="hero_sub">Paste something in and memit keeps it. Three months later, search by the problem and find it.</p>
      <div class="cta-row">
        <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_connect">Connect memit to AI</button>
      </div>
      <div class="hero-visual">
        <p class="hero-caption" data-i18n="hero_caption">One memit page looks like this.</p>
        <div class="page-mock">
          <p class="pm-title" data-i18n="ex_title">Context is lost</p>
          <p class="pm-summary" data-i18n="ex_summary">Months later the author forgets what was pasted, why, what problem it solved, or where to find it.</p>
          <p class="pm-tags"><span data-i18n="ex_tags_label">Tags:</span> <span data-i18n="ex_tags">context loss</span></p>
        </div>
      </div>
    </div>

    <section class="block reveal">
      <h2 data-i18n="prob_h2">Found it, but can't remember why.</h2>
      <p class="plain" data-i18n="prob_scene">Copy something useful and paste it into a note. Three months later it turns up again, and what it is, why it was kept, and where it is are all a mystery.</p>
      <p class="plain" data-i18n="prob_turn">That's what memit is for.</p>
    </section>

    <section class="block reveal">
      <h2 data-i18n="ben_h2">Why memit</h2>
      <div class="benefits">
        <div class="benefit"><h3 data-i18n="b1_title">Find it back</h3><p data-i18n="b1_body">Can't remember the title? Search by the problem.</p></div>
        <div class="benefit"><h3 data-i18n="b2_title">Why it was kept, right on the page</h3><p data-i18n="b2_body">Every page keeps why it was kept, what problem it solved, and where it came from.</p></div>
        <div class="benefit"><h3 data-i18n="b3_title">Pull it back anytime</h3><p data-i18n="b3_body">Public by default. The author can pull it back anytime.</p></div>
      </div>
      <p class="plain closing" data-i18n="closing_line">There's nothing to learn. Just paste it in.</p>
    </section>

    <section class="tagline" id="tagline">
      <p class="tagline-line" data-tagline="tagline_l1">Open it three months later,</p>
      <p class="tagline-line" data-tagline="tagline_l2">and still know why it's there.</p>
    </section>

    <section class="final-cta reveal">
      <button class="btn btn-primary" id="installBtn2" type="button" data-i18n="cta_connect">Connect memit to AI</button>
    </section>
  </main>

  <footer class="foot">
    <a href="/download/skill.zip" data-i18n="foot_skill">Skill package</a>
    <a href="/v1/health" data-i18n="foot_health">Health</a>
    <a href="/mcp" data-i18n="foot_mcp">MCP endpoint</a>
    <a href="https://github.com/anonsaber/memit" target="_blank" rel="noopener">GitHub</a>
    <button class="foot-btn" id="copyMcpBtn" type="button" data-i18n="cta_copy_mcp">Copy MCP URL</button>
  </footer>
</div>

<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">Connect memit to AI</h2>
    <p data-i18n="modal_body">Copy the text below to the AI and it will know how to connect to this memit.</p>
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
      title: "memit · personal wiki on Cloudflare",
      hero_headline: "Every time I dig through old notes, I can't find the one I want.",
      hero_sub: "Paste something in and memit keeps it. Three months later, search by the problem and find it.",
      cta_connect: "Connect memit to AI",
      cta_copy_mcp: "Copy MCP URL",
      hero_caption: "One memit page looks like this.",
      ex_title: "Context is lost",
      ex_summary: "Months later the author forgets what was pasted, why, what problem it solved, or where to find it.",
      ex_tags_label: "Tags:",
      ex_tags: "context loss",
      prob_h2: "Found it, but can't remember why.",
      prob_scene: "Copy something useful and paste it into a note. Three months later it turns up again, and what it is, why it was kept, and where it is are all a mystery.",
      prob_turn: "That's what memit is for.",
      ben_h2: "Why memit",
      b1_title: "Find it back",
      b1_body: "Can't remember the title? Search by the problem.",
      b2_title: "Why it was kept, right on the page",
      b2_body: "Every page keeps why it was kept, what problem it solved, and where it came from.",
      b3_title: "Pull it back anytime",
      b3_body: "Public by default. The author can pull it back anytime.",
      closing_line: "There's nothing to learn. Just paste it in.",
      tagline_l1: "Open it three months later,",
      tagline_l2: "and still know why it's there.",
      foot_skill: "Skill package",
      foot_health: "Health",
      foot_mcp: "MCP endpoint",
      modal_title: "Connect memit to AI",
      modal_body: "Copy the text below to the AI and it will know how to connect to this memit.",
      modal_copy: "Copy",
      modal_download: "Download skill.zip",
      modal_close: "Close",
      copied: "Copied",
      toggle_label: "中文",
      prompt: "Install the memit skill so you can work with my memit wiki. Download __ORIGIN__/download/skill.zip, unzip it, and follow SKILL.md. The service is at __ORIGIN__. The MCP endpoint is __ORIGIN__/mcp. Ask me for a personal MCP token if the deployment requires auth."
    },
    zh: {
      title: "memit · 跑在 Cloudflare 上的个人 wiki",
      hero_headline: "每次翻旧笔记，都找不到要找的那篇",
      hero_sub: "东西粘进来，memit 记好。按当时遇到的问题搜，三个月后还找得到。",
      cta_connect: "把 memit 接进 AI",
      cta_copy_mcp: "复制 MCP 地址",
      hero_caption: "一页 memit 长这样。",
      ex_title: "记录失去上下文",
      ex_summary: "几个月后忘了粘贴的内容是什么、为什么记录、解决什么问题，甚至找不到这篇记录。",
      ex_tags_label: "标签：",
      ex_tags: "上下文丢失",
      prob_h2: "翻出来了，也想不起来为什么",
      prob_scene: "复制了一段有用的东西，贴进笔记里。三个月后翻出来，却想不起来它是什么、为什么留它，甚至找不到它在哪儿。",
      prob_turn: "这就是 memit 要解决的事。",
      ben_h2: "为什么用 memit",
      b1_title: "按问题搜",
      b1_body: "标题想不起来也没关系，按当时遇到的问题搜就行。",
      b2_title: "为什么留它，写在上面",
      b2_body: "每一页都记着为什么留它、解决了什么问题、从哪儿来的。",
      b3_title: "随时可以收回",
      b3_body: "写的东西默认公开，作者随时可以收回。",
      closing_line: "不用学什么，粘进来就行。",
      tagline_l1: "三个月后翻出来，",
      tagline_l2: "还知道它为什么在那儿。",
      foot_skill: "技能包",
      foot_health: "健康检查",
      foot_mcp: "MCP 端点",
      modal_title: "把 memit 接进 AI",
      modal_body: "把下面这段话复制给 AI，它就知道怎么连上这个 memit。",
      modal_copy: "复制",
      modal_download: "下载 skill.zip",
      modal_close: "关闭",
      copied: "已复制",
      toggle_label: "EN",
      prompt: "帮我安装 memit 技能，让你能用我的 memit wiki。下载 __ORIGIN__/download/skill.zip，解压后按 SKILL.md 操作。服务地址是 __ORIGIN__，MCP 端点是 __ORIGIN__/mcp。如果需要认证，找我要一个个人 MCP token。"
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

  function splitUnits(text) {
    if (lang === "zh") return text.split("");
    return text.split(" ");
  }

  function buildTagline() {
    var tagline = document.getElementById("tagline");
    var alreadyIn = tagline.classList.contains("in");
    var lines = tagline.querySelectorAll("[data-tagline]");
    for (var i = 0; i < lines.length; i++) {
      var key = lines[i].getAttribute("data-tagline");
      var units = splitUnits(I18N[lang][key]);
      lines[i].textContent = "";
      for (var j = 0; j < units.length; j++) {
        var span = document.createElement("span");
        span.className = "w";
        span.textContent = units[j];
        if (alreadyIn) {
          span.style.transition = "none";
        } else {
          span.style.transitionDelay = (j * 60) + "ms";
        }
        lines[i].appendChild(span);
        if (lang !== "zh" && j < units.length - 1) {
          lines[i].appendChild(document.createTextNode(" "));
        }
      }
    }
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
    buildTagline();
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
  document.getElementById("installBtn2").addEventListener("click", openModal);
  document.getElementById("closeModalBtn").addEventListener("click", closeModal);
  backdrop.addEventListener("click", function (e) { if (e.target === backdrop) closeModal(); });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && backdrop.classList.contains("open")) closeModal();
  });
  document.getElementById("copyPromptBtn").addEventListener("click", function () {
    var text = document.getElementById("installPrompt").value;
    copyText(text, function () { showToast(I18N[lang].copied); });
  });
  document.getElementById("copyMcpBtn").addEventListener("click", function () {
    copyText(origin + "/mcp", function () { showToast(I18N[lang].copied); });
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
    var taglineObserver = new IntersectionObserver(function (entries) {
      for (var t = 0; t < entries.length; t++) {
        if (entries[t].isIntersecting) {
          entries[t].target.classList.add("in");
          taglineObserver.disconnect();
        }
      }
    }, { threshold: 0.4 });
    taglineObserver.observe(document.getElementById("tagline"));
  } else {
    var fallbackReveals = document.querySelectorAll(".reveal");
    for (var f = 0; f < fallbackReveals.length; f++) fallbackReveals[f].classList.add("in");
    document.getElementById("tagline").classList.add("in");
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
