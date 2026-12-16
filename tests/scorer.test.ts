import { describe, it, expect } from "vitest";
import {
  DEFAULT_SCORER_MODEL,
  DynamicGeminiDecisionsScorer,
  GeminiDecisionsScorer,
  getStoredPageScore,
  resolveDecisionsEndpoint,
  runScheduledPageScoringBatch,
  testGeminiDecisionsConnection,
} from "../src/wiki/scorer.js";
import { OpenAiContentReviewer } from "../src/wiki/review.js";
import { createTestHarness, makeValidPage } from "./helpers.js";

describe("Gemini Decisions Scorer, Cron Batch & MCP score_wiki_page", () => {
  it("normalizes Decisions endpoint and blocks insecure non-local HTTP URLs", () => {
    expect(resolveDecisionsEndpoint("https://generativelanguage.googleapis.com")).toBe(
      "https://generativelanguage.googleapis.com/v1beta/decisions",
    );
    expect(resolveDecisionsEndpoint("https://generativelanguage.googleapis.com/v1beta/")).toBe(
      "https://generativelanguage.googleapis.com/v1beta/decisions",
    );
    expect(() => resolveDecisionsEndpoint("http://169.254.169.254")).toThrow();
  });

  it("rewards firsthand verified evidence higher than secondary/unverified evidence", async () => {
    let seenHeaderKey = "";
    const scorer = new GeminiDecisionsScorer({
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-1",
      apiKey: "goog-test-key",
      poster: {
        async postJson(_url, headers, payload) {
          seenHeaderKey = headers["x-goog-api-key"] ?? "";
          const input = String(payload.input ?? "");
          const hasFirstHand = input.includes("[passed]");
          return [
            200,
            {
              answers: {
                evidence_first_hand: { score: hasFirstHand ? 3.9 : 1.0, confidence: 0.95 },
                claim_grounding: { score: hasFirstHand ? 3.8 : 1.5, confidence: 0.92 },
                freshness_and_validity: { score: 3.5, confidence: 0.9 },
                needs_maintenance: { noul: hasFirstHand ? 0.05 : 0.85, confidence: 0.91 },
              },
            },
          ];
        },
      },
    });

    const verifiedOut = await scorer.scorePage(makeValidPage());
    expect(seenHeaderKey).toBe("goog-test-key");
    expect(verifiedOut.status).toBe("scored");
    expect(verifiedOut.evidence_tier).toBe("first-hand-verified");
    expect(verifiedOut.overall_score).toBeGreaterThan(85);

    const weakPage = makeValidPage({ verification: ["Unverified note [^src-1]"] });
    const weakOut = await scorer.scorePage(weakPage);
    expect(weakOut.status).toBe("scored");
    expect(weakOut.evidence_tier).toBe("unverified-or-secondary");
    expect(weakOut.overall_score).toBeLessThan(verifiedOut.overall_score);
  });

  it("overwrites quality_score=-1 on submit when scorer succeeds, runs 30-day cron batch, and serves MCP score_wiki_page", async () => {
    let scorerCalls = 0;
    const scorer = new DynamicGeminiDecisionsScorer(
      async () => ["https://generativelanguage.googleapis.com", "gemini-decision-1", "test-goog-key"],
      {
        async postJson() {
          scorerCalls++;
          return [
            200,
            {
              answers: {
                evidence_first_hand: { score: 3.7, confidence: 0.93 },
                claim_grounding: { score: 3.6, confidence: 0.9 },
                freshness_and_validity: { score: 3.4, confidence: 0.88 },
                needs_maintenance: { noul: 0.12, confidence: 0.9 },
              },
            },
          ];
        },
      },
    );

    const { app, db } = await createTestHarness({
      scorer,
      envOverrides: { bootstrap_admin_emails: ["admin@memit.test"] },
    });
    const page = makeValidPage({ page_id: "scorer-test-page", quality_score: -1 });
    const subRes = await app.request("/mcp", {
      method: "POST",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
        Accept: "application/json, text/event-stream",
      },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: {
          name: "submit_wiki_page",
          arguments: { page, base_revision: null },
        },
      }),
    });
    expect(subRes.status).toBe(200);
    const subJson = (await subRes.json()) as any;
    expect(subJson.result.structuredContent.status).toBe("saved");
    expect(scorerCalls).toBe(1);

    // Server overwrote quality_score=-1 with authoritative score (> 0)
    const readRes = await app.request("/api/v1/pages/scorer-test-page", {
      headers: { Authorization: "Bearer admin-token" },
    });
    expect(readRes.status).toBe(200);
    const readJson = (await readRes.json()) as any;
    expect(readJson.page.quality_score).toBeGreaterThan(80);

    const stored = await getStoredPageScore(db, "scorer-test-page");
    expect(stored).not.toBeNull();
    expect(stored!.overall_score).toBe(readJson.page.quality_score);

    // Scheduled batch skips already-scored page before 30 days
    const batchBefore = await runScheduledPageScoringBatch({
      db,
      scorer,
      batchSize: 10,
      nowIso: "2026-12-20T03:00:00Z",
    });
    expect(batchBefore.scored_count).toBe(0);
    expect(scorerCalls).toBe(1);

    // Scheduled batch re-scores after 30 days
    const futureIso = "2099-01-01T03:00:00Z";
    const batchAfter = await runScheduledPageScoringBatch({
      db,
      scorer,
      batchSize: 10,
      nowIso: futureIso,
    });
    expect(batchAfter.scored_count).toBe(1);
    expect(scorerCalls).toBe(2);

    // MCP score_wiki_page tool works on page_id
    const mcpScoreRes = await app.request("/mcp", {
      method: "POST",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
        Accept: "application/json, text/event-stream",
      },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: 2,
        method: "tools/call",
        params: { name: "score_wiki_page", arguments: { page_id: "scorer-test-page" } },
      }),
    });
    expect(mcpScoreRes.status).toBe(200);
    const mcpScoreJson = (await mcpScoreRes.json()) as any;
    expect(mcpScoreJson.result.structuredContent.status).toBe("scored");
    expect(mcpScoreJson.result.structuredContent.evidence_tier).toBe("first-hand-verified");

    // /admin exposes scorer card and settings API
    const adminHtml = await (await app.request("/admin?lang=zh")).text();
    expect(adminHtml).toContain('id="section-scorer"');

    const putRes = await app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: "Bearer admin-token",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        scorer_base_url: "https://generativelanguage.googleapis.com",
        scorer_model: "gemini-decision-1",
        scorer_api_key: "goog-new-secret",
        scorer_batch_size: 20,
      }),
    });
    expect(putRes.status).toBe(200);
    const settingsJson = (await putRes.json()) as any;
    expect(settingsJson.scorer_api_key_configured).toBe(true);
    expect(settingsJson.scorer_batch_size).toBe(20);

    // Test connection helper works
    const [connOk, connMsg] = await testGeminiDecisionsConnection({
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-1",
      apiKey: "goog-key",
      poster: {
        async postJson() {
          return [
            200,
            {
              answers: {
                evidence_first_hand: { score: 4, confidence: 0.99 },
                claim_grounding: { score: 4, confidence: 0.99 },
                freshness_and_validity: { score: 4, confidence: 0.99 },
                needs_maintenance: { noul: 0.01, confidence: 0.99 },
              },
            },
          ];
        },
      },
    });
    expect(connOk).toBe(true);
    expect(connMsg).toContain("100/100");
  });

  it("rejects anonymous MCP score_wiki_page calls without invoking scorer.scorePage", async () => {
    let scorePageCalls = 0;
    const scorer = {
      async scorePage() {
        scorePageCalls++;
        return {
          status: "scored" as const,
          scorer_model: "test-scorer",
          latency_ms: 1,
          overall_score: 90,
          evidence_score: 90,
          grounding_score: 90,
          freshness_score: 90,
          needs_maintenance_prob: 0.1,
          confidence: 0.9,
          evidence_tier: "first-hand-verified" as const,
          guidance: "Looks good.",
          error_message: "",
        };
      },
    };

    const { app } = await createTestHarness({ scorer });
    const res = await app.request("/mcp", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json, text/event-stream",
      },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: 1,
        method: "tools/call",
        params: {
          name: "score_wiki_page",
          arguments: { page: makeValidPage({ page_id: "anon-score-page" }) },
        },
      }),
    });

    expect(res.status).toBe(200);
    const json = (await res.json()) as any;
    expect(json.result.isError).toBe(true);
    expect(String(json.result.content?.[0]?.text ?? "")).toContain("unauthenticated");
    expect(scorePageCalls).toBe(0);
  });

  it("exposes gemini-decision-2 as the default model constant", () => {
    expect(DEFAULT_SCORER_MODEL).toBe("gemini-decision-2");
  });

  it("preserves exact noul boundary values 0 and 1 from gemini-decision-2", async () => {
    const makePoster = (noulValue: number) => ({
      async postJson(): Promise<[number, Record<string, unknown>]> {
        return [
          200,
          {
            answers: {
              evidence_first_hand: { score: 3.9, confidence: 0.95 },
              claim_grounding: { score: 3.8, confidence: 0.92 },
              freshness_and_validity: { score: 3.5, confidence: 0.9 },
              needs_maintenance: { noul: noulValue, confidence: 0.91 },
            },
          },
        ];
      },
    });

    const zeroOut = await new GeminiDecisionsScorer({
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-2",
      apiKey: "goog-test-key",
      poster: makePoster(0),
    }).scorePage(makeValidPage());
    expect(zeroOut.status).toBe("scored");
    expect(zeroOut.needs_maintenance_prob).toBe(0);
    expect(zeroOut.overall_score).toBeGreaterThan(85);
    expect(zeroOut.guidance).toContain("Strong firsthand verified evidence");

    const oneOut = await new GeminiDecisionsScorer({
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-2",
      apiKey: "goog-test-key",
      poster: makePoster(1),
    }).scorePage(makeValidPage());
    expect(oneOut.status).toBe("scored");
    expect(oneOut.needs_maintenance_prob).toBe(1);
    // needs_maintenance_prob === 1 fails the strong-evidence branch and prompts improvement.
    expect(oneOut.guidance).not.toContain("Strong firsthand verified evidence");
    expect(
      oneOut.guidance.includes("To improve score") ||
        oneOut.guidance.includes("Strengthen [^source_id]"),
    ).toBe(true);
  });

  it("falls back to answer.score for noul and clamps out-of-range scores/probabilities", async () => {
    const out = await new GeminiDecisionsScorer({
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-2",
      apiKey: "goog-test-key",
      poster: {
        async postJson(): Promise<[number, Record<string, unknown>]> {
          return [
            200,
            {
              answers: {
                evidence_first_hand: { score: 9.5, confidence: 2.4 },
                claim_grounding: { score: -2, confidence: 1.5 },
                freshness_and_validity: { score: 4.2, confidence: 0.9 },
                // noul omitted; REST schema proxy mirrors it as `score` on type: "noul".
                needs_maintenance: { score: 0.3, confidence: 0.8 },
              },
            },
          ];
        },
      },
    }).scorePage(makeValidPage());
    expect(out.status).toBe("scored");
    expect(out.evidence_score).toBe(4);
    expect(out.grounding_score).toBe(0);
    expect(out.freshness_score).toBe(4);
    expect(out.needs_maintenance_prob).toBe(0.3);
    expect(out.confidence).toBeLessThanOrEqual(1);
    expect(out.overall_score).toBeLessThanOrEqual(100);
    expect(out.overall_score).toBeGreaterThanOrEqual(0);

    const neutralOut = await new GeminiDecisionsScorer({
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-2",
      apiKey: "goog-test-key",
      poster: {
        async postJson(): Promise<[number, Record<string, unknown>]> {
          return [
            200,
            {
              answers: {
                evidence_first_hand: { score: 3, confidence: 0.9 },
                claim_grounding: { score: 3, confidence: 0.9 },
                freshness_and_validity: { score: 3, confidence: 0.9 },
                needs_maintenance: { confidence: 0.9 },
              },
            },
          ];
        },
      },
    }).scorePage(makeValidPage());
    expect(neutralOut.status).toBe("scored");
    expect(neutralOut.needs_maintenance_prob).toBe(0.5);
  });

  it("returns unavailable on non-finite noul or confidence", async () => {
    const makePoster = (answers: Record<string, Record<string, unknown>>) => ({
      async postJson(): Promise<[number, Record<string, unknown>]> {
        return [200, { answers }];
      },
    });
    const baseAnswers = {
      evidence_first_hand: { score: 3, confidence: 0.9 },
      claim_grounding: { score: 3, confidence: 0.9 },
      freshness_and_validity: { score: 3, confidence: 0.9 },
    };
    const cfg = {
      baseUrl: "https://generativelanguage.googleapis.com",
      model: "gemini-decision-2",
      apiKey: "goog-test-key",
    };

    const noulOut = await new GeminiDecisionsScorer({
      ...cfg,
      poster: makePoster({ ...baseAnswers, needs_maintenance: { noul: "not-a-number" } }),
    }).scorePage(makeValidPage());
    expect(noulOut.status).toBe("unavailable");
    expect(noulOut.error_message).toContain("Invalid numeric scores");

    const confOut = await new GeminiDecisionsScorer({
      ...cfg,
      poster: makePoster({
        ...baseAnswers,
        needs_maintenance: { noul: 0.2, confidence: "oops" },
      }),
    }).scorePage(makeValidPage());
    expect(confOut.status).toBe("unavailable");
    expect(confOut.error_message).toContain("Invalid numeric scores");
  });

  it("renders the /admin scorer model datalist with both decision models and accepts both in settings", async () => {
    const scorer = new DynamicGeminiDecisionsScorer(
      async () => ["https://generativelanguage.googleapis.com", "gemini-decision-2", "test-goog-key"],
      {
        async postJson() {
          return [
            200,
            {
              answers: {
                evidence_first_hand: { score: 3.7, confidence: 0.93 },
                claim_grounding: { score: 3.6, confidence: 0.9 },
                freshness_and_validity: { score: 3.4, confidence: 0.88 },
                needs_maintenance: { noul: 0.12, confidence: 0.9 },
              },
            },
          ];
        },
      },
    );

    const { app, runtimeConfigHolder } = await createTestHarness({
      scorer,
      envOverrides: { bootstrap_admin_emails: ["admin@memit.test"] },
    });

    for (const lang of ["en", "zh"]) {
      const adminHtml = await (await app.request(`/admin?lang=${lang}`)).text();
      expect(adminHtml).toContain('<datalist id="scorerModels">');
      expect(adminHtml).toContain('<option value="gemini-decision-2">');
      expect(adminHtml).toContain('<option value="gemini-decision-1">');
      expect(adminHtml).toContain('list="scorerModels"');
    }

    for (const model of ["gemini-decision-2", "gemini-decision-1"]) {
      const putRes = await app.request("/api/v1/admin/settings", {
        method: "PUT",
        headers: {
          Authorization: "Bearer admin-token",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          scorer_base_url: "https://generativelanguage.googleapis.com",
          scorer_model: model,
        }),
      });
      expect(putRes.status).toBe(200);
      const cfg = await runtimeConfigHolder.reload();
      expect(cfg.scorer_model).toBe(model);
    }
  });

  it("surfaces token-limit action hint when OpenAiContentReviewer receives truncated JSON with finish_reason=length", async () => {
    const reviewer = new OpenAiContentReviewer({
      baseUrl: "https://api.openai.com/v1",
      model: "gpt-4o-mini",
      apiKey: "test-key",
      maxRetries: 1,
      poster: {
        async postJson() {
          return [
            200,
            {
              choices: [
                {
                  finish_reason: "length",
                  message: { content: '{"approved": false, "summary": "trun' },
                },
              ],
              usage: { prompt_tokens: 100, completion_tokens: 50, total_tokens: 150 },
            },
          ];
        },
      },
    });

    const outcome = await reviewer.review(makeValidPage(), null);
    expect(outcome.status).toBe("unavailable");
    expect(outcome.summary).toContain("finish_reason=length");
    expect(outcome.issues[0]?.needed_material).toContain("Shorten or split this Wiki page");
  });
});
