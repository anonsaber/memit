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

import html
import json
import re
from collections.abc import Mapping

from wiki.landing_art import LANDING_ART_DATA_URI
from wiki.page_style import PAGE_STYLE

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
<style>
__PAGE_STYLE__
:root{--ease-out:cubic-bezier(0.22,1,0.36,1)}
html{-webkit-text-size-adjust:100%}
.page-shell{
  min-height:100dvh;display:grid;
  grid-template-columns:minmax(0,46%) minmax(0,54%);
}
.side-art{
  position:sticky;top:0;height:100dvh;overflow:hidden;
  border-right:1px solid var(--line);background:#e9eff2;
}
.side-art-img{display:block;width:100%;height:100%;object-fit:cover;object-position:center}
@media (prefers-color-scheme:dark){
  .side-art{background:#16222f}
  .side-art-img{filter:brightness(.86) contrast(1.04)}
}
.wrap{width:100%;max-width:44rem;margin:0 auto;padding:0 3rem 4rem;min-width:0}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:20px 0;border-bottom:1px solid var(--line);
}
.wordmark{display:inline-flex;align-items:center;gap:10px;font-size:1.25rem;font-weight:650;letter-spacing:-.01em}
.wordmark .dot{color:var(--accent)}
.lang-toggle{
  font:inherit;font-size:.875rem;font-weight:550;cursor:pointer;min-height:36px;
  background:var(--surface);color:var(--muted);
  border:1px solid var(--line);border-radius:999px;padding:6px 14px;
  transition:border-color 150ms ease-out,color 150ms ease-out;
}
.lang-toggle:hover{color:var(--text);border-color:var(--line-strong)}
.hero{padding-top:3rem}
.hero h1{
  margin:0;max-width:42.5rem;font-size:2.125rem;line-height:1.22;
  font-weight:650;letter-spacing:-.015em;text-wrap:balance;
}
.hero .sub{
  margin:1.25rem 0 0;max-width:38rem;font-size:1.125rem;line-height:1.6;
  color:var(--muted);text-wrap:pretty;
}
.cta-row{display:flex;flex-wrap:wrap;gap:12px;margin-top:1.75rem}
.btn-primary{background:var(--accent);color:var(--on-accent);border:1px solid transparent}
.hero .btn,.fab{min-height:48px;padding:12px 24px;border-radius:12px;font-size:1rem}
.fab{
  position:fixed;right:1.5rem;bottom:calc(1.5rem + env(safe-area-inset-bottom));z-index:40;
  box-shadow:0 8px 24px rgba(16,24,40,.22);
  opacity:0;transform:translateY(.5rem);pointer-events:none;
  transition:opacity .2s var(--ease-out),transform .2s var(--ease-out),background-color 150ms ease-out;
}
.fab.show{opacity:1;transform:none;pointer-events:auto}
section.block{margin-top:3.5rem}
section.block h2{
  margin:0 0 1rem;max-width:42.5rem;font-size:1.5rem;line-height:1.3;
  font-weight:650;letter-spacing:-.01em;text-wrap:balance;
}
.plain{margin:0 0 1rem;max-width:38rem;line-height:1.65;text-wrap:pretty}
.plain:last-child{margin-bottom:0}
.benefits{display:grid;gap:16px}
.benefit{
  background:var(--surface);border:1px solid var(--line);border-radius:16px;
  box-shadow:var(--shadow);padding:24px;
}
.benefit h3{margin:0 0 6px;font-size:1.0625rem;line-height:1.4;font-weight:650}
.benefit p{margin:0;line-height:1.6;color:var(--muted)}
.closing{margin-top:1.5rem;font-weight:550}
footer.foot{
  margin-top:3.5rem;padding-top:1.5rem;border-top:1px solid var(--line);
  color:var(--muted);font-size:.875rem;
  display:flex;flex-wrap:wrap;gap:.5rem 1.5rem;
}
footer.foot a{color:var(--muted)}
footer.foot a:hover{color:var(--accent)}
.reveal{opacity:0;transform:translateY(.75rem);transition:opacity .6s var(--ease-out),transform .6s var(--ease-out)}
.reveal.in{opacity:1;transform:translateY(0)}
.modal-backdrop{
  position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:50;
  display:none;align-items:flex-start;justify-content:center;padding:4rem 1rem 1rem;
}
.modal-backdrop.open{display:flex}
.modal{
  width:100%;max-width:36rem;background:var(--surface);color:var(--text);
  border:1px solid var(--line);border-radius:16px;padding:28px;
  box-shadow:0 24px 48px rgba(0,0,0,.25);
}
.modal h2{margin:0 0 .5rem;font-size:1.25rem;line-height:1.4;font-weight:650}
.modal p{margin:0 0 1rem;color:var(--muted)}
.modal textarea{
  width:100%;min-height:8rem;resize:vertical;
  font:inherit;font-size:.875rem;line-height:1.6;
  color:var(--text);background:var(--surface-2);
  border:1px solid var(--line-strong);border-radius:12px;padding:12px 14px;
}
.modal textarea:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
.modal .cta-row{margin-top:1.25rem}
.toast{
  position:fixed;left:50%;bottom:calc(1.5rem + env(safe-area-inset-bottom));
  transform:translateX(-50%);z-index:60;
  background:var(--text);color:var(--bg);
  border-radius:999px;padding:.5rem 1rem;font-size:.875rem;font-weight:550;
  opacity:0;pointer-events:none;transition:opacity .2s var(--ease-out);
  max-width:calc(100vw - 2rem);text-align:center;
}
.toast.show{opacity:1}
@media (max-width:59.99rem){
  .page-shell{display:block}
  .side-art{
    position:static;height:min(38dvh,300px);
    border-right:none;border-bottom:1px solid var(--line);
  }
  .wrap{max-width:56rem;padding:0 1.25rem 4rem}
  .hero{padding-top:2rem}
  .fab{right:1rem}
}
@media (max-width:40rem){
  .hero h1{font-size:1.75rem}
  .hero .sub{font-size:1.0625rem}
  section.block{margin-top:2.75rem}
  section.block h2{font-size:1.25rem}
  .benefit{padding:20px}
  .modal{padding:22px 20px}
  .modal-backdrop{padding-top:2rem}
}
@media (prefers-reduced-motion:reduce){
  .toast,.fab{transition:none}
  .reveal{opacity:1;transform:none;transition:none}
}
</style>
</head>
<body>
<div class="page-shell">
  <aside class="side-art" aria-hidden="true">
    <img class="side-art-img" src="__LANDING_ART__" alt="" />
  </aside>
<div class="wrap">
  <header class="top">
    <div class="wordmark"><span class="brand-mark" aria-hidden="true">m</span>memit<span class="dot">.</span></div>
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


# Server-side mirror of the client-side I18N `zh` dictionary in the template
# below. It renders the initial HTML in Chinese for crawlers that do not run
# JavaScript; the client-side language toggle keeps working. A regression
# test compares every value here against the JavaScript dictionary, so the
# two copies cannot drift silently.
_LANDING_ZH: dict[str, str] = {
    "hero_headline": "每次翻旧笔记，都找不到要找的那篇",
    "hero_sub": "东西粘进来，memit 记好。三个月后还找得到。",
    "cta_connect": "把 memit 接进你的 AI",
    "positioning": "和普通 wiki 不一样，memit 不是主要给人看的，是给 AI 用的。东西粘进来，AI 帮你整理成一页，30 多个元素全在上面。连横合纵：存进来的东西都是连着的，不管从哪儿想起，都能找到。",
    "prob_h2": "翻出来了，也想不起来为什么",
    "prob_scene": "复制了一段有用的东西，贴进笔记里。三个月后翻出来，想不起来它是什么、为什么留它。",
    "prob_turn": "这就是 memit 要解决的事。",
    "ben_h2": "为什么用 memit",
    "b1_title": "按问题搜",
    "b1_body": "标题想不起来也没关系，按当时遇到的问题搜就行。",
    "b2_title": "为什么留它，写在上面",
    "b2_body": "每一页都记着为什么留它、解决了什么问题、从哪儿来的。",
    "closing_line": "不用学什么，粘进来就行。",
    "foot_skill": "技能包",
    "foot_health": "健康检查",
    "modal_title": "把 memit 接进你的 AI",
    "modal_body": "把下面这段话复制给你的 AI，它就知道怎么连上这个 memit。",
    "modal_copy": "复制",
    "modal_download": "下载 skill.zip",
    "modal_close": "关闭",
    "toggle_label": "EN",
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
_TOGGLE_RE = re.compile(r'(<button[^>]*id="langToggle"[^>]*>)([^<]*)(</button>)')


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
    out = _TOGGLE_RE.sub(
        lambda m: m.group(1) + html.escape(_LANDING_ZH["toggle_label"]) + m.group(3),
        out,
        count=1,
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
    rendered = rendered.replace("__LANDING_ART__", LANDING_ART_DATA_URI)
    rendered = rendered.replace("__JSON_LD__", _json_ld(lang), 1)
    return _apply_server_lang(rendered, lang)
