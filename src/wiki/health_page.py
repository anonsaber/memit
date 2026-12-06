"""Human-readable health page served on GET /v1/health for browser navigation.

API clients (Accept: */* or application/json) keep receiving the flat JSON
diagnostics; browsers (Accept: text/html) get this page instead. The page
shows exactly the same facts as the JSON, plus one plain-language line that
states what the probe numbers mean, so a bare `probe_error_count` is never
mistaken for an outage. Status is text plus an icon, never colour alone.

Visual tokens match the landing page (one accent per product): warm paper,
blue accent, dark mode via prefers-color-scheme. No loading signals, no
hero, no decoration — a tool page opens directly into its content.
"""

from __future__ import annotations

import html
from typing import Literal

Lang = Literal["en", "zh"]

_STRINGS: dict[Lang, dict[str, str]] = {
    "en": {
        "title": "Memit Health",
        "status_ok": "Healthy",
        "status_bad": "Unhealthy",
        "explain_ok": "Self-check passed. The empty-page probe found the 36 errors it should, and nothing unexpected.",
        "explain_bad": "Self-check failed. The empty-page probe did not find the expected 36 errors.",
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
        "explain_ok": "自检通过。空页面探针找到的 36 个错误都在预期内，没有多余的。",
        "explain_bad": "自检没通过。空页面探针没找到预期的 36 个错误。",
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

_HEALTH_CSS = """
:root {
  --paper: #fafaf7; --surface: #ffffff; --line: #e7e5e0;
  --ink: #17171a; --muted: #71717a;
  --accent: #2f4bd7; --accent-hover: #2740b8;
  --ok: #15803d; --err: #b91c1c;
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #121214; --surface: #1c1c1f; --line: #2c2c31;
    --ink: #f4f4f2; --muted: #9a9a94;
    --accent: #8ea2f8; --accent-hover: #a9b8fa;
    --ok: #4ade80; --err: #f87171;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--paper); color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif;
  font-size: 1rem; line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); }
.wrap { width: 100%; max-width: 44rem; margin: 0 auto; padding: 2rem 1.25rem 4rem; }
.status { display: flex; align-items: center; gap: 0.75rem; margin: 0; }
.status .mark { font-size: 1.875rem; line-height: 1; }
.status.ok .mark { color: var(--ok); }
.status.bad .mark { color: var(--err); }
.status h1 { margin: 0; font-size: 1.875rem; line-height: 1.2; font-weight: 600; letter-spacing: -0.01em; }
.explain { margin: 1rem 0 0; max-width: 38rem; }
.facts { margin: 2rem 0 0; border-top: 1px solid var(--line); }
.facts .row {
  display: flex; justify-content: space-between; gap: 1rem;
  padding: 0.75rem 0; border-bottom: 1px solid var(--line);
}
.facts .row dt { color: var(--muted); }
.facts .row dd { margin: 0; font-variant-numeric: tabular-nums; text-align: right; overflow-wrap: anywhere; }
.foot { margin-top: 2rem; padding-top: 1.5rem; border-top: 1px solid var(--line); color: var(--muted); font-size: 0.875rem; }
.foot a { color: var(--muted); }
.foot a:hover { color: var(--accent); }
@media (prefers-reduced-motion: reduce) {
  * { transition: none; }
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
    mark = "✓" if ok else "✗"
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
<style>{_HEALTH_CSS}</style>
</head>
<body>
<div class="wrap">
  <div class="status {state}">
    <span class="mark" aria-hidden="true">{mark}</span>
    <h1>{html.escape(status_text)}</h1>
  </div>
  <p class="explain">{html.escape(explain)}</p>
  <dl class="facts">{rows_html}</dl>
  <footer class="foot">
    <a href="/">{html.escape(t["back_home"])}</a>
  </footer>
</div>
</body>
</html>"""
