"""Human-readable health page served on GET /v1/health for browser navigation.

API clients (Accept: */* or application/json) keep receiving the flat JSON
diagnostics; browsers (Accept: text/html) get this page instead. The page
shows exactly the same facts as the JSON, plus one plain-language line that
states what the probe numbers mean, so a bare `probe_error_count` is never
mistaken for an outage. Status is text plus an icon, never colour alone.

Visual tokens come from wiki.page_style, shared with the admin and auth
pages (one accent per product, dark mode via prefers-color-scheme). No
loading signals, no hero, no decoration — a tool page opens directly
into its content.
"""

from __future__ import annotations

import html
from typing import Literal

from wiki.page_style import PAGE_STYLE, brand_mark, favicon_link, page_footer, svg_icon

Lang = Literal["en", "zh"]

_STRINGS: dict[Lang, dict[str, str]] = {
    "en": {
        "title": "Memit Health",
        "status_ok": "Healthy",
        "status_bad": "Unhealthy",
        "explain_ok": "The empty-page probe found the expected 36 errors.",
        "explain_bad": "The empty-page probe did not find the expected 36 errors.",
        "service": "Service",
        "api_version": "API version",
        "schema_version": "Schema version",
        "field_count": "Field count",
        "contract_self_check": "Contract self-check",
        "probe_errors": "Probe errors",
        "probe_expected": "Expected probe errors",
        "probe_ms": "Probe time (ms)",
        "commit": "Commit",
        "runtime": "Runtime",
        "back_home": "Back to Home",
        "expected_note": "errors from an empty page",
    },
    "zh": {
        "title": "Memit 健康检查",
        "status_ok": "正常",
        "status_bad": "异常",
        "explain_ok": "空页面探针找到的 36 个错误都在预期内。",
        "explain_bad": "空页面探针没找到预期的 36 个错误。",
        "service": "服务",
        "api_version": "API 版本",
        "schema_version": "Schema 版本",
        "field_count": "字段数",
        "contract_self_check": "合约自检",
        "probe_errors": "探针错误数",
        "probe_expected": "预期探针错误数",
        "probe_ms": "探针耗时（毫秒）",
        "commit": "提交",
        "runtime": "运行环境",
        "back_home": "返回首页",
        "expected_note": "空页面应有的错误数",
    },
}

_HEALTH_CSS = PAGE_STYLE + """
.wrap{width:100%;max-width:680px;margin:0 auto;padding:32px 20px 0}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:24px;
}
.brand{display:inline-flex;align-items:center;gap:10px;font-size:1.0625rem;font-weight:650;letter-spacing:-.01em}
.status-card{padding:28px}
.status{display:flex;align-items:center;gap:16px}
.status .mark{
  display:flex;align-items:center;justify-content:center;flex-shrink:0;
  width:52px;height:52px;border-radius:50%;font-size:1.5rem;line-height:1;font-weight:650;
}
.status .mark svg{display:block;width:28px;height:28px}
.status.ok .mark{background:var(--ok-bg);color:var(--ok-text)}
.status.bad .mark{background:var(--err-bg);color:var(--err-text)}
.status h1{margin:0;font-size:1.625rem;line-height:1.25;font-weight:650;letter-spacing:-.01em}
.explain{margin:16px 0 0;color:var(--muted);max-width:38rem;text-wrap:pretty}
.facts-card{margin-top:20px;padding:8px 28px}
.facts{margin:0}
.facts .row{
  display:flex;justify-content:space-between;gap:24px;
  padding:14px 0;border-bottom:1px solid var(--line);
}
.facts .row:last-child{border-bottom:none}
.facts .row dt{color:var(--muted);font-size:.9375rem}
.facts .row dd{
  margin:0;font-weight:550;font-variant-numeric:tabular-nums;
  text-align:right;overflow-wrap:anywhere;min-width:0;
}
@media(max-width:560px){
  .wrap{padding:20px 16px 0}
  .status-card{padding:22px 20px}
  .facts-card{padding:4px 20px}
  .facts .row{gap:16px;padding:12px 0}
}
"""


def build_health_html(
    *,
    status: str,
    service: str,
    api_version: str,
    schema_version: int,
    commit_short: str,
    runtime: str,
    field_count: int,
    probe_error_count: int,
    probe_expected_error_count: int,
    contract_self_check: str,
    probe_ms: float,
    lang: Lang,
) -> str:
    """Render the health page.

    `probe_error_count` is the deviation from the expected count (0 when
    healthy); the page states that meaning in words so the number is never
    read as an outage. `lang` is "en" or "zh".
    """
    t = _STRINGS[lang]
    ok = contract_self_check == "pass" and status == "ok"
    mark = svg_icon("check" if ok else "close")
    state = "ok" if ok else "bad"
    status_text = t["status_ok"] if ok else t["status_bad"]
    explain = t["explain_ok"] if ok else t["explain_bad"]
    rows = [
        (t["service"], service),
        (t["api_version"], api_version),
        (t["schema_version"], str(schema_version)),
        (t["field_count"], str(field_count)),
        (t["contract_self_check"], contract_self_check),
        (t["probe_errors"], str(probe_error_count)),
        (t["probe_expected"], f"{probe_expected_error_count} ({t['expected_note']})"),
        (t["probe_ms"], str(probe_ms)),
        (t["commit"], commit_short),
        (t["runtime"], runtime),
    ]
    rows_html = "".join(
        f"<div class=\"row\"><dt>{html.escape(label)}</dt>"
        f"<dd>{html.escape(value)}</dd></div>"
        for label, value in rows
    )
    return f"""<!DOCTYPE html>
<html lang="{html.escape(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{html.escape(t["title"])}</title>
{favicon_link()}
<style>{_HEALTH_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <span class="brand">{brand_mark()}{html.escape(t["title"])}</span>
    <a class="icon-btn" href="/" aria-label="{html.escape(t["back_home"])}" title="{html.escape(t["back_home"])}">{svg_icon("home")}</a>
  </header>
  <section class="card status-card">
    <div class="status {state}">
      <span class="mark" aria-hidden="true">{mark}</span>
      <h1>{html.escape(status_text)}</h1>
    </div>
    <p class="explain">{html.escape(explain)}</p>
  </section>
  <section class="card facts-card">
    <dl class="facts">{rows_html}</dl>
  </section>
  {page_footer()}
</div>
</body>
</html>"""
