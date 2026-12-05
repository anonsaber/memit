"""Self-contained landing page served on GET / for browser navigation.

# [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
# [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.

The page is one HTML document with inline CSS and JS: no external
requests, no web fonts, no analytics. It is bilingual (Chinese/English,
frontend only) and picks its language from the browser language first,
then the browser timezone, falling back to English. Build values come
from BUILD_INFO; commit short, commit time, and deployed time are hex
or ISO strings, so plain substitution is safe.
"""

from __future__ import annotations

from collections.abc import Mapping

_LANDING_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="memit — a personal wiki on Cloudflare. Throw content in; find it back by search, graph, or vectors.">
<title>memit — personal wiki on Cloudflare</title>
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
  display: flex; align-items: center; justify-content: space-between;
  padding: 1.25rem 0; border-bottom: 1px solid var(--color-border);
}
.wordmark { font-size: 1.25rem; font-weight: 700; letter-spacing: -0.01em; }
.wordmark span { color: var(--color-accent); }
.lang-toggle {
  font: inherit; font-size: 0.875rem; cursor: pointer;
  background: var(--color-surface); color: var(--color-text);
  border: 1px solid var(--color-border); border-radius: 999px;
  padding: 0.375rem 0.875rem;
}
.lang-toggle:hover { border-color: var(--color-accent); }
.hero { padding: 3.5rem 0 2rem; }
.hero h1 {
  margin: 0 0 0.75rem; font-size: 2.5rem; line-height: 1.1;
  letter-spacing: -0.02em; text-wrap: balance;
}
.hero .lede { margin: 0; font-size: 1.125rem; color: var(--color-muted); text-wrap: pretty; max-width: 38rem; }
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
.status {
  display: flex; flex-wrap: wrap; gap: 0.5rem 2rem;
  margin: 2rem 0 0; padding: 1rem 1.25rem;
  background: var(--color-surface); border: 1px solid var(--color-border);
  border-radius: 0.75rem; font-size: 0.875rem;
}
.status dt { color: var(--color-muted); }
.status dd { margin: 0; font-variant-numeric: tabular-nums; }
.status .pair { display: flex; gap: 0.5rem; }
.status code { font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; }
section.block { padding-top: 2.5rem; }
section.block h2 {
  margin: 0 0 1.25rem; font-size: 1.5rem; line-height: 1.3; letter-spacing: -0.01em;
}
.features { display: grid; grid-template-columns: repeat(2, 1fr); gap: 1rem; }
.feature {
  background: var(--color-surface); border: 1px solid var(--color-border);
  border-radius: 0.75rem; padding: 1.25rem;
}
.feature h3 { margin: 0 0 0.375rem; font-size: 1.0625rem; line-height: 1.3; }
.feature p { margin: 0; color: var(--color-muted); font-size: 0.9375rem; }
.steps { list-style: none; margin: 0; padding: 0; display: grid; gap: 1rem; }
.steps li {
  display: flex; gap: 1rem; background: var(--color-surface);
  border: 1px solid var(--color-border); border-radius: 0.75rem; padding: 1.25rem;
}
.steps .num {
  flex: none; width: 1.75rem; height: 1.75rem; border-radius: 50%;
  background: var(--color-accent-soft); color: var(--color-accent);
  font-weight: 700; font-size: 0.9375rem; line-height: 1.75rem; text-align: center;
}
.steps h3 { margin: 0 0 0.25rem; font-size: 1.0625rem; line-height: 1.3; }
.steps p { margin: 0; color: var(--color-muted); font-size: 0.9375rem; }
footer.foot {
  margin-top: 3rem; padding-top: 1.5rem; border-top: 1px solid var(--color-border);
  color: var(--color-muted); font-size: 0.875rem;
  display: flex; flex-wrap: wrap; gap: 0.5rem 1.5rem;
}
footer.foot a { color: var(--color-muted); }
footer.foot a:hover { color: var(--color-accent); }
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
.modal p { margin: 0 0 1rem; color: var(--color-muted); font-size: 0.9375rem; }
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
  .hero { padding-top: 2.5rem; }
  .hero h1 { font-size: 2rem; }
  .features { grid-template-columns: 1fr; }
}
@media (prefers-reduced-motion: reduce) {
  .toast { transition: none; }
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
      <h1 data-i18n="hero_title">Throw content in. It files the rest.</h1>
      <p class="lede" data-i18n="hero_lede">A personal wiki on Cloudflare. Content is filed into 36 flat fields, and found back by search, graph, or vectors.</p>
      <div class="cta-row">
        <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_install">Install the skill</button>
        <a class="btn btn-ghost" href="https://github.com/anonsaber/memit" target="_blank" rel="noopener">GitHub</a>
        <button class="btn btn-ghost" id="copyMcpBtn" type="button" data-i18n="cta_copy_mcp">Copy MCP URL</button>
      </div>
      <dl class="status">
        <div class="pair"><dt data-i18n="status_runtime">Runtime</dt><dd>Cloudflare Python Worker</dd></div>
        <div class="pair"><dt data-i18n="status_contract">Contract</dt><dd id="contractLine" data-count="__FIELD_COUNT__">API v1 · __FIELD_COUNT__ fields</dd></div>
        <div class="pair"><dt data-i18n="status_commit">Commit</dt><dd><code>__COMMIT_SHORT__</code></dd></div>
        <div class="pair" id="deployedRow"><dt data-i18n="status_deployed">Deployed</dt><dd><time id="deployedAt" datetime="__DEPLOYED_AT__">__DEPLOYED_AT__</time></dd></div>
      </dl>
    </div>

    <section class="block">
      <h2 data-i18n="features_title">What it does</h2>
      <div class="features">
        <div class="feature">
          <h3 data-i18n="f1_title">Flat, 36 fields</h3>
          <p data-i18n="f1_body">No nesting. Every page is one flat record — fields, tags, and citations laid out plain, so an AI can read it without guessing the shape.</p>
        </div>
        <div class="feature">
          <h3 data-i18n="f2_title">Three ways back</h3>
          <p data-i18n="f2_body">Exact matches go through FTS5 full-text search, near-meanings through vectors, related pages through the graph. Combined, less slips through.</p>
        </div>
        <div class="feature">
          <h3 data-i18n="f3_title">MCP first, HTTP too</h3>
          <p data-i18n="f3_body">Agents submit and read over standard MCP; background jobs can use the internal HTTP API. One auth, one set of checks.</p>
        </div>
        <div class="feature">
          <h3 data-i18n="f4_title">You decide who sees it</h3>
          <p data-i18n="f4_body">Public by default, and the creator can pull it back anytime: private to you, or shared with named readers. Admins can transfer ownership.</p>
        </div>
      </div>
    </section>

    <section class="block">
      <h2 data-i18n="steps_title">How it works</h2>
      <ol class="steps">
        <li><span class="num">1</span><div><h3 data-i18n="s1_title">Connect</h3><p data-i18n="s1_body">Give your AI the MCP endpoint and your personal token.</p></div></li>
        <li><span class="num">2</span><div><h3 data-i18n="s2_title">Throw content in</h3><p data-i18n="s2_body">Paste text, links, or code snippets — or let an agent process them from email.</p></div></li>
        <li><span class="num">3</span><div><h3 data-i18n="s3_title">Find it back</h3><p data-i18n="s3_body">Search by symptom, task, or keyword — or follow tags and citations from page to page.</p></div></li>
      </ol>
    </section>
  </main>

  <footer class="foot">
    <a href="/download/skill.zip" data-i18n="foot_skill">Skill package</a>
    <a href="/v1/health" data-i18n="foot_health">Health</a>
    <a href="/mcp" data-i18n="foot_mcp">MCP endpoint</a>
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
      title: "memit — personal wiki on Cloudflare",
      hero_title: "Throw content in. It files the rest.",
      hero_lede: "A personal wiki on Cloudflare. Content is filed into 36 flat fields, and found back by search, graph, or vectors.",
      cta_install: "Install the skill",
      cta_copy_mcp: "Copy MCP URL",
      status_runtime: "Runtime",
      status_contract: "Contract",
      status_commit: "Commit",
      status_deployed: "Deployed",
      features_title: "What it does",
      f1_title: "Flat, 36 fields",
      f1_body: "No nesting. Every page is one flat record — fields, tags, and citations laid out plain, so an AI can read it without guessing the shape.",
      f2_title: "Three ways back",
      f2_body: "Exact matches go through FTS5 full-text search, near-meanings through vectors, related pages through the graph. Combined, less slips through.",
      f3_title: "MCP first, HTTP too",
      f3_body: "Agents submit and read over standard MCP; background jobs can use the internal HTTP API. One auth, one set of checks.",
      f4_title: "You decide who sees it",
      f4_body: "Public by default, and the creator can pull it back anytime: private to you, or shared with named readers. Admins can transfer ownership.",
      steps_title: "How it works",
      s1_title: "Connect",
      s1_body: "Give your AI the MCP endpoint and your personal token.",
      s2_title: "Throw content in",
      s2_body: "Paste text, links, or code snippets — or let an agent process them from email.",
      s3_title: "Find it back",
      s3_body: "Search by symptom, task, or keyword — or follow tags and citations from page to page.",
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
      prompt: "Install the memit skill so you can work with my memit wiki. Download __ORIGIN__/download/skill.zip, unzip it, and follow SKILL.md. The service is at __ORIGIN__ — the MCP endpoint is __ORIGIN__/mcp. Ask me for a personal MCP token if the deployment requires auth."
    },
    zh: {
      title: "memit — 跑在 Cloudflare 上的个人 wiki",
      hero_title: "把内容扔进来，剩下的交给它。",
      hero_lede: "跑在 Cloudflare 上的个人 wiki。内容按 36 个扁平字段归档，搜索、图谱、向量三种方式找回来。",
      cta_install: "安装技能",
      cta_copy_mcp: "复制 MCP 地址",
      status_runtime: "运行环境",
      status_contract: "契约",
      status_commit: "提交",
      status_deployed: "部署于",
      features_title: "它能做什么",
      f1_title: "扁平 36 字段",
      f1_body: "没有嵌套。每个页面一张平表，字段、标签、引用都平铺着，AI 直接读，不用猜结构。",
      f2_title: "三种找回方式",
      f2_body: "精确查走 FTS5 全文索引，意思相近走向量，关联走图谱。三种方式拼在一起，少漏东西。",
      f3_title: "先 MCP，再 HTTP",
      f3_body: "Agent 走标准 MCP 提交和读取，后台任务也可以用内部 HTTP API。同一个鉴权，同一套检查。",
      f4_title: "谁能看，你说了算",
      f4_body: "默认公开，创建者随时可以收回：仅自己可见，或点名给几个人看。管理员可以转移所有权。",
      steps_title: "怎么用",
      s1_title: "接进来",
      s1_body: "把 MCP 端点和你的个人 token 交给你的 AI。",
      s2_title: "扔内容",
      s2_body: "粘贴文字、链接、代码片段，或者让 Agent 从邮件里处理。",
      s3_title: "找回来",
      s3_body: "按症状、任务、关键词搜，或者沿着标签和引用一路找过去。",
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

  function formatDeployed() {
    var el = document.getElementById("deployedAt");
    var row = document.getElementById("deployedRow");
    var raw = el.getAttribute("datetime") || "";
    if (!raw) { row.style.display = "none"; return; }
    var d = new Date(raw);
    if (isNaN(d.getTime())) { row.style.display = "none"; return; }
    el.textContent = d.toLocaleString(lang === "zh" ? "zh-CN" : "en-US", {
      year: "numeric", month: "short", day: "numeric",
      hour: "2-digit", minute: "2-digit"
    });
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
    var contractLine = document.getElementById("contractLine");
    var count = contractLine.getAttribute("data-count") || "36";
    contractLine.textContent = lang === "zh"
      ? "API v1 · " + count + " 个字段"
      : "API v1 · " + count + " fields";
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
    formatDeployed();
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
    """Render the landing page with live build metadata substituted in."""
    return (
        _LANDING_TEMPLATE.replace("__FIELD_COUNT__", str(field_count))
        .replace("__COMMIT_SHORT__", build_info.get("commit_short", ""))
        .replace("__DEPLOYED_AT__", build_info.get("deployed_at", ""))
    )
