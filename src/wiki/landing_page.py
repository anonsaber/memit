"""Self-contained landing page served on GET / for browser navigation.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.

The page is one HTML document with inline CSS and JS: no external
requests, no web fonts, no analytics. It is bilingual (Chinese/English,
frontend only) and picks its language from the browser language first,
then the browser timezone, falling back to English.

The page itself is a memit record. It opens with the product name as
the title at monumental scale, then one definition line in plain words,
then its fields as flat rows divided by hairlines: summary, sources,
steps. It includes a fragment from another page (pain point 2 from
PAIN_POINTS.md, quoted verbatim in both languages) to show how
inclusion works. There is no hero banner, no feature grid, no card
nesting, and no build metadata on the page: the field count is the only
live value, and the build info stays available from GET / as JSON. No
copy on this page is invented: every claim traces to the contract, the
pain list, or the skill docs.
"""

from __future__ import annotations

from collections.abc import Mapping

_LANDING_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="memit · a personal wiki on Cloudflare for things you paste in and forget. Every page is one flat record, so you can find it back months later and still know why it's there.">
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
  display: flex; align-items: center; justify-content: flex-end;
  padding: 1.25rem 0; border-bottom: 1px solid var(--color-border);
}
.lang-toggle {
  font: inherit; font-size: 0.875rem; cursor: pointer;
  background: var(--color-surface); color: var(--color-text);
  border: 1px solid var(--color-border); border-radius: 999px;
  padding: 0.375rem 0.875rem;
}
.lang-toggle:hover { border-color: var(--color-accent); }
.hero { padding: 2.5rem 0 0; }
.hero h1 {
  margin: 0; font-size: clamp(3rem, 10vw, 6.5rem); line-height: 1;
  letter-spacing: -0.03em; text-wrap: balance;
}
.hero h1 span { color: var(--color-accent); }
.hero .def { margin: 1rem 0 0; font-size: 1.5rem; line-height: 1.4; text-wrap: pretty; }
.field-label {
  display: flex; gap: 0.5rem; align-items: baseline;
  font-size: 0.875rem; color: var(--color-muted); margin: 0 0 0.5rem;
}
.field-label code {
  font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  color: var(--color-accent);
}
.hero .field-label { margin-top: 1.75rem; }
.hero .lede { margin: 0; font-size: 1rem; color: var(--color-muted); text-wrap: pretty; max-width: 38rem; }
.cta-row { display: flex; flex-wrap: wrap; gap: 0.75rem; margin-top: 1.75rem; }
.btn {
  display: inline-flex; align-items: center; gap: 0.5rem;
  font: inherit; font-size: 1rem; cursor: pointer; text-decoration: none;
  border-radius: 0.625rem; padding: 0.625rem 1.125rem; border: 1px solid transparent;
}
.btn-primary { background: var(--color-accent); color: var(--color-on-accent); font-weight: 600; }
.btn-primary:hover { background: var(--color-accent-hover); }
.btn-ghost {
  background: var(--color-surface); color: var(--color-text);
  border-color: var(--color-border);
}
.btn-ghost:hover { border-color: var(--color-accent); }
.record { margin-top: 2.5rem; }
.record .field { padding: 1.5rem 0; border-top: 1px solid var(--color-border); }
.record .field p { margin: 0; max-width: 38rem; }
.steps { list-style: none; margin: 0; padding: 0; display: grid; gap: 1.25rem; }
.steps li { display: flex; gap: 1rem; }
.steps .num {
  flex: none; font-size: 1rem; color: var(--color-muted);
  font-variant-numeric: tabular-nums;
}
.steps h3 { margin: 0 0 0.25rem; font-size: 1rem; line-height: 1.3; }
.steps p { margin: 0; color: var(--color-muted); font-size: 1rem; }
section.block { padding-top: 2.5rem; }
section.block h2 {
  margin: 0 0 1.25rem; font-size: 1.5rem; line-height: 1.3; letter-spacing: -0.01em;
}
.fragment {
  border-left: 3px solid var(--color-accent);
  padding: 0.25rem 0 0.25rem 1.25rem;
}
.fragment .frag-name { margin: 0 0 0.5rem; font-weight: 700; font-size: 1rem; }
.fragment p { margin: 0 0 0.75rem; max-width: 38rem; }
.fragment p:last-child { margin-bottom: 0; }
.fragment .frag-meta { font-size: 0.875rem; color: var(--color-muted); }
.fragment .frag-meta code {
  font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  color: var(--color-accent);
}
.ex-note { margin: 1rem 0 0; font-size: 0.875rem; color: var(--color-muted); }
.plain { margin: 0; max-width: 38rem; }
footer.foot {
  margin-top: 3rem; padding-top: 1.5rem; border-top: 1px solid var(--color-border);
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
.modal h2 { margin: 0 0 0.5rem; font-size: 1.25rem; line-height: 1.3; }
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
  opacity: 0; pointer-events: none; transition: opacity 0.2s ease;
}
.toast.show { opacity: 1; }
@media (max-width: 40rem) {
  .hero { padding-top: 2rem; }
}
@media (prefers-reduced-motion: reduce) {
  .toast { transition: none; }
}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <button class="lang-toggle" id="langToggle" type="button" aria-label="Switch language / 切换语言">中文</button>
  </header>

  <main>
    <div class="hero">
      <h1>memit<span>.</span></h1>
      <p class="def" data-i18n="hero_def">A personal wiki for things you paste in and forget about.</p>
      <div class="field-label"><span data-i18n="ex_summary_label">Summary</span> <code>summary</code></div>
      <p class="lede" data-i18n="hero_lede">Paste something in and the AI files it into one flat record: title, summary, why you kept it, what problem it solved, where it came from. Months later you can still find it, and still know why it's there. A claim without a source doesn't get filed.</p>
      <div class="cta-row">
        <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_install">Install the skill</button>
      </div>
    </div>

    <section class="record">
      <div class="field">
        <div class="field-label"><span data-i18n="ex_sources_label">Sources</span> <code>sources</code></div>
        <p data-i18n="rec_sources">FIRST_PRINCIPLES.md · PAIN_POINTS.md</p>
      </div>
      <div class="field">
        <div class="field-label"><span data-i18n="steps_label">Steps</span> <code>steps</code></div>
        <ol class="steps">
          <li><span class="num">1</span><div><h3 data-i18n="s1_title">Connect</h3><p data-i18n="s1_body">Give your AI the MCP endpoint and a personal token.</p></div></li>
          <li><span class="num">2</span><div><h3 data-i18n="s2_title">Paste it in</h3><p data-i18n="s2_body">Text, links, code. The AI fills in the card. You don't fill in every field by hand.</p></div></li>
          <li><span class="num">3</span><div><h3 data-i18n="s3_title">Find it back</h3><p data-i18n="s3_body">Search by the problem you had, not the title you gave it.</p></div></li>
        </ol>
      </div>
    </section>

    <section class="block">
      <h2 data-i18n="frag_title">Included from another page</h2>
      <div class="fragment">
        <p class="frag-name" data-i18n="ex_title">Context is lost</p>
        <p data-i18n="ex_summary">Months later the author forgets what was pasted, why, what problem it solved, or where to find it.</p>
        <p class="frag-meta"><span data-i18n="ex_tags_label">Tags</span> <code>tags</code> <span data-i18n="ex_tags">context-loss</span> · <span data-i18n="ex_sources_label">Sources</span> <code>sources</code> <span data-i18n="ex_sources">PAIN_POINTS.md · item 2</span></p>
      </div>
      <p class="ex-note" data-i18n="ex_note">A page has __FIELD_COUNT__ fields; this shows a few.</p>
    </section>

    <section class="block">
      <p class="plain" data-i18n="after_note">Three ways back: exact words, near meanings, or following tags and citations. Pages are public by default. If you wrote it, you can pull it back anytime: private to you, or shared with named readers.</p>
    </section>
  </main>

  <footer class="foot">
    <a href="/download/skill.zip" data-i18n="foot_skill">Skill package</a>
    <a href="/v1/health" data-i18n="foot_health">Health</a>
    <a href="/mcp" data-i18n="foot_mcp">MCP endpoint</a>
    <a href="https://github.com/anonsaber/memit" target="_blank" rel="noopener">GitHub</a>
    <button class="foot-btn" id="copyMcpBtn" type="button" data-i18n="cta_copy_mcp">Copy MCP URL</button>
    <span data-i18n="foot_note">Runs on Cloudflare Workers · D1 · R2 · Vectorize</span>
  </footer>
</div>

<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">Install the skill</h2>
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
      title: "memit · personal wiki on Cloudflare",
      hero_def: "A personal wiki for things you paste in and forget about.",
      hero_lede: "Paste something in and the AI files it into one flat record: title, summary, why you kept it, what problem it solved, where it came from. Months later you can still find it, and still know why it's there. A claim without a source doesn't get filed.",
      cta_install: "Install the skill",
      cta_copy_mcp: "Copy MCP URL",
      ex_summary_label: "Summary",
      ex_title: "Context is lost",
      ex_summary: "Months later the author forgets what was pasted, why, what problem it solved, or where to find it.",
      ex_tags_label: "Tags",
      ex_tags: "context-loss",
      ex_sources_label: "Sources",
      ex_sources: "PAIN_POINTS.md · item 2",
      rec_sources: "FIRST_PRINCIPLES.md · PAIN_POINTS.md",
      steps_label: "Steps",
      s1_title: "Connect",
      s1_body: "Give your AI the MCP endpoint and a personal token.",
      s2_title: "Paste it in",
      s2_body: "Text, links, code. The AI fills in the card. You don't fill in every field by hand.",
      s3_title: "Find it back",
      s3_body: "Search by the problem you had, not the title you gave it.",
      frag_title: "Included from another page",
      ex_note: "A page has __FIELD_COUNT__ fields; this shows a few.",
      after_note: "Three ways back: exact words, near meanings, or following tags and citations. Pages are public by default. If you wrote it, you can pull it back anytime: private to you, or shared with named readers.",
      foot_skill: "Skill package",
      foot_health: "Health",
      foot_mcp: "MCP endpoint",
      foot_note: "Runs on Cloudflare Workers · D1 · R2 · Vectorize",
      modal_title: "Install the skill",
      modal_body: "Copy the text below to your AI and it will know how to connect to this memit.",
      modal_copy: "Copy",
      modal_download: "Download skill.zip",
      modal_close: "Close",
      copied: "Copied",
      toggle_label: "中文",
      prompt: "Install the memit skill so you can work with my memit wiki. Download __ORIGIN__/download/skill.zip, unzip it, and follow SKILL.md. The service is at __ORIGIN__. The MCP endpoint is __ORIGIN__/mcp. Ask me for a personal MCP token if the deployment requires auth."
    },
    zh: {
      title: "memit · 跑在 Cloudflare 上的个人 wiki",
      hero_def: "给随手粘进来的东西用的个人 wiki。",
      hero_lede: "东西粘进来，AI 帮你填好一张平表：标题、摘要、为什么留它、解决了什么问题、从哪儿来的。几个月后再翻出来，还知道它为什么在那儿。没有来源的说法，填不进表里。",
      cta_install: "安装技能",
      cta_copy_mcp: "复制 MCP 地址",
      ex_summary_label: "摘要",
      ex_title: "记录失去上下文",
      ex_summary: "几个月后忘了粘贴的内容是什么、为什么记录、解决什么问题，甚至找不到这篇记录。",
      ex_tags_label: "标签",
      ex_tags: "上下文丢失",
      ex_sources_label: "来源",
      ex_sources: "PAIN_POINTS.md · 第 2 条",
      rec_sources: "FIRST_PRINCIPLES.md · PAIN_POINTS.md",
      steps_label: "步骤",
      s1_title: "接进来",
      s1_body: "把 MCP 地址和你的个人 token 交给你的 AI。",
      s2_title: "粘进来",
      s2_body: "文字、链接、代码片段都行。AI 填表，你不用一个个字段自己填。",
      s3_title: "找回来",
      s3_body: "按你当时遇到的问题搜，不用记得标题起的是什么。",
      frag_title: "引自另一页",
      ex_note: "一页有 __FIELD_COUNT__ 个字段，这里只列了几个。",
      after_note: "找回来有三种办法：按词查、按意思查、顺着标签和引用找。写的东西默认公开，是你写的，你随时可以收回，只给自己看，或者点名给几个人看。",
      foot_skill: "技能包",
      foot_health: "健康检查",
      foot_mcp: "MCP 端点",
      foot_note: "运行于 Cloudflare Workers · D1 · R2 · Vectorize",
      modal_title: "安装技能",
      modal_body: "把下面这段话复制给你的 AI，它就知道怎么连上这个 memit。",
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

  applyLang(detectLang());
})();
</script>
</body>
</html>
"""


def build_landing_html(build_info: Mapping[str, str], field_count: int) -> str:
    """Render the landing page with the live field count substituted in.

    `build_info` is accepted for call-site compatibility; the page no longer
    renders build metadata (commit, deploy time); it stays available from
    GET / as JSON.
    """
    return _LANDING_TEMPLATE.replace("__FIELD_COUNT__", str(field_count))
