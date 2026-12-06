"""Minimal self-contained HTML pages for email-driven auth flows.

Same style as the landing page: one HTML document with inline CSS and JS,
no external requests, no web fonts, no analytics. Both pages show one
language at a time, using the landing page's language detection
(localStorage, browser language, timezone) plus a toggle button; English
is the default. The verification result page renders the backend message
as-is, in English.
"""

from __future__ import annotations

import html

_PAGE_STYLE = """
:root {
  --ink-950: #17171a; --ink-500: #71717a;
  --paper: #fafaf7; --surface: #ffffff; --line: #e7e5e0;
  --accent-600: #2f4bd7; --accent-700: #2740b8;
  --color-bg: var(--paper); --color-surface: var(--surface);
  --color-text: var(--ink-950); --color-muted: var(--ink-500);
  --color-border: var(--line); --color-accent: var(--accent-600);
  --color-accent-hover: var(--accent-700); --color-on-accent: #ffffff;
  --danger: #b3261e;
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #121214; --surface: #1c1c1f; --line: #2c2c31;
    --ink-950: #f4f4f2; --ink-500: #9a9a94;
    --accent-600: #8ea2f8; --accent-700: #a9b8fa;
    --color-on-accent: #14142a; --danger: #ff8a80;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--color-bg); color: var(--color-text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif;
  font-size: 1rem; line-height: 1.6; -webkit-font-smoothing: antialiased;
  min-height: 100dvh; display: flex; align-items: center; justify-content: center;
  padding: 1.25rem;
}
.wrap {
  width: 100%; max-width: 32rem; background: var(--color-surface);
  border: 1px solid var(--color-border); border-radius: 1rem;
  padding: 1.5rem 1.5rem 2rem;
}
header.top {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 0 1rem; border-bottom: 1px solid var(--color-border);
}
.wordmark { font-size: 1.25rem; font-weight: 600; letter-spacing: -0.01em; }
.lang-toggle {
  font: inherit; font-size: 0.875rem; cursor: pointer;
  background: var(--color-surface); color: var(--color-text);
  border: 1px solid var(--color-border); border-radius: 999px;
  padding: 0.375rem 0.875rem;
  transition: border-color 200ms cubic-bezier(0.22, 1, 0.36, 1);
}
.lang-toggle:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
@media (hover: hover) {
  .lang-toggle:hover { border-color: var(--color-accent); }
  button.submit:hover { background: var(--color-accent-hover); }
}
@media (prefers-reduced-motion: reduce) {
  .lang-toggle, button.submit { transition: none; }
}
h1 { margin: 1.5rem 0 1rem; font-size: 1.5rem; line-height: 1.3; font-weight: 600; text-wrap: balance; }
p { margin: 0 0 1rem; }
.muted { color: var(--color-muted); }
label { display: block; margin: 0 0 0.25rem; font-weight: 600; }
input {
  display: block; width: 100%; min-height: 2.75rem; font: inherit; padding: 0.5rem 0.75rem; margin-bottom: 1rem;
  background: var(--color-surface); color: var(--color-text);
  border: 1px solid var(--color-border); border-radius: 0.625rem;
}
input:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
button.submit {
  width: 100%; min-height: 2.75rem; font: inherit; font-size: 1rem; font-weight: 600; cursor: pointer;
  background: var(--color-accent); color: var(--color-on-accent);
  border: 1px solid transparent; border-radius: 0.625rem; padding: 0.5rem 1rem;
  transition: background-color 200ms cubic-bezier(0.22, 1, 0.36, 1), transform 150ms cubic-bezier(0.22, 1, 0.36, 1);
}
button.submit:active { transform: scale(0.96); }
button.submit:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
#result { margin-top: 1rem; }
#result.error { color: var(--danger); }
a { color: var(--color-accent); }
"""

# Shared language detection (landing-page logic): localStorage, then
# browser language, then client timezone; English is the default.
_LANG_DETECT_JS = """
  var ZH_TIMEZONES = ["Asia/Shanghai", "Asia/Taipei", "Asia/Hong_Kong", "Asia/Macau", "Asia/Singapore"];
  var lang = "en";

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
"""

_RESET_FORM_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Reset your memit password.">
<title>Reset your memit password</title>
<style>__STYLE__</style>
</head>
<body>
<main class="wrap">
<header class="top">
<span class="wordmark">memit</span>
<button class="lang-toggle" id="langToggle" type="button" aria-label="Switch language">中文</button>
</header>
<h1 data-i18n="heading">Reset your memit password</h1>
<p class="muted" data-i18n="hint">Choose a new password. It must be at least 12 characters.</p>
__NOTE__
<form id="reset-form">
<input type="hidden" id="token" value="__TOKEN__">
<label for="password" data-i18n="pw_label">New password</label>
<input type="password" id="password" autocomplete="new-password" required minlength="12">
<label for="confirm" data-i18n="confirm_label">Confirm new password</label>
<input type="password" id="confirm" autocomplete="new-password" required minlength="12">
<button class="submit" type="submit" data-i18n="submit">Set new password</button>
</form>
<p id="result" role="status"></p>
<p class="muted"><a href="/" data-i18n="back_link">Back to memit</a></p>
<script>
(function () {
  var I18N = {
    en: {
      title: "Reset your memit password",
      heading: "Reset your memit password",
      hint: "Choose a new password. It must be at least 12 characters.",
      pw_label: "New password",
      confirm_label: "Confirm new password",
      submit: "Set new password",
      missing_token: "This link is incomplete. Request a new reset email.",
      mismatch: "The two passwords do not match.",
      setting: "Setting your new password…",
      network_error: "Network error. Please try again.",
      back_link: "Back to memit",
      toggle_label: "中文"
    },
    zh: {
      title: "重置 memit 密码",
      heading: "重置 memit 密码",
      hint: "设置一个新密码，至少 12 个字符。",
      pw_label: "新密码",
      confirm_label: "确认新密码",
      submit: "设置新密码",
      missing_token: "这个链接不完整，请重新申请一封重置邮件。",
      mismatch: "两次输入的密码不一致。",
      setting: "正在设置新密码…",
      network_error: "网络出错，请重试。",
      back_link: "回到 memit",
      toggle_label: "EN"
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
    document.getElementById("langToggle").textContent = dict.toggle_label;
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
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
</body>
</html>
"""

_VERIFIED_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>__STYLE__</style>
</head>
<body>
<main class="wrap">
<header class="top">
<span class="wordmark">memit</span>
<button class="lang-toggle" id="langToggle" type="button" aria-label="Switch language">中文</button>
</header>
<h1 data-result="__RESULT__">__HEADING__</h1>
<p>__MESSAGE__</p>
<p><a href="/" data-i18n="back_link">Back to memit</a></p>
<script>
(function () {
  var I18N = {
    en: {
      title_ok: "Email verified",
      title_fail: "Verification failed",
      heading_ok: "Your email is verified.",
      heading_fail: "This link did not work.",
      back_link: "Back to memit",
      toggle_label: "中文"
    },
    zh: {
      title_ok: "邮箱已验证",
      title_fail: "验证失败",
      heading_ok: "邮箱验证好了。",
      heading_fail: "这个链接已经不能用了。",
      back_link: "回到 memit",
      toggle_label: "EN"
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
    document.getElementById("langToggle").textContent = dict.toggle_label;
    try { window.localStorage.setItem("memit-lang", lang); } catch (e) {}
  }

  applyLang(detectLang());
  document.getElementById("langToggle").addEventListener("click", function () {
    applyLang(lang === "zh" ? "en" : "zh");
  });
})();
</script>
</main>
</body>
</html>
"""


def build_password_reset_form_html(token: str) -> str:
    """Render the reset form for a signed token (empty token renders an error note)."""
    note = (
        ""
        if token
        else '<p class="muted" data-i18n="missing_token">This link is incomplete. Request a new reset email.</p>'
    )
    return (
        _RESET_FORM_TEMPLATE.replace("__STYLE__", _PAGE_STYLE)
        .replace("__NOTE__", note)
        .replace("__TOKEN__", html.escape(token, quote=True))
        .replace("__LANG_SCRIPT__", _LANG_DETECT_JS)
    )


def build_email_verified_html(ok: bool, message: str) -> str:
    """Render the English-only result page for opening a verification link."""
    title = "Email verified" if ok else "Verification failed"
    heading = "Your email is verified." if ok else "This link did not work."
    return (
        _VERIFIED_TEMPLATE.replace("__STYLE__", _PAGE_STYLE)
        .replace("__TITLE__", title)
        .replace("__HEADING__", heading)
        .replace("__RESULT__", "ok" if ok else "fail")
        .replace("__MESSAGE__", html.escape(message))
        .replace("__LANG_SCRIPT__", _LANG_DETECT_JS)
    )
