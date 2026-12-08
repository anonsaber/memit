"""Shared visual system for the self-contained memit pages.

One set of tokens and base components for /admin, the password reset and
email verification pages, and the health page, so the four pages read as
one product. Clean neutral surfaces, hairline borders, one blue accent,
light and dark via prefers-color-scheme. No external requests, no web
fonts, no analytics.

# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
"""

from __future__ import annotations

from urllib.parse import quote

PAGE_STYLE = """
:root{
  --bg:#f6f6f7; --surface:#ffffff; --surface-2:#fafafa;
  --line:#e4e4e7; --line-strong:#d4d4d8;
  --text:#18181b; --muted:#5f5f68;
  --accent:#2f4bd7; --accent-hover:#2740b8; --accent-soft:#eef1fe; --on-accent:#ffffff;
  --ok-bg:#e8f7ee; --ok-text:#166534; --ok-solid:#166534;
  --warn-bg:#fdf3e3; --warn-text:#92400e;
  --err-bg:#fdecec; --err-text:#991b1b; --err-solid:#991b1b;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.04);
}
@media (prefers-color-scheme:dark){
  :root{
    --bg:#181818; --surface:#1f1f1f; --surface-2:#272727;
    --line:#313131; --line-strong:#3f3f46;
    --text:#f4f4f5; --muted:#a8a8b0;
    --accent:#8ea2f8; --accent-hover:#a9b8fa; --accent-soft:#232946; --on-accent:#14142a;
    --ok-bg:#17301f; --ok-text:#86efac; --ok-solid:#166534;
    --warn-bg:#33270f; --warn-text:#fcd34d;
    --err-bg:#3a1a1a; --err-text:#fca5a5; --err-solid:#991b1b;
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
.brand-mark svg{display:block;width:22px;height:22px}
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
.toast{
  position:fixed;left:0;right:0;bottom:0;z-index:60;
  padding:14px max(20px,env(safe-area-inset-right))
    calc(14px + env(safe-area-inset-bottom)) max(20px,env(safe-area-inset-left));
  border-radius:0;background:var(--text);color:var(--bg);
  font-size:.9375rem;line-height:1.5;font-weight:550;text-align:center;
  overflow-wrap:anywhere;opacity:0;visibility:hidden;pointer-events:none;
  transform:translateY(100%);
  transition:opacity 180ms ease-out,transform 180ms ease-out,visibility 180ms;
}
.toast.show{opacity:1;visibility:visible;transform:translateY(0)}
.toast.ok{background:var(--ok-solid);color:#fff}
.toast.err{background:var(--err-solid);color:#fff}
.icon-btn{
  display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;
  width:44px;height:44px;padding:0;border:1px solid var(--line);border-radius:12px;
  background:var(--surface);color:var(--muted);cursor:pointer;
  transition:background-color 150ms ease-out,border-color 150ms ease-out,color 150ms ease-out;
}
.icon-btn svg{display:block;width:17px;height:17px;stroke-width:1.18}
.icon-btn:active{transform:scale(.98)}
@media (hover:hover){
  .icon-btn:hover{color:var(--text);border-color:var(--line-strong);background:var(--surface-2);text-decoration:none}
}
.hidden{display:none!important}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{transition:none!important}
}
"""

# IconMCP outline icons (https://iconmcp.com/mcp), 16-unit grid,
# currentColor stroke. Inner markup only; svg_icon adds the wrapper.
_ICON_PATHS = {
    "home": (
        '<path d="M3.234 6.15 L6.734 3.286 C7.47 2.683 8.53 2.683 9.266 3.286 '
        'L12.766 6.15 C13.231 6.53 13.5 7.098 13.5 7.698 L13.5 11.5 '
        'C13.5 12.605 12.605 13.5 11.5 13.5 L4.5 13.5 C3.395 13.5 2.5 12.605 '
        '2.5 11.5 L2.5 7.698 C2.5 7.098 2.769 6.53 3.234 6.15 Z"/>'
        '<path d="M6.25 13.5 L6.25 11.2 C6.25 10.537 6.787 10 7.45 10 '
        'L8.55 10 C9.213 10 9.75 10.537 9.75 11.2 L9.75 13.5"/>'
    ),
    "globe": (
        '<circle cx="8" cy="8" r="6"/><line x1="2" y1="8" x2="14" y2="8"/>'
        '<ellipse cx="8" cy="8" rx="2.5" ry="6"/>'
    ),
    "logout": (
        '<path d="M6.25 2.25 L4.75 2.25 C3.922 2.25 3.25 2.922 3.25 3.75 '
        'L3.25 12.25 C3.25 13.078 3.922 13.75 4.75 13.75 L6.25 13.75"/>'
        '<line x1="6.75" y1="8" x2="13.5" y2="8"/>'
        '<path d="M10.5 5 L13.5 8 L10.5 11"/>'
    ),
    "login": (
        '<path d="M9.75 2.25 L11.25 2.25 C12.078 2.25 12.75 2.922 12.75 3.75 '
        'L12.75 12.25 C12.75 13.078 12.078 13.75 11.25 13.75 L9.75 13.75"/>'
        '<line x1="2.5" y1="8" x2="9.25" y2="8"/>'
        '<path d="M6.25 5 L9.25 8 L6.25 11"/>'
    ),
    "user": (
        '<circle cx="8" cy="5" r="2.75"/>'
        '<path d="M2.75 13.75 C3.3 11.15 5.4 9.5 8 9.5 '
        'C10.6 9.5 12.7 11.15 13.25 13.75"/>'
    ),
    "lock": (
        '<path d="M5.25 7 V5 A2.75 2.75 0 0 1 10.75 5 V7"/>'
        '<rect x="3" y="7" width="10" height="7" rx="2"/>'
        '<line x1="8" y1="9.75" x2="8" y2="11.25"/>'
    ),
    "cpu": (
        '<rect x="4" y="4" width="8" height="8" rx="2"/>'
        '<rect x="6.25" y="6.25" width="3.5" height="3.5" rx="0.6"/>'
        '<line x1="6.5" y1="1.75" x2="6.5" y2="4"/>'
        '<line x1="9.5" y1="1.75" x2="9.5" y2="4"/>'
        '<line x1="6.5" y1="12" x2="6.5" y2="14.25"/>'
        '<line x1="9.5" y1="12" x2="9.5" y2="14.25"/>'
        '<line x1="1.75" y1="6.5" x2="4" y2="6.5"/>'
        '<line x1="1.75" y1="9.5" x2="4" y2="9.5"/>'
        '<line x1="12" y1="6.5" x2="14.25" y2="6.5"/>'
        '<line x1="12" y1="9.5" x2="14.25" y2="9.5"/>'
    ),
    "users": (
        '<circle cx="6" cy="5.25" r="2.5"/>'
        '<path d="M1.75 13.5 C2.25 11.25 3.9 9.75 6 9.75 '
        'C8.1 9.75 9.75 11.25 10.25 13.5"/>'
        '<path d="M10.25 2.85 A2.5 2.5 0 0 1 10.25 7.65"/>'
        '<path d="M11.75 10 C12.9 10.5 13.7 11.8 14 13.5"/>'
    ),
    "mail": (
        '<rect x="2" y="3.25" width="12" height="9.5" rx="2"/>'
        '<path d="M2.064 4.76 L8 9 L13.936 4.76"/>'
    ),
    "shield": (
        '<path d="M5 2.5 L11 2.5 A2 2 0 0 1 13 4.5 L13 6.525 '
        'C13 8.02 13 9.805 8 14 C3 9.805 3 8.02 3 6.525 '
        'L3 4.5 A2 2 0 0 1 5 2.5 Z"/>'
    ),
    "key": (
        '<circle cx="5" cy="11" r="3"/>'
        '<line x1="7.12" y1="8.88" x2="13.5" y2="2.5"/>'
        '<line x1="11.5" y1="4.5" x2="13.25" y2="6.25"/>'
        '<line x1="9.25" y1="6.75" x2="10.75" y2="8.25"/>'
    ),
    "plug": (
        '<path d="M4 5.5 H12 V8 A4 4 0 0 1 4 8 Z"/>'
        '<line x1="6" y1="2" x2="6" y2="5.5"/>'
        '<line x1="10" y1="2" x2="10" y2="5.5"/>'
        '<line x1="8" y1="12" x2="8" y2="14.25"/>'
    ),
    # memit brand mark: IconMCP ``ai-knowledge`` — a book with a knowledge
    # spark, for the AI-first wiki.
    "ai-knowledge": (
        '<path d="M3.25 12.5 V3.5 A1.5 1.5 0 0 1 4.75 2 H12.75 V14 H4.75 '
        'A1.5 1.5 0 0 1 3.25 12.5 Z"/>'
        '<path d="M3.25 12.5 A1.5 1.5 0 0 1 4.75 11 H12.75"/>'
        '<path d="M8 4.25 C8.225 5.713 8.787 6.275 10.25 6.5 '
        'C8.787 6.725 8.225 7.287 8 8.75 C7.775 7.287 7.213 6.725 '
        '5.75 6.5 C7.213 6.275 7.775 5.713 8 4.25 Z"/>'
    ),
    "check": '<path d="M2.75 8.5 L6.25 12 L13.25 4.5"/>',
    "close": (
        '<line x1="3.75" y1="3.75" x2="12.25" y2="12.25"/>'
        '<line x1="12.25" y1="3.75" x2="3.75" y2="12.25"/>'
    ),
}


def svg_icon(name: str) -> str:
    """Return a 20px IconMCP outline icon in currentColor.

    IconMCP draws on a 16-unit grid with stroke-width 0.833 at 24px;
    rendered at 20px, stroke-width 1 keeps the same visual weight.
    """
    return (
        '<svg width="20" height="20" viewBox="0 0 16 16" fill="none" '
        'stroke="currentColor" stroke-width="1" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{_ICON_PATHS[name]}</svg>'
    )


def brand_mark() -> str:
    """Return the memit brand mark: IconMCP ``ai-knowledge`` on the accent tile."""
    return f'<span class="brand-mark" aria-hidden="true">{svg_icon("ai-knowledge")}</span>'


def brand_icon_data_uri() -> str:
    """Return a data:image/svg+xml URI for the IconMCP brand mark."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" '
        'fill="none" stroke="#2f4bd7" stroke-width="1" '
        f'stroke-linecap="round" stroke-linejoin="round">{_ICON_PATHS["ai-knowledge"]}</svg>'
    )
    return f"data:image/svg+xml,{quote(svg, safe='')}"


def favicon_link() -> str:
    """Return an inline SVG favicon using the same IconMCP brand mark."""
    return f'<link rel="icon" href="{brand_icon_data_uri()}">'
