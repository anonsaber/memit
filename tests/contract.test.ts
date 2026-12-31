import { describe, expect, it } from "vitest";
import {
  API_VERSION,
  FIELD_COUNT,
  FIELD_REGISTRY,
  PAGE_SCHEMA,
  SCHEMA_VERSION,
  buildContractDocument,
  normalizeContractEnums,
  normalizePageKinds,
  validatePage,
  validatePageTransition,
} from "../src/wiki/contract.js";
import { classifyMaintenanceDiff } from "../src/wiki/maintenance.js";
import {
  OpenAiContentReviewer,
  RETRY_TIMEOUT_BUDGET_MS,
  buildPreviousVersionDiff,
  parseReviewJson,
  parseSseChatCompletion,
} from "../src/wiki/review.js";
import { makeValidPage } from "./helpers.js";

describe("Flat v1 Wiki Contract (37 fields)", () => {
  it("exports exact 37 required top-level fields and flat schema", () => {
    expect(API_VERSION).toBe("v1");
    expect(SCHEMA_VERSION).toBe(1);
    expect(FIELD_COUNT).toBe(37);
    expect(FIELD_REGISTRY.length).toBe(37);
    const doc = buildContractDocument();
    expect(doc.schema_version).toBe(1);
    expect(doc.field_count).toBe(37);
    expect((PAGE_SCHEMA.required as string[]).length).toBe(37);
    expect(PAGE_SCHEMA.additionalProperties).toBe(false);
  });

  it("validates a complete 37-field page with zero issues in <25ms", () => {
    const page = makeValidPage();
    const t0 = performance.now();
    const issues = validatePage(page);
    const elapsed = performance.now() - t0;
    expect(issues).toEqual([]);
    expect(elapsed).toBeLessThan(25);
  });

  it("page_kind is a non-empty motive list; legacy single values normalize", () => {
    expect(validatePage(makeValidPage({ page_kind: ["question", "troubleshooting", "experience"] }))).toEqual([]);
    for (const bad of [[], "guide", ["guide", "guide"], ["not_a_motive"]]) {
      const issues = validatePage(makeValidPage({ page_kind: bad }));
      expect(issues.some((e) => e.path.startsWith("$.page_kind"))).toBe(true);
    }
    expect(normalizePageKinds("安装")).toEqual(["guide"]);
    expect(normalizePageKinds("流程")).toEqual(["guide"]);
    expect(normalizePageKinds("参考")).toEqual(["archive"]);
    expect(normalizePageKinds("项目记录")).toEqual(["record"]);
    expect(normalizePageKinds('["排障","经验"]')).toEqual(["troubleshooting", "experience"]);
    expect(normalizePageKinds(["安装", "指南", "bogus"])).toEqual(["guide"]);
    expect(normalizePageKinds(null)).toEqual([]);
  });

  it("Chinese enum input normalizes to canonical English", () => {
    const zh = makeValidPage({
      page_kind: ["问题", "排障"],
      update_reason: "纠错",
      claims: ["[推断] #blk-install-cmd Something inferred. [^src-obs-run1]"],
      text_blocks: [
        { id: "blk-overview", position: 1, role: "原文", text: "Quoted.", source_ids: ["src-pdf-p7"] },
      ],
    });
    const normalized = normalizeContractEnums(zh);
    expect(normalized.page_kind).toEqual(["question", "troubleshooting"]);
    expect(normalized.update_reason).toBe("correction");
    expect((normalized.claims as string[])[0]).toContain("[inference]");
    expect((normalized.text_blocks as Record<string, unknown>[])[0].role).toBe("source");
    expect(validatePage(normalized)).toEqual([]);

    // Non-object inputs must pass through untouched so validatePage reports "$" object errors.
    for (const nonObj of [null, undefined, "not-an-object", ["array"]]) {
      expect(normalizeContractEnums(nonObj)).toBe(nonObj);
      const issues = validatePage(normalizeContractEnums(nonObj));
      expect(issues).toHaveLength(1);
      expect(issues[0].path).toBe("$");
    }
  });

  it("rejects missing required fields and unknown top-level fields", () => {
    const missing = makeValidPage();
    delete missing.summary;
    const issues1 = validatePage(missing);
    expect(issues1.some((e) => e.path.includes("summary") || e.reason.includes("summary"))).toBe(true);

    const extra = makeValidPage({ bogus_field: "nope" });
    const issues2 = validatePage(extra);
    expect(issues2.some((e) => e.path.includes("bogus_field") || e.reason.includes("bogus_field"))).toBe(true);
  });

  it("rejects vague evidence attribution and web sources without a URL", () => {
    const vagueLocator = makeValidPage({
      sources: [
        { id: "src-pdf-p7", kind: "file", ref: "asset-manual-pdf", locator: "page 7" },
        { id: "src-obs-run1", kind: "observation", ref: "obs-2026-12-04-rocky9", locator: "2026-12-04T09:55:00Z" },
        { id: "src-web", kind: "web", ref: "Vendor privacy page FAQ", locator: "原文经多个独立来源一致引用" },
      ],
    });
    const issues = validatePage(vagueLocator);
    expect(issues.some((e) => e.path === "$.sources[2].locator")).toBe(true);

    const vagueClaim = makeValidPage({
      constraints: ["Admins can view member chats, as multiple independent sources confirm. [^src-pdf-p7]"],
    });
    expect(
      validatePage(vagueClaim).some((e) => e.reason.includes("Vague evidence")),
    ).toBe(true);

    const concrete = makeValidPage({
      constraints: ["Admins can view member chats per the FAQ. [^src-web]"],
      sources: [
        { id: "src-pdf-p7", kind: "file", ref: "asset-manual-pdf", locator: "page 7" },
        { id: "src-obs-run1", kind: "observation", ref: "obs-2026-12-04-rocky9", locator: "2026-12-04T09:55:00Z" },
        {
          id: "src-web",
          kind: "web",
          ref: "Vendor privacy page FAQ",
          locator: "https://example.com/privacy/ -> FAQ -> Who can view conversations?",
        },
      ],
    });
    expect(validatePage(concrete)).toEqual([]);
  });

  it("rejects duplicate, uncited, and unbacked evidence dressing", () => {
    const dup = makeValidPage({
      sources: [
        { id: "src-pdf-p7", kind: "file", ref: "asset-manual-pdf", locator: "page 7" },
        { id: "src-obs-run1", kind: "observation", ref: "obs-2026-12-04-rocky9", locator: "2026-12-04T09:55:00Z" },
        { id: "src-copy", kind: "file", ref: "asset-manual-pdf", locator: "page 7" },
      ],
      constraints: ["Same manual page again. [^src-copy]"],
    });
    expect(validatePage(dup).some((e) => e.reason.includes("Duplicate source"))).toBe(true);

    const uncited = makeValidPage({
      sources: [
        { id: "src-pdf-p7", kind: "file", ref: "asset-manual-pdf", locator: "page 7" },
        { id: "src-obs-run1", kind: "observation", ref: "obs-2026-12-04-rocky9", locator: "2026-12-04T09:55:00Z" },
        { id: "src-decor", kind: "web", ref: "Vendor page", locator: "https://example.com/privacy/" },
      ],
    });
    expect(validatePage(uncited).some((e) => e.reason.includes("never cited"))).toBe(true);

    const fakeQuote = makeValidPage({
      claims: ["[quote] #blk-overview Vendor guide says install it. [^src-pdf-p7]"],
    });
    expect(validatePage(fakeQuote).some((e) => e.reason.includes("[quote]"))).toBe(true);

    const unbacked = makeValidPage({ applicability_source_ids: [] });
    expect(
      validatePage(unbacked).some((e) => e.path === "$.applicability_source_ids"),
    ).toBe(true);
  });

  it("rejects dangling citations and invalid transitions", () => {
    const badCite = makeValidPage({
      prerequisites: ["Requires dnf. [^src-nonexistent]"],
    });
    const r1 = validatePage(badCite);
    expect(r1.length).toBeGreaterThan(0);
    expect(r1.some((e) => e.reason.includes("src-nonexistent"))).toBe(true);

    const prev = makeValidPage({ revision: 1 });
    const badNext = makeValidPage({ revision: 3 });
    const transIssues = validatePageTransition(prev, badNext, new Set());
    expect(transIssues.length).toBeGreaterThan(0);
  });

  it("rejects duplicate block IDs and invalid review_by date", () => {
    const dupBlock = makeValidPage({
      text_blocks: [
        { id: "blk-dup", position: 1, role: "summary", text: "One", source_ids: ["src-pdf-p7"] },
        { id: "blk-dup", position: 2, role: "summary", text: "Two", source_ids: ["src-pdf-p7"] },
      ],
      changed_blocks: ["blk-dup", "blk-install-cmd", "blk-pdf-asset"],
    });
    expect(validatePage(dupBlock).length).toBeGreaterThan(0);

    const badDate = makeValidPage({ review_by: "2026-13-45" });
    expect(validatePage(badDate).length).toBeGreaterThan(0);
  });

  it("enforces canonical lowercase tag format and quality_score range (-1 or 0..100)", () => {
    const badTag = makeValidPage({ tags: ["Jenkins_Upper"] });
    const issues = validatePage(badTag);
    expect(issues.length).toBeGreaterThan(0);

    expect(validatePage(makeValidPage({ quality_score: -1 }))).toEqual([]);
    expect(validatePage(makeValidPage({ quality_score: 92.5 }))).toEqual([]);
    expect(validatePage(makeValidPage({ quality_score: -2 })).length).toBeGreaterThan(0);
    expect(validatePage(makeValidPage({ quality_score: 101 })).length).toBeGreaterThan(0);
  });
});

describe("Review JSON parsing & maintenance diff classification", () => {
  it("parses fenced and raw LLM review JSON cleanly", () => {
    const [ok1, sum1, issues1] = parseReviewJson(
      '```json\n{"approved": true, "summary": "Looks good.", "issues": []}\n```',
    );
    expect(ok1).toBe(true);
    expect(sum1).toBe("Looks good.");
    expect(issues1).toEqual([]);

    const [ok2, sum2, issues2] = parseReviewJson(
      JSON.stringify({
        approved: false,
        summary: "Missing verification step.",
        issues: [{ path: "verification", reason: "Too vague", needed_material: "Exact command" }],
      }),
    );
    expect(ok2).toBe(false);
    expect(sum2).toBe("Missing verification step.");
    expect(issues2).toHaveLength(1);

    const [ok3, sum3] = parseReviewJson(
      '<think>reasoning with {braces} inside</think>\nSure, here is the verdict:\n{"approved": true, "summary": "Verified.", "issues": []}',
    );
    expect(ok3).toBe(true);
    expect(sum3).toBe("Verified.");
  });

  it("omits max_tokens and surfaces actionable limits when upstream hits length or context limits", async () => {
    let seenKeys: string[] = [];
    const reviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "free-power",
      apiKey: "test-key",
      maxRetries: 1,
      poster: {
        async postJson(_url, _headers, payload) {
          seenKeys = Object.keys(payload);
          return [
            200,
            {
              choices: [{ finish_reason: "length", message: { content: "" } }],
            },
          ];
        },
      },
    });
    const out = await reviewer.review(makeValidPage(), null);
    expect(seenKeys).not.toContain("max_tokens");
    expect(out.status).toBe("unavailable");
    expect(out.summary).toContain("finish_reason=length");
    expect(out.issues[0].needed_material).toContain("Shorten or split");

    const ctxReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "free-power",
      apiKey: "test-key",
      maxRetries: 1,
      poster: {
        async postJson() {
          return [400, { error: { message: "maximum context length exceeded" } }];
        },
      },
    });
    const ctxOut = await ctxReviewer.review(makeValidPage(), null);
    expect(ctxOut.status).toBe("unavailable");
    expect(ctxOut.summary).toContain("maximum context length exceeded");
    expect(ctxOut.issues[0].needed_material).toContain("Shorten or split");

    const timeoutReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "free-power",
      apiKey: "test-key",
      maxRetries: 1,
      poster: {
        async postJson(_url, _headers, _payload, timeoutSeconds) {
          expect(timeoutSeconds).toBe(180);
          throw new Error("AbortError: The operation was aborted");
        },
      },
    });
    const timeoutOut = await timeoutReviewer.review(makeValidPage(), null);
    expect(timeoutOut.status).toBe("unavailable");
    expect(timeoutOut.issues[0].needed_material).toContain("timed out");
  });

  it("computes previous-version diff and classifies metadata-only vs substantive changes", () => {
    const v1 = makeValidPage();
    const v2Meta = makeValidPage({
      revision: 2,
      tags: ["epel", "rocky-linux-9", "dnf", "lts"],
      change_note: "Add lts tag.",
    });
    const [hasFactualMeta, factualMeta] = classifyMaintenanceDiff(v1, v2Meta);
    expect(hasFactualMeta).toBe(false);
    expect(factualMeta).toEqual([]);

    const v2Body = makeValidPage({
      revision: 2,
      summary: "Completely rewritten summary.",
    });
    const [hasFactualBody, factualBody] = classifyMaintenanceDiff(v1, v2Body);
    expect(hasFactualBody).toBe(true);
    expect(factualBody).toContain("summary");

    const revDiff = buildPreviousVersionDiff(v1, v2Body);
    expect(JSON.stringify(revDiff)).toContain("summary");
  });

  it("uses reasoning_effort=minimal + stream=true, parses SSE chunks, and falls back on 400", async () => {
    const sseBody = [
      'data: {"choices":[{"delta":{"content":"{\\"approved\\":true,"}}]}',
      "",
      'data: {"choices":[{"delta":{"content":"\\"summary\\":\\"ok\\",\\"issues\\":[]}"},"finish_reason":"stop"}]}',
      'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}',
      "data: [DONE]",
    ].join("\n");
    const parsedSse = parseSseChatCompletion(sseBody);
    expect((parsedSse.choices as Array<Record<string, unknown>>)[0]).toEqual({
      message: { content: '{"approved":true,"summary":"ok","issues":[]}' },
      finish_reason: "stop",
    });
    expect(parsedSse.usage).toEqual({ prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 });

    const seenPayloads: Array<Record<string, unknown>> = [];
    const fallbackReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "compat-model",
      apiKey: "test-key",
      maxRetries: 1,
      poster: {
        async postJson(_url, _headers, payload) {
          seenPayloads.push({ ...payload });
          if ("reasoning_effort" in payload) {
            return [400, { error: { message: "Unknown parameter: 'reasoning_effort'" } }];
          }
          return [
            200,
            {
              choices: [
                {
                  finish_reason: "stop",
                  message: { content: '{"approved":true,"summary":"ok","issues":[]}' },
                },
              ],
            },
          ];
        },
      },
    });
    const out = await fallbackReviewer.review(makeValidPage(), null);
    expect(out.status).toBe("approved");
    expect(seenPayloads.length).toBe(2);
    expect(seenPayloads[0].reasoning_effort).toBe("minimal");
    expect(seenPayloads[0].stream).toBe(true);
    expect("reasoning_effort" in seenPayloads[1]).toBe(false);
    expect("stream_options" in seenPayloads[1]).toBe(false);
    expect(seenPayloads[1].stream).toBe(true);
  });

  it("stops retrying on length/content_filter/402 or exceeded retry budget while still retrying fast malformed JSON", async () => {
    let lengthCalls = 0;
    const lengthReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "paid-light",
      apiKey: "test-key",
      maxRetries: 2,
      poster: {
        async postJson() {
          lengthCalls += 1;
          return [200, { choices: [{ finish_reason: "length", message: { content: "" } }] }];
        },
      },
    });
    const lengthOut = await lengthReviewer.review(makeValidPage(), null);
    expect(lengthCalls).toBe(1);
    expect(lengthOut.status).toBe("unavailable");
    expect(lengthOut.summary).toContain("after 1 attempt(s)");
    expect(lengthOut.summary).toContain("finish_reason=length");
    expect(lengthOut.issues[0].needed_material).toContain("Shorten or split");

    let filterCalls = 0;
    const filterReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "paid-light",
      apiKey: "test-key",
      maxRetries: 2,
      poster: {
        async postJson() {
          filterCalls += 1;
          return [200, { choices: [{ finish_reason: "content_filter", message: { content: "" } }] }];
        },
      },
    });
    const filterOut = await filterReviewer.review(makeValidPage(), null);
    expect(filterCalls).toBe(1);
    expect(filterOut.status).toBe("unavailable");
    expect(filterOut.summary).toContain("after 1 attempt(s)");
    expect(filterOut.issues[0].needed_material).toContain("content filter");

    let quotaCalls = 0;
    const quotaReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "paid-light",
      apiKey: "test-key",
      maxRetries: 2,
      poster: {
        async postJson() {
          quotaCalls += 1;
          return [
            402,
            { error: { code: "plan_allowance_exhausted", message: "weekly allowance is spent" } },
          ];
        },
      },
    });
    const quotaOut = await quotaReviewer.review(makeValidPage(), null);
    expect(quotaCalls).toBe(1);
    expect(quotaOut.status).toBe("unavailable");
    expect(quotaOut.summary).toContain("after 1 attempt(s)");
    expect(quotaOut.issues[0].needed_material).toContain("HTTP 402");
    expect(quotaOut.issues[0].needed_material).toContain("/admin");

    let fastParseCalls = 0;
    const fastParseReviewer = new OpenAiContentReviewer({
      baseUrl: "https://example.invalid/v1",
      model: "paid-light",
      apiKey: "test-key",
      maxRetries: 2,
      poster: {
        async postJson() {
          fastParseCalls += 1;
          if (fastParseCalls === 1) {
            return [200, { choices: [{ finish_reason: "stop", message: { content: "not json" } }] }];
          }
          return [
            200,
            {
              choices: [
                {
                  finish_reason: "stop",
                  message: { content: '{"approved":true,"summary":"ok","issues":[]}' },
                },
              ],
            },
          ];
        },
      },
    });
    const fastParseOut = await fastParseReviewer.review(makeValidPage(), null);
    expect(fastParseCalls).toBe(2);
    expect(fastParseOut.status).toBe("approved");

    const origNow = performance.now.bind(performance);
    let fakeNow = 1_000;
    performance.now = () => fakeNow;
    try {
      let slowParseCalls = 0;
      const slowParseReviewer = new OpenAiContentReviewer({
        baseUrl: "https://example.invalid/v1",
        model: "paid-light",
        apiKey: "test-key",
        maxRetries: 2,
        poster: {
          async postJson() {
            slowParseCalls += 1;
            fakeNow += RETRY_TIMEOUT_BUDGET_MS + 500;
            return [200, { choices: [{ finish_reason: "stop", message: { content: "not json" } }] }];
          },
        },
      });
      const slowParseOut = await slowParseReviewer.review(makeValidPage(), null);
      expect(slowParseCalls).toBe(1);
      expect(slowParseOut.status).toBe("unavailable");
      expect(slowParseOut.summary).toContain("after 1 attempt(s)");
    } finally {
      performance.now = origNow;
    }
  });
});
