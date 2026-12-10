"""Minimal self-contained HTML pages for email-driven auth flows.

Shared visual tokens from wiki.page_style: one HTML document with inline CSS and JS,
no external requests, no web fonts, no analytics. Both pages show one
language at a time, using the landing page's language detection
(localStorage, browser language, timezone) plus a toggle button; English
is the default. The verification result page renders the backend message
as-is, in English.
"""

from __future__ import annotations

import html

from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, page_footer, svg_icon

_PAGE_STYLE = PAGE_STYLE + """
body{
  min-height:100dvh;display:flex;flex-direction:column;align-items:center;
  padding:24px 16px 0;
}
.wrap{width:100%;max-width:440px;padding:32px;margin:auto 0}
.site-foot{align-self:stretch}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding-bottom:20px;border-bottom:1px solid var(--line);
}
.wordmark{display:inline-flex;align-items:center;gap:12px}
h1{margin:28px 0 8px;font-size:1.5rem;line-height:1.3;font-weight:600;letter-spacing:-.01em;text-wrap:balance}
p{margin:0 0 16px}
.muted{color:var(--muted)}
form{margin-top:24px}
.field{margin-top:20px}
.field:first-of-type{margin-top:0}
button.submit{width:100%;min-height:48px;margin-top:28px;font-size:1rem}
#result{margin-top:20px}
#result:not(:empty){
  padding:12px 14px;border-radius:10px;font-size:.875rem;line-height:1.5;
  background:var(--ok-bg);color:var(--ok-text);overflow-wrap:anywhere;
}
#result.error{background:var(--err-bg);color:var(--err-text)}
.note{
  margin-top:20px;padding:12px 14px;border-radius:10px;
  background:var(--warn-bg);color:var(--warn-text);font-size:.875rem;line-height:1.5;
}
.back{margin:24px 0 0;text-align:center}
.status-icon{
  display:flex;align-items:center;justify-content:center;
  width:56px;height:56px;margin-top:28px;border-radius:50%;
  font-size:1.625rem;line-height:1;font-weight:600;
}
.status-icon svg{display:block;width:28px;height:28px}
.status-icon.ok{background:var(--ok-bg);color:var(--ok-text)}
.status-icon.fail{background:var(--err-bg);color:var(--err-text)}
.status-icon+h1{margin-top:20px}
@media(max-width:480px){
  body{padding:16px 12px 0}
  .wrap{padding:24px 20px}
}
"""

# Shared language detection (landing-page logic): localStorage, then
# browser language, then client timezone; English is the default.
_LANG_DETECT_JS = """
  var ZH_TIMEZONES = ["Asia/Shanghai", "Asia/Taipei", "Asia/Hong_Kong", "Asia/Macau", "Asia/Singapore"];
  var lang = "en";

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
"""

_RESET_FORM_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="description" content="Reset your Memit password.">
<title>Reset your Memit password</title>
__FAVICON__
<style>__STYLE__</style>
</head>
<body>
<main class="wrap card">
<header class="top">
<span class="wordmark">__BRAND_MARK__Memit</span>
<button class="icon-btn" id="langToggle" type="button" aria-label="Switch language" title="Switch language">__GLOBE_ICON__</button>
</header>
<h1 data-i18n="heading">Reset your Memit password</h1>
<p class="muted" data-i18n="hint">At least 12 characters.</p>
__NOTE__
<form id="reset-form">
<input type="hidden" id="token" value="__TOKEN__">
<div class="field">
<div class="label-row"><label for="password" data-i18n="pw_label">New password</label></div>
<input type="password" id="password" autocomplete="new-password" required minlength="12">
</div>
<div class="field">
<div class="label-row"><label for="confirm" data-i18n="confirm_label">Confirm new password</label></div>
<input type="password" id="confirm" autocomplete="new-password" required minlength="12">
</div>
<button class="btn submit" type="submit" data-i18n="submit">Set new password</button>
</form>
<p id="result" role="status"></p>
<p class="back"><a href="/" data-i18n="back_link">Back to Memit</a></p>
<script>
(function () {
  var I18N = {
    en: {
      title: "Reset your Memit password",
      heading: "Reset your Memit password",
      hint: "At least 12 characters.",
      pw_label: "New password",
      confirm_label: "Confirm new password",
      submit: "Set new password",
      missing_token: "This link is incomplete. Request a new reset email.",
      mismatch: "The two passwords do not match.",
      setting: "Setting your new password…",
      network_error: "Network error. Please try again.",
      back_link: "Back to Memit",
      foot_skill: "Skill package",
      foot_health: "Health",
      toggle_label: "Switch language"
    },
    zh: {
      title: "重置 Memit 密码",
      heading: "重置 Memit 密码",
      hint: "至少 12 个字符。",
      pw_label: "新密码",
      confirm_label: "确认新密码",
      submit: "设置新密码",
      missing_token: "这个链接不完整，请重新申请一封重置邮件。",
      mismatch: "两次输入的密码不一致。",
      setting: "正在设置新密码…",
      network_error: "网络出错，请重试。",
      back_link: "回到 Memit",
      foot_skill: "技能包",
      foot_health: "健康检查",
      toggle_label: "切换语言"
    }
  };
__LANG_SCRIPT__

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
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
    document.cookie = "memit-lang=" + lang + "; Path=/; Max-Age=31536000; SameSite=Lax" + (window.location.protocol === "https:" ? "; Secure" : "");
  }

  applyLang(detectLang());
  document.getElementById("langToggle").addEventListener("click", function () {
    applyLang(lang === "zh" ? "en" : "zh");
  });

  var form = document.getElementById("reset-form");
  var result = document.getElementById("result");
  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    var password = document.getElementById("password").value;
    var confirm = document.getElementById("confirm").value;
    if (password !== confirm) {
      result.textContent = I18N[lang].mismatch;
      result.className = "error";
      return;
    }
    result.textContent = I18N[lang].setting;
    result.className = "";
    try {
      var resp = await fetch("/api/v1/auth/password-reset/confirm", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({token: document.getElementById("token").value, new_password: password})
      });
      var data = await resp.json();
      result.textContent = data.message || (resp.ok ? "Password updated. You can log in now." : "Something went wrong.");
      result.className = resp.ok ? "" : "error";
      if (resp.ok) { form.style.display = "none"; }
    } catch (err) {
      result.textContent = I18N[lang].network_error;
      result.className = "error";
    }
  });
})();
</script>
</main>
__FOOTER__
</body>
</html>
"""

_VERIFIED_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>__TITLE__</title>
__FAVICON__
<style>__STYLE__</style>
</head>
<body>
<main class="wrap card">
<header class="top">
<span class="wordmark">__BRAND_MARK__Memit</span>
<button class="icon-btn" id="langToggle" type="button" aria-label="Switch language" title="Switch language">__GLOBE_ICON__</button>
</header>
<div class="status-icon __RESULT__" aria-hidden="true">__MARK__</div>
<h1 data-result="__RESULT__">__HEADING__</h1>
<p class="muted">__MESSAGE__</p>
<p class="back"><a class="btn-sec" href="/" data-i18n="back_link">Back to Memit</a></p>
<script>
(function () {
  var I18N = {
    en: {
      title_ok: "Email verified",
      title_fail: "Verification failed",
      heading_ok: "Your email is verified.",
      heading_fail: "This link did not work.",
      back_link: "Back to Memit",
      foot_skill: "Skill package",
      foot_health: "Health",
      toggle_label: "Switch language"
    },
    zh: {
      title_ok: "邮箱已验证",
      title_fail: "验证失败",
      heading_ok: "邮箱验证好了。",
      heading_fail: "这个链接已经不能用了。",
      back_link: "回到 Memit",
      foot_skill: "技能包",
      foot_health: "健康检查",
      toggle_label: "切换语言"
    }
  };
__LANG_SCRIPT__

  function applyLang(next) {
    lang = next;
    var dict = I18N[lang];
    var result = document.querySelector("h1").getAttribute("data-result");
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.title = result === "ok" ? dict.title_ok : dict.title_fail;
    document.querySelector("h1").textContent = result === "ok" ? dict.heading_ok : dict.heading_fail;
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i++) {
      var key = nodes[i].getAttribute("data-i18n");
      if (dict[key] !== undefined) nodes[i].textContent = dict[key];
    }
    var toggle = document.getElementById("langToggle");
    toggle.setAttribute("aria-label", dict.toggle_label);
    toggle.title = dict.toggle_label;
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
    document.cookie = "memit-lang=" + lang + "; Path=/; Max-Age=31536000; SameSite=Lax" + (window.location.protocol === "https:" ? "; Secure" : "");
  }

  applyLang(detectLang());
  document.getElementById("langToggle").addEventListener("click", function () {
    applyLang(lang === "zh" ? "en" : "zh");
  });
})();
</script>
</main>
__FOOTER__
</body>
</html>
"""


def build_password_reset_form_html(token: str) -> str:
    """Render the reset form for a signed token (empty token renders an error note)."""
    note = (
        ""
        if token
        else '<p class="note" data-i18n="missing_token">This link is incomplete. Request a new reset email.</p>'
    )
    return (
        _RESET_FORM_TEMPLATE.replace("__STYLE__", _PAGE_STYLE)
        .replace("__FAVICON__", favicon_link())
        .replace("__BRAND_MARK__", brand_mark())
        .replace("__NOTE__", note)
        .replace("__TOKEN__", html.escape(token, quote=True))
        .replace("__GLOBE_ICON__", svg_icon("globe"))
        .replace("__LANG_SCRIPT__", _LANG_DETECT_JS)
        .replace("__FOOTER__", page_footer())
    )


def build_email_verified_html(ok: bool, message: str) -> str:
    """Render the English-only result page for opening a verification link."""
    title = "Email verified" if ok else "Verification failed"
    heading = "Your email is verified." if ok else "This link did not work."
    return (
        _VERIFIED_TEMPLATE.replace("__STYLE__", _PAGE_STYLE)
        .replace("__FAVICON__", favicon_link())
        .replace("__BRAND_MARK__", brand_mark())
        .replace("__TITLE__", title)
        .replace("__HEADING__", heading)
        .replace("__RESULT__", "ok" if ok else "fail")
        .replace("__MARK__", svg_icon("check" if ok else "close"))
        .replace("__MESSAGE__", html.escape(message))
        .replace("__GLOBE_ICON__", svg_icon("globe"))
        .replace("__LANG_SCRIPT__", _LANG_DETECT_JS)
        .replace("__FOOTER__", page_footer())
    )
