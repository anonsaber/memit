/**
 * Self-contained landing page served on GET / for browser navigation.
 *
 * Uses a single bilingual dictionary (LANDING_I18N) for both server-side
 * initial render and client-side language toggling, avoiding mirrored copy drift.
 */

import { CLIENT_ICONS } from "./client-icons.js";
import { en } from "./locales/en.js";
import { zh } from "./locales/zh.js";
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

export const LANDING_I18N: Record<UiLang, typeof en.landing> = {
  en: en.landing,
  zh: zh.landing,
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
:root{
  --ink:#0f172a; --ink-sub:#475569; --ink-muted:#64748b;
  --emerald:#16a34a; --emerald-dark:#15803d; --blue:#2563eb; --blue-hover:#1d4ed8;
  --pill-bg:#ffffff; --pill-fg:#334155; --pill-border:#e2e8f0;
  --mcp-bg:#dcfce7; --mcp-fg:#15803d; --mcp-border:#86efac;
  --eyebrow-bg:#eff6ff; --eyebrow-fg:#2563eb; --eyebrow-border:#bfdbfe;
  --card-bg:#ffffff; --card-code-bg:#f0fdf4; --card-code-border:#86efac; --card-code-fg:#15803d;
  --tag-bg:#eff6ff; --tag-fg:#2563eb; --divider:#e2e8f0;
  --tile-bg:#ffffff; --tile-border:#dfe4ec; --tile-shadow:0 6px 16px rgba(15,23,42,.08);
  --hero-grad:linear-gradient(145deg,#ffffff 0%,#f0f7ff 52%,#f0fdf4 100%);
  --dot-color:rgba(15,23,42,.065);
  --glow-green:rgba(22,163,74,.14); --glow-blue:rgba(37,99,235,.13);
  --card-shadow:0 28px 70px rgba(37,99,235,.15),0 12px 32px rgba(22,163,74,.13);
}
@media (prefers-color-scheme:dark){
  :root{
    --ink:#f1f5f9; --ink-sub:#cbd5e1; --ink-muted:#94a3b8;
    --emerald:#22c55e; --emerald-dark:#4ade80; --blue:#60a5fa; --blue-hover:#3b82f6;
    --pill-bg:#161c2a; --pill-fg:#cbd5e1; --pill-border:#283247;
    --mcp-bg:#0d291a; --mcp-fg:#4ade80; --mcp-border:#1d5c36;
    --eyebrow-bg:#13203b; --eyebrow-fg:#93c5fd; --eyebrow-border:#253d6e;
    --card-bg:#111622; --card-code-bg:#0c2217; --card-code-border:#1f5e39; --card-code-fg:#86efac;
    --tag-bg:#13203b; --tag-fg:#93c5fd; --divider:#232d42;
    --tile-bg:#f8fafc; --tile-border:#334155; --tile-shadow:0 6px 16px rgba(0,0,0,.35);
    --hero-grad:linear-gradient(145deg,#0b0e17 0%,#0f172a 55%,#0b1a16 100%);
    --dot-color:rgba(226,232,240,.06);
    --glow-green:rgba(22,163,74,.16); --glow-blue:rgba(37,99,235,.18);
    --card-shadow:0 24px 64px rgba(0,0,0,.55);
  }
}
html{-webkit-text-size-adjust:100%}
body{
  background:var(--hero-grad);color:var(--ink);
  min-height:100dvh;overflow-x:hidden;
}
.landing-bg{
  position:relative;min-height:100dvh;overflow:hidden;
  display:flex;flex-direction:column;
}
.bg-dots{
  position:fixed;inset:0;pointer-events:none;z-index:0;
  background-image:radial-gradient(var(--dot-color) 1.3px,transparent 1.3px);
  background-size:32px 32px;
}
.bg-glow{
  position:fixed;width:720px;height:720px;border-radius:50%;
  pointer-events:none;z-index:0;
}
.bg-glow.green{
  top:-240px;right:-160px;
  background:radial-gradient(circle,var(--glow-green) 0%,transparent 65%);
}
.bg-glow.blue{
  bottom:-260px;left:-180px;
  background:radial-gradient(circle,var(--glow-blue) 0%,transparent 65%);
}
.shell{
  position:relative;z-index:1;width:100%;max-width:76rem;
  margin:0 auto;padding:0 2rem;min-height:100dvh;
  display:flex;flex-direction:column;
}
.shell main{flex:1;display:flex;align-items:center}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding:24px 0;
}
.wordmark{
  display:inline-flex;align-items:center;gap:12px;
  font-size:1.5rem;font-weight:800;letter-spacing:-.04em;color:var(--ink);
}
.top-right{display:flex;align-items:center;gap:10px;flex-shrink:0}
.nav-pills{display:flex;align-items:center;gap:8px}
.pill{
  display:inline-flex;align-items:center;gap:6px;
  padding:6px 14px;border-radius:999px;font-size:.8125rem;font-weight:600;
  line-height:1.25;white-space:nowrap;border:1px solid var(--pill-border);
  background:var(--pill-bg);color:var(--pill-fg);
  transition:border-color 150ms var(--ease),background-color 150ms var(--ease);
}
a.pill:hover{text-decoration:none;border-color:var(--blue);color:var(--blue)}
.pill-mcp{background:var(--mcp-bg);color:var(--mcp-fg);border-color:var(--mcp-border)}
.pill-eyebrow{
  background:var(--eyebrow-bg);color:var(--eyebrow-fg);border-color:var(--eyebrow-border);
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.75rem;font-weight:700;letter-spacing:.04em;padding:7px 14px;
}
.top-actions{display:flex;align-items:center;gap:8px}
.hero-grid{
  width:100%;padding:2.5rem 0 3rem;
  display:grid;grid-template-columns:1.05fr 1fr;gap:3.5rem;align-items:center;
}
.hero-copy{display:flex;flex-direction:column;align-items:flex-start;gap:1.25rem;min-width:0}
.hero-copy h1{
  margin:0;font-size:clamp(2.35rem,4.6vw,3.85rem);font-weight:800;
  line-height:1.08;letter-spacing:-.04em;color:var(--ink);text-wrap:balance;
}
.hl-green{color:var(--emerald)}
.hl-blue{color:var(--blue)}
.hero-sub{
  margin:0;max-width:34rem;font-size:1.125rem;line-height:1.58;
  color:var(--ink-sub);text-wrap:pretty;
}
.hero-sub .mention{font-weight:700;color:var(--blue)}
.cta-row{display:flex;flex-wrap:wrap;gap:12px;margin-top:.25rem}
.btn-primary{
  background:var(--blue);color:#ffffff;border:1px solid transparent;
  min-height:48px;padding:12px 26px;border-radius:12px;
  font-size:1rem;font-weight:600;
  box-shadow:0 10px 24px rgba(37,99,235,.22);
}
@media (hover:hover){.btn-primary:hover{background:var(--blue-hover)}}
.works-strip{
  display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin-top:.5rem;
}
.works-label{
  font-size:.875rem;font-weight:700;color:var(--ink-muted);margin-right:4px;
}
.client-tile{
  width:42px;height:42px;border-radius:12px;
  background:var(--tile-bg);border:1.5px solid var(--tile-border);
  box-shadow:var(--tile-shadow);
  display:inline-flex;align-items:center;justify-content:center;
}
.client-tile svg{display:block;width:22px;height:22px}
.showcase-frame{
  border-radius:24px;padding:2.5px;min-width:0;
  background:linear-gradient(135deg,#a3e635,#16a34a 35%,#2563eb 75%,#22d3ee);
  box-shadow:var(--card-shadow);
}
.showcase-card{
  border-radius:21.5px;background:var(--card-bg);padding:1.75rem;
  display:flex;flex-direction:column;gap:1.125rem;
}
.sc-head{
  display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;
}
.sc-tool{
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.9375rem;font-weight:700;color:var(--ink);
}
.sc-valid{
  padding:4px 12px;border-radius:999px;font-size:.75rem;font-weight:700;
  background:var(--mcp-bg);color:var(--mcp-fg);border:1px solid var(--mcp-border);
  white-space:nowrap;
}
.sc-code{
  padding:14px 16px;border-radius:14px;
  background:var(--card-code-bg);
  border:1.5px solid var(--card-code-border);
  border-left:4px solid var(--emerald);
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.8125rem;line-height:1.6;color:var(--card-code-fg);
  overflow-x:auto;
}
.sc-meta{
  display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
}
.sc-tags{display:flex;flex-wrap:wrap;gap:6px}
.sc-tag{
  padding:3px 10px;border-radius:999px;font-size:.75rem;font-weight:600;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  background:var(--tag-bg);color:var(--tag-fg);
}
.sc-rev{
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.75rem;font-weight:600;color:var(--ink-muted);
}
.sc-divider{height:1px;background:var(--divider)}
.sc-retrieval{display:flex;flex-direction:column;gap:6px}
.sc-ret-label{
  font-size:.6875rem;font-weight:800;letter-spacing:.08em;color:var(--ink-muted);
}
.sc-answer{font-size:1.0625rem;font-weight:700;line-height:1.42;color:var(--ink)}
.sc-answer .ans-em{color:var(--emerald-dark)}
.sc-cite{
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.8125rem;font-weight:700;color:var(--blue);
}
.modal-backdrop{
  position:fixed;inset:0;background:rgba(11,13,20,.55);z-index:50;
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
.site-foot{margin-top:2rem}
@media (max-width:960px){
  .hero-grid{grid-template-columns:1fr;gap:2.5rem;padding:1.5rem 0 2.5rem}
  .shell main{align-items:flex-start}
}
@media (max-width:640px){
  .shell{padding:0 1.25rem}
  .nav-pills{display:none}
  .showcase-card{padding:1.25rem}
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

function renderClientStrip(): string {
  return CLIENT_ICONS.map(
    (c) =>
      `<span class="client-tile" title="${escapeHtml(c.label)}" aria-label="${escapeHtml(c.label)}">${c.svg}</span>`,
  ).join("");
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
<meta name="description" content="${esc(t.hero_sub)}">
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
<div class="landing-bg">
  <div class="bg-dots" aria-hidden="true"></div>
  <div class="bg-glow green" aria-hidden="true"></div>
  <div class="bg-glow blue" aria-hidden="true"></div>
  <div class="shell">
    <header class="top">
      <div class="wordmark">${brandMark()}<span>${BRAND_NAME}</span></div>
      <div class="top-right">
        <div class="nav-pills">
          <a class="pill" href="https://github.com/anonsaber/memit" target="_blank" rel="noopener" data-i18n="nav_oss">${esc(t.nav_oss)}</a>
          <span class="pill pill-mcp" data-i18n="nav_mcp">${esc(t.nav_mcp)}</span>
        </div>
        <div class="top-actions">
          <a class="icon-btn" id="dashLink" href="/dash" aria-label="${esc(t.sign_in)}" title="${esc(t.sign_in)}">${svgIcon("user")}</a>
          <button class="icon-btn" id="langToggle" type="button" aria-label="${esc(t.toggle_label)}" title="${esc(t.toggle_label)}">${svgIcon("globe")}</button>
        </div>
      </div>
    </header>

    <main>
      <section class="hero-grid">
        <div class="hero-copy">
          <span class="pill pill-eyebrow" data-i18n="hero_pill">${esc(t.hero_pill)}</span>
          <h1 id="heroHeadline">${esc(t.hero_h1_pre)}<span class="${esc(t.hero_h1_a_cls)}">${esc(t.hero_h1_a)}</span>${esc(t.hero_h1_mid)}<span class="${esc(t.hero_h1_b_cls)}">${esc(t.hero_h1_b)}</span></h1>
          <p class="hero-sub" id="heroSub">${esc(t.hero_sub_pre)}<span class="mention">${esc(t.hero_sub_mention)}</span>${esc(t.hero_sub_post)}</p>
          <div class="cta-row">
            <button class="btn btn-primary" id="installBtn" type="button" data-i18n="cta_connect">${esc(t.cta_connect)}</button>
          </div>
          <div class="works-strip">
            <span class="works-label" data-i18n="works_with">${esc(t.works_with)}</span>
            ${renderClientStrip()}
          </div>
        </div>

        <div class="showcase-frame">
          <div class="showcase-card">
            <div class="sc-head">
              <span class="sc-tool">memit:validate_wiki_page</span>
              <span class="sc-valid" data-i18n="card_valid">${esc(t.card_valid)}</span>
            </div>
            <div class="sc-code">
              <div>"page_id": "personal-s3-architecture",</div>
              <div>"relations": ["relates_to:tech-radar-sftpgo"],</div>
              <div>"citations": ["[^src-user-note]"]</div>
            </div>
            <div class="sc-meta">
              <div class="sc-tags">
                <span class="sc-tag">#storage</span>
                <span class="sc-tag">#s3</span>
                <span class="sc-tag">#rclone</span>
              </div>
              <span class="sc-rev" data-i18n="card_rev">${esc(t.card_rev)}</span>
            </div>
            <div class="sc-divider"></div>
            <div class="sc-retrieval">
              <div class="sc-ret-label" data-i18n="card_retrieval_label">${esc(t.card_retrieval_label)}</div>
              <div class="sc-answer" id="cardAnswer">${esc(t.card_answer_pre)}<span class="ans-em">${esc(t.card_answer_em)}</span>${esc(t.card_answer_post)}</div>
              <div class="sc-cite" data-i18n="card_backed_by">${esc(t.card_backed_by)}</div>
            </div>
          </div>
        </div>
      </section>
    </main>

    ${pageFooter(lang)}
  </div>
</div>

<div class="modal-backdrop" id="modalBackdrop">
  <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <h2 id="modalTitle" data-i18n="modal_title">${esc(t.modal_title)}</h2>
    <p data-i18n="modal_body">${esc(t.modal_body)}</p>
    <textarea id="installPrompt" readonly></textarea>
    <div class="cta-row">
      <button class="btn btn-primary" id="copyPromptBtn" type="button" data-i18n="modal_copy">${esc(t.modal_copy)}</button>
      <a class="btn btn-ghost" href="/download/skill.zip" data-i18n="modal_download">${esc(t.modal_download)}</a>
      <button class="btn btn-ghost" id="closeModalBtn" type="button" data-i18n="modal_close">${esc(t.modal_close)}</button>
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

  function renderRichParts(el, parts) {
    el.textContent = "";
    for (var i = 0; i < parts.length; i++) {
      var p = parts[i];
      if (p.cls) {
        var sp = document.createElement("span");
        sp.className = p.cls;
        sp.textContent = p.text;
        el.appendChild(sp);
      } else {
        el.appendChild(document.createTextNode(p.text));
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
    renderRichParts(document.getElementById("heroHeadline"), [
      { text: dict.hero_h1_pre },
      { text: dict.hero_h1_a, cls: dict.hero_h1_a_cls },
      { text: dict.hero_h1_mid },
      { text: dict.hero_h1_b, cls: dict.hero_h1_b_cls }
    ]);
    renderRichParts(document.getElementById("heroSub"), [
      { text: dict.hero_sub_pre },
      { text: dict.hero_sub_mention, cls: "mention" },
      { text: dict.hero_sub_post }
    ]);
    renderRichParts(document.getElementById("cardAnswer"), [
      { text: dict.card_answer_pre },
      { text: dict.card_answer_em, cls: "ans-em" },
      { text: dict.card_answer_post }
    ]);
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
