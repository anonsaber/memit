"""Shared visual system for the self-contained memit pages.

One set of tokens and base components for /admin, the password reset and
email verification pages, and the health page, so the four pages read as
one product. Clean neutral surfaces, hairline borders, one blue accent,
light and dark via prefers-color-scheme. No external requests, no web
fonts, no analytics.

# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
"""

from __future__ import annotations

PAGE_STYLE = """
:root{
  --bg:#f6f6f7; --surface:#ffffff; --surface-2:#fafafa;
  --line:#e4e4e7; --line-strong:#d4d4d8;
  --text:#18181b; --muted:#5f5f68;
  --accent:#2f4bd7; --accent-hover:#2740b8; --accent-soft:#eef1fe; --on-accent:#ffffff;
  --ok-bg:#e8f7ee; --ok-text:#166534;
  --warn-bg:#fdf3e3; --warn-text:#92400e;
  --err-bg:#fdecec; --err-text:#991b1b;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.04);
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#181818; --surface:#1f1f1f; --surface-2:#272727;
    --line:#313131; --line-strong:#3f3f46;
    --text:#f4f4f5; --muted:#a8a8b0;
    --accent:#8ea2f8; --accent-hover:#a9b8fa; --accent-soft:#232946; --on-accent:#14142a;
    --ok-bg:#17301f; --ok-text:#86efac;
    --warn-bg:#33270f; --warn-text:#fcd34d;
    --err-bg:#3a1a1a; --err-text:#fca5a5;
    --shadow:none;
  }
}
*{box-sizing:border-box}
html{scroll-padding-block-start:96px}
body{
  margin:0;background:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",
    "Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",sans-serif;
  font-size:1rem;line-height:1.55;-webkit-font-smoothing:antialiased;
}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.brand-mark{
  display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
  width:36px;height:36px;border-radius:10px;
  background:var(--accent);color:var(--on-accent);
  font-size:1.125rem;font-weight:700;line-height:1;
}
.card{
  background:var(--surface);border:1px solid var(--line);border-radius:16px;
  box-shadow:var(--shadow);
}
.field{margin-top:20px;min-width:0}
.field:first-of-type{margin-top:0}
.label-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}
label{font-size:.875rem;line-height:1.43;font-weight:550}
.opt{
  padding:1px 8px;border:1px solid var(--line);border-radius:999px;
  font-size:.75rem;line-height:1.5;font-weight:500;color:var(--muted);background:var(--surface-2);
}
.hint{margin:8px 0 0;font-size:.8125rem;line-height:1.45;color:var(--muted);overflow-wrap:anywhere}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.8125rem}
input[type=text],input[type=email],input[type=password],input[type=url],
input[type=number],select{
  width:100%;min-height:44px;padding:10px 12px;
  border:1px solid var(--line-strong);border-radius:10px;
  font:inherit;font-size:1rem;line-height:1.45;
  background:var(--surface);color:var(--text);
  transition:border-color 150ms ease-out,box-shadow 150ms ease-out;
}
input::placeholder{color:var(--muted);opacity:.75}
input:hover,select:hover{border-color:var(--muted)}
input:focus,select:focus{
  outline:none;border-color:var(--accent);
  box-shadow:0 0 0 3px var(--accent-soft);
}
.btn,.btn-sec,.btn-ghost{
  display:inline-flex;align-items:center;justify-content:center;gap:8px;
  min-height:40px;padding:8px 16px;border-radius:10px;
  font:inherit;font-size:.9375rem;line-height:1.4;font-weight:600;cursor:pointer;
  transition:background-color 150ms ease-out,border-color 150ms ease-out,transform 150ms ease-out;
  white-space:nowrap;
}
.btn{background:var(--accent);color:var(--on-accent);border:1px solid transparent}
.btn-sec{background:var(--surface);color:var(--text);border:1px solid var(--line-strong)}
.btn-ghost{
  background:transparent;color:var(--muted);border:1px solid transparent;
  min-height:36px;padding:6px 12px;font-size:.875rem;font-weight:550;
}
.btn:active,.btn-sec:active,.btn-ghost:active{transform:scale(.98)}
@media (hover:hover){
  .btn:hover{background:var(--accent-hover);text-decoration:none}
  .btn-sec:hover{border-color:var(--muted);background:var(--surface-2);text-decoration:none}
  .btn-ghost:hover{color:var(--text);background:var(--surface-2);text-decoration:none}
}
.msg{
  display:none;margin-top:16px;padding:12px 14px;border-radius:10px;
  font-size:.875rem;line-height:1.5;overflow-wrap:anywhere;
}
.msg.ok{display:block;background:var(--ok-bg);color:var(--ok-text)}
.msg.err{display:block;background:var(--err-bg);color:var(--err-text)}
.icon-btn{
  display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
  width:44px;height:44px;padding:0;border:1px solid var(--line);border-radius:12px;
  background:var(--surface);color:var(--muted);cursor:pointer;
  transition:background-color 150ms ease-out,border-color 150ms ease-out,color 150ms ease-out;
}
.icon-btn svg{display:block}
.icon-btn:active{transform:scale(.98)}
@media (hover:hover){
  .icon-btn:hover{color:var(--text);border-color:var(--line-strong);background:var(--surface-2);text-decoration:none}
}
.hidden{display:none!important}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{transition:none!important}
}
"""

_ICON_PATHS = {
    "home": '<path d="m4 11 8-7 8 7"/><path d="M6.5 9.5V20h11V9.5"/><path d="M10 20v-5h4v5"/>',
    "globe": (
        '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/>'
        '<path d="M12 3.5c2.3 2.4 3.4 5.2 3.4 8.5s-1.1 6.1-3.4 8.5'
        'c-2.3-2.4-3.4-5.2-3.4-8.5s1.1-6.1 3.4-8.5Z"/>'
    ),
    "logout": '<path d="M14 4h-7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h7"/><path d="M10 12h10"/><path d="m17 8 4 4-4 4"/>',
}


def svg_icon(name: str) -> str:
    """Return a 20px stroke icon (home, globe, or logout) in currentColor."""
    return (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{_ICON_PATHS[name]}</svg>'
    )
