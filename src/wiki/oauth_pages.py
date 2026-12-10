"""Self-contained OAuth 2.0 authorization consent page (/oauth/authorize).

# [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
"""

from __future__ import annotations

import html
from typing import Literal

from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, page_footer

Lang = Literal["en", "zh"]

_STRINGS: dict[Lang, dict[str, str]] = {
    "en": {
        "title": "Authorize MCP Access",
        "subtitle": "Sign in with your Memit account to grant this client MCP access.",
        "client_label": "Client",
        "redirect_label": "Redirect URI",
        "email": "Email",
        "password": "Password",
        "approve": "Authorize & Continue",
        "invalid_title": "Invalid OAuth Request",
        "back_home": "Back to Home",
    },
    "zh": {
        "title": "授权 MCP 访问",
        "subtitle": "使用你的 Memit 账号登录并授权该客户端访问 MCP。",
        "client_label": "客户端名称",
        "redirect_label": "回调地址",
        "email": "邮箱",
        "password": "密码",
        "approve": "登录并授权",
        "invalid_title": "无效的 OAuth 请求",
        "back_home": "返回首页",
    },
}

_AUTHORIZE_STYLE = PAGE_STYLE + """
body{
  min-height:100dvh;display:flex;flex-direction:column;align-items:center;
  padding:24px 16px 0;
}
.wrap{width:100%;max-width:460px;padding:32px;margin:auto 0}
.site-foot{align-self:stretch;margin-top:24px}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;
  padding-bottom:20px;border-bottom:1px solid var(--line);
}
.wordmark{display:inline-flex;align-items:center;gap:10px;font-size:1.125rem;font-weight:650}
h1{margin:24px 0 8px;font-size:1.35rem;line-height:1.3;font-weight:650}
.muted{color:var(--muted);margin:0 0 18px}
.meta{
  padding:12px 14px;border-radius:10px;background:var(--surface-2);
  border:1px solid var(--line);font-size:.875rem;line-height:1.5;margin-bottom:20px;
  overflow-wrap:anywhere;
}
.meta div+div{margin-top:6px}
.field{margin-top:16px}
.field label{display:block;font-size:.875rem;font-weight:600;margin-bottom:6px}
.field input{
  width:100%;padding:10px 12px;border-radius:10px;border:1px solid var(--line-strong);
  background:var(--surface);color:var(--text);font-size:1rem;
}
.err{
  margin-top:16px;padding:12px 14px;border-radius:10px;
  background:var(--err-bg);color:var(--err-text);font-size:.875rem;
}
button.submit{
  width:100%;min-height:46px;margin-top:22px;border:0;border-radius:10px;
  background:var(--accent);color:var(--on-accent);font-size:1rem;font-weight:600;cursor:pointer;
}
button.submit:hover{background:var(--accent-hover)}
.back{margin:20px 0 0;text-align:center;font-size:.875rem}
"""


def build_oauth_authorize_html(
    lang: Lang,
    client_id: str,
    client_name: str,
    redirect_uri: str,
    response_type: str,
    state: str,
    scope: str,
    code_challenge: str,
    code_challenge_method: str,
    error_message: str = "",
) -> str:
    """Render the OAuth 2.0 login and consent form."""
    t = _STRINGS[lang]
    esc = html.escape
    err_html = f'<div class="err">{esc(error_message)}</div>' if error_message else ""
    hidden_inputs = "".join(
        f'<input type="hidden" name="{esc(k)}" value="{esc(v)}" />'
        for k, v in (
            ("client_id", client_id),
            ("redirect_uri", redirect_uri),
            ("response_type", response_type),
            ("state", state),
            ("scope", scope),
            ("code_challenge", code_challenge),
            ("code_challenge_method", code_challenge_method),
        )
    )
    return (
        f'<!DOCTYPE html><html lang="{esc(lang)}"><head><meta charset="utf-8" />'
        f'<meta name="viewport" content="width=device-width,initial-scale=1" />'
        f"<title>{esc(t['title'])} — Memit</title>{favicon_link()}"
        f"<style>{_AUTHORIZE_STYLE}</style></head><body>"
        f'<main class="card wrap">'
        f'<header class="top"><span class="wordmark">{brand_mark()}Memit</span></header>'
        f"<h1>{esc(t['title'])}</h1>"
        f'<p class="muted">{esc(t["subtitle"])}</p>'
        f'<div class="meta">'
        f"<div><strong>{esc(t['client_label'])}:</strong> {esc(client_name)}</div>"
        f"<div><strong>{esc(t['redirect_label'])}:</strong> <code>{esc(redirect_uri)}</code></div>"
        f"</div>"
        f"{err_html}"
        f'<form method="post" action="/oauth/authorize">'
        f"{hidden_inputs}"
        f'<div class="field"><label for="email">{esc(t["email"])}</label>'
        f'<input id="email" name="email" type="email" required autocomplete="email" /></div>'
        f'<div class="field"><label for="password">{esc(t["password"])}</label>'
        f'<input id="password" name="password" type="password" required autocomplete="current-password" /></div>'
        f'<button class="submit" type="submit">{esc(t["approve"])}</button>'
        f"</form>"
        f'<p class="back"><a href="/">{esc(t["back_home"])}</a></p>'
        f"</main>{page_footer()}</body></html>"
    )


def build_oauth_error_html(lang: Lang, error_message: str) -> str:
    """Render an invalid OAuth request page without redirecting to an untrusted URI."""
    t = _STRINGS[lang]
    esc = html.escape
    return (
        f'<!DOCTYPE html><html lang="{esc(lang)}"><head><meta charset="utf-8" />'
        f'<meta name="viewport" content="width=device-width,initial-scale=1" />'
        f"<title>{esc(t['invalid_title'])} — Memit</title>{favicon_link()}"
        f"<style>{_AUTHORIZE_STYLE}</style></head><body>"
        f'<main class="card wrap">'
        f'<header class="top"><span class="wordmark">{brand_mark()}Memit</span></header>'
        f"<h1>{esc(t['invalid_title'])}</h1>"
        f'<div class="err">{esc(error_message)}</div>'
        f'<p class="back"><a href="/">{esc(t["back_home"])}</a></p>'
        f"</main>{page_footer()}</body></html>"
    )
