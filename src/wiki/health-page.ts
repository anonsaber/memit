/**
 * Human-readable health page served on GET /v1/health for browser navigation.
 */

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

const STRINGS: Record<UiLang, Record<string, string>> = {
  en: {
    title: `${BRAND_NAME} Health`,
    status_ok: "Healthy",
    status_bad: "Unhealthy",
    explain_ok: "The empty-page probe found the expected 36 errors.",
    explain_bad: "The empty-page probe did not find the expected 36 errors.",
    service: "Service",
    api_version: "API version",
    schema_version: "Schema version",
    field_count: "Field count",
    contract_self_check: "Contract self-check",
    probe_errors: "Probe errors",
    probe_expected: "Expected probe errors",
    probe_ms: "Probe time (ms)",
    commit: "Commit",
    runtime: "Runtime",
    back_home: "Back to Home",
    expected_note: "errors from an empty page",
  },
  zh: {
    title: `${BRAND_NAME} 健康检查`,
    status_ok: "正常",
    status_bad: "异常",
    explain_ok: "空页面探针找到的 36 个错误都在预期内。",
    explain_bad: "空页面探针没找到预期的 36 个错误。",
    service: "服务",
    api_version: "API 版本",
    schema_version: "Schema 版本",
    field_count: "字段数",
    contract_self_check: "合约自检",
    probe_errors: "探针错误数",
    probe_expected: "预期探针错误数",
    probe_ms: "探针耗时（毫秒）",
    commit: "提交",
    runtime: "运行环境",
    back_home: "返回首页",
    expected_note: "空页面应有的错误数",
  },
};

const HEALTH_CSS =
  PAGE_STYLE +
  `
.wrap{width:100%;max-width:680px;margin:0 auto;padding:32px 20px 0}
header.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:24px;
}
.brand{display:inline-flex;align-items:center;gap:12px}
.status-card{padding:28px}
.status{display:flex;align-items:center;gap:16px}
.status .mark{
  display:flex;align-items:center;justify-content:center;flex-shrink:0;
  width:52px;height:52px;border-radius:50%;font-size:1.5rem;line-height:1;font-weight:600;
}
.status .mark svg{display:block;width:28px;height:28px}
.status.ok .mark{background:var(--ok-bg);color:var(--ok-text)}
.status.bad .mark{background:var(--err-bg);color:var(--err-text)}
.status h1{margin:0;font-size:1.625rem;line-height:1.25;font-weight:600;letter-spacing:-.01em}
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
`;

export interface HealthPageParams {
  status: string;
  service: string;
  apiVersion: string;
  schemaVersion: number;
  commitShort: string;
  runtime: string;
  fieldCount: number;
  probeErrorCount: number;
  probeExpectedErrorCount: number;
  contractSelfCheck: string;
  probeMs: number;
  lang: UiLang;
}

export function buildHealthHtml(params: HealthPageParams): string {
  const t = STRINGS[params.lang];
  const esc = escapeHtml;
  const ok = params.contractSelfCheck === "pass" && params.status === "ok";
  const mark = svgIcon(ok ? "check" : "close");
  const state = ok ? "ok" : "bad";
  const statusText = ok ? t.status_ok! : t.status_bad!;
  const explain = ok ? t.explain_ok! : t.explain_bad!;

  const rows: Array<[string, string]> = [
    [t.service!, params.service],
    [t.api_version!, params.apiVersion],
    [t.schema_version!, String(params.schemaVersion)],
    [t.field_count!, String(params.fieldCount)],
    [t.contract_self_check!, params.contractSelfCheck],
    [t.probe_errors!, String(params.probeErrorCount)],
    [t.probe_expected!, `${params.probeExpectedErrorCount} (${t.expected_note!})`],
    [t.probe_ms!, String(params.probeMs)],
    [t.commit!, params.commitShort],
    [t.runtime!, params.runtime],
  ];
  const rowsHtml = rows
    .map(
      ([label, value]) =>
        `<div class="row"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`,
    )
    .join("");

  return `<!DOCTYPE html>
<html lang="${esc(params.lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${esc(t.title!)}</title>
${faviconLink()}
<style>${HEALTH_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <span class="brand">${brandMark()}${esc(t.title!)}</span>
    <a class="icon-btn" href="/" aria-label="${esc(t.back_home!)}" title="${esc(t.back_home!)}">${svgIcon("home")}</a>
  </header>
  <section class="card status-card">
    <div class="status ${state}">
      <span class="mark" aria-hidden="true">${mark}</span>
      <h1>${esc(statusText)}</h1>
    </div>
    <p class="explain">${esc(explain)}</p>
  </section>
  <section class="card facts-card">
    <dl class="facts">${rowsHtml}</dl>
  </section>
  ${pageFooter(params.lang)}
</div>
</body>
</html>`;
}
